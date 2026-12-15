"""Scripts and storyboards (docs/02 F6, docs/03 §9.1): the AI draft, versions, rewriting one scene,
the script approval gate, comments, notifications and the board.

Versions are immutable: every save, draft or rewritten scene adds one. An approval is bound to one
version and its payload hash; a later version needs its own approval, so changing the content voids
an earlier one. While the approval rule is on, nobody approves a version they wrote or asked the AI
for."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.channels.service import get_channel
from aimantra.core.costs import BudgetExceeded
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.core.logging import get_logger
from aimantra.editorial import storyboard as sb
from aimantra.editorial.models import (
    Approval,
    Comment,
    ContentItem,
    ContentVersion,
    Decision,
    ItemStatus,
    Notification,
)
from aimantra.editorial.schemas import (
    ApprovalOut,
    BoardCard,
    CommentIn,
    CommentOut,
    DecisionIn,
    Flag,
    Member,
    NotificationOut,
    SaveResult,
    SceneRewriteIn,
    ScriptState,
    VersionIn,
    VersionOut,
    VersionSummary,
)
from aimantra.identity.models import Role, User, UserStatus
from aimantra.identity.service import get_team_settings, record
from aimantra.providers import llm
from aimantra.research.models import Claim, ClaimStatus, PackStatus, ResearchPack
from aimantra.research.service import latest_pack
from aimantra.safety import service as safety
from aimantra.trends.models import Story
from aimantra.trends.scoring import channel_profile

log = get_logger("editorial")
REVIEWERS = (Role.owner, Role.reviewer)  # who may approve (docs/02 §3)
EDITABLE = {ItemStatus.script, ItemStatus.script_review, ItemStatus.production}
DEFAULT_SECONDS = 60


# ---------------------------------------------------------------- lookups


def item_for(db: Session, item_id: uuid.UUID) -> ContentItem:
    item = db.get(ContentItem, item_id)
    if item is None or item.channel_id != get_channel(db).id:
        raise AppError(404, "not_found", "That video doesn't exist.")
    return item


def version_for(db: Session, version_id: uuid.UUID) -> ContentVersion:
    v = db.get(ContentVersion, version_id)
    if v is None:
        raise AppError(404, "not_found", "That version doesn't exist.")
    item_for(db, v.item_id)
    return v


def latest_version(db: Session, item_id: uuid.UUID) -> ContentVersion | None:
    return db.scalar(
        select(ContentVersion).where(ContentVersion.item_id == item_id).order_by(ContentVersion.number.desc())
    )


def _name(db: Session, user_id: uuid.UUID | None) -> str:
    u = db.get(User, user_id) if user_id else None
    return (u.name or u.email) if u else ""


def _ready_pack(db: Session, item: ContentItem) -> ResearchPack | None:
    pack = latest_pack(db, item.id)
    return pack if pack is not None and pack.status == PackStatus.ready else None


def claim_map(db: Session, pack: ResearchPack | None) -> dict[str, dict[str, Any]]:
    """Claim id → {position, text, status, ref} for a pack; ref is what the AI sees (c1, c2, …)."""
    if pack is None:
        return {}
    rows = db.scalars(select(Claim).where(Claim.pack_id == pack.id).order_by(Claim.position))
    return {
        str(c.id): {"position": c.position, "ref": f"c{c.position}", "text": c.text, "status": c.status.value}
        for c in rows
    }


def _claims_text(claims: dict[str, dict[str, Any]]) -> str:
    usable = [c for c in claims.values() if c["status"] != ClaimStatus.removed.value]
    return "\n".join(f"{c['ref']} [{c['status']}] {c['text']}" for c in usable) or "(no claims)"


def _to_ids(payload: dict[str, Any], claims: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Replace the AI's c1, c2 … with claim ids. An unknown ref is kept as written so it gets flagged."""
    by_ref = {c["ref"]: cid for cid, c in claims.items()}
    for s in payload["scenes"]:
        s["claim_ids"] = list(dict.fromkeys(by_ref.get(r, r) for r in s["claim_ids"]))
    return payload


def _to_refs(payload: dict[str, Any], claims: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = json.loads(json.dumps(payload))
    for s in out["scenes"]:
        s["claim_ids"] = [claims[c]["ref"] if c in claims else c for c in s["claim_ids"]]
    return out


# ---------------------------------------------------------------- notifications


def notify(
    db: Session, users: list[uuid.UUID], *, kind: str, text: str, item: ContentItem, actor: User | None = None
) -> None:
    for uid in dict.fromkeys(users):
        if actor is not None and uid == actor.id:
            continue  # nobody is notified of their own action
        db.add(
            Notification(
                user_id=uid,
                kind=kind,
                text=text,
                item_id=item.id,
                subject_type="content_item",
                subject_id=item.id,
            )
        )


def _reviewers(db: Session) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(User.id)
            .where(User.role.in_(REVIEWERS), User.status == UserStatus.active)
            .order_by(User.email)
        )
    )


def _ask_for_review(db: Session, item: ContentItem, v: ContentVersion, actor: User | None) -> None:
    writer = v.author_id or v.requested_by
    rule = get_team_settings(db).approval_rule_enabled
    users = [u for u in _reviewers(db) if not (rule and u == writer)]
    notify(
        db,
        users,
        kind="review",
        item=item,
        actor=actor,
        text=f"Script v{v.number} of “{item.working_title}” is waiting for your review.",
    )


# ---------------------------------------------------------------- versions


def _add_version(
    db: Session,
    item: ContentItem,
    payload: dict[str, Any],
    *,
    change: str,
    requested_by: uuid.UUID,
    author_id: uuid.UUID | None,
    based_on: ContentVersion | None,
    pack: ResearchPack | None,
    model: str = "",
    prompt_version: str = "",
    cost_inr: Decimal = Decimal(0),
) -> ContentVersion:
    """Check, screen and store a new version, and move the video to Script review."""
    claims = claim_map(db, pack)
    flags = sb.checks(payload, claims)
    latest = latest_version(db, item.id)
    v = ContentVersion(
        id=uuid.uuid4(),
        item_id=item.id,
        number=(latest.number + 1) if latest else 1,
        parent_id=latest.id if latest else None,
        based_on_version_id=based_on.id if based_on else None,
        pack_id=pack.id if pack else None,
        payload=payload,
        payload_hash=sb.payload_hash(payload),
        change=change,
        model=model,
        prompt_version=prompt_version,
        author_id=author_id,
        requested_by=requested_by,
        flags=flags,
        cost_inr=cost_inr,
    )
    verdict = safety.check(
        db,
        subject_type="content_version",
        subject_id=v.id,
        text=_screen_text(payload),
        banned_topics=get_channel(db).banned_topics,
        user_id=requested_by,
    )
    v.safety_status, v.safety_reason = verdict.decision, verdict.reason
    db.add(v)
    item.status = ItemStatus.script_review
    db.flush()
    record(
        db,
        "version.created",
        actor=db.get(User, author_id) if author_id else None,
        subject_type="content_version",
        subject_id=v.id,
        data={
            "video": item.working_title,
            "number": v.number,
            "change": change,
            "flags": len(flags),
            "safety": verdict.decision,
        },
    )
    return v


def _screen_text(payload: dict[str, Any]) -> str:
    copy = payload["platform_copy"]
    parts = [payload["title"], payload["hook"]] + [s["narration"] for s in payload["scenes"]]
    parts += [s["on_screen_text"] or "" for s in payload["scenes"]]
    parts += [
        copy["youtube"]["title"],
        copy["youtube"]["description"],
        copy["instagram"]["caption"],
        copy["facebook"]["caption"],
        " ".join(copy["youtube"]["tags"] + copy["instagram"]["hashtags"]),
    ]
    return "\n".join(p for p in parts if p)


def save_version(db: Session, *, actor: User, item_id: uuid.UUID, body: VersionIn) -> SaveResult:
    item = item_for(db, item_id)
    if item.status not in EDITABLE:
        raise AppError(409, "not_editable", "The script can't be changed at this stage.")
    base = version_for(db, body.based_on_version_id)
    if base.item_id != item.id:
        raise AppError(409, "wrong_video", "That version belongs to another video.")
    try:
        payload = sb.validate(body.payload)
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise AppError(422, "invalid_storyboard", f"{where}: {first['msg']}") from e
    pack = db.get(ResearchPack, base.pack_id) if base.pack_id else _ready_pack(db, item)
    unknown = [c for s in payload["scenes"] for c in s["claim_ids"] if c not in claim_map(db, pack)]
    if unknown:
        raise AppError(422, "unknown_claim", f"Claim {unknown[0]} isn't in this video's research.")
    latest = latest_version(db, item.id)
    assert latest is not None
    if sb.payload_hash(payload) == latest.payload_hash:
        raise AppError(409, "unchanged", "Nothing changed since the latest version.")
    v = _add_version(
        db,
        item,
        payload,
        change=body.change or "edited",
        requested_by=actor.id,
        author_id=actor.id,
        based_on=base,
        pack=pack,
    )
    _ask_for_review(db, item, v, actor)
    stale = base.id != latest.id
    others = sb.diff(base.payload, latest.payload) if stale else []
    return SaveResult(version=version_out(db, v), stale=stale, others_changes=others)


# ---------------------------------------------------------------- the AI draft


def can_draft(db: Session, item: ContentItem) -> bool:
    return _ready_pack(db, item) is not None and item.draft_status not in ("queued", "running")


def request_draft(db: Session, *, actor: User | None, item: ContentItem) -> None:
    """Mark the draft as queued. The caller commits, then queues the job."""
    if item.draft_status in ("queued", "running"):
        raise AppError(409, "drafting", "A draft for this video is already being written.")
    if _ready_pack(db, item) is None:
        raise AppError(
            409, "no_research", "The script is written from finished research; run research first."
        )
    item.draft_status, item.draft_error = "queued", None
    record(
        db,
        "script.draft_requested",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={"video": item.working_title},
    )


def draft(db: Session, item_id: uuid.UUID) -> str:
    """The draft job: write version n+1 from the brief and the latest ready research pack."""
    item = db.get(ContentItem, item_id, populate_existing=True)
    if item is None or item.draft_status != "queued":
        return "skipped"
    pack = _ready_pack(db, item)
    if pack is None:
        item.draft_status, item.draft_error = "failed", "The research isn't ready."
        db.commit()
        return "failed"
    item.draft_status = "running"
    db.commit()
    story = db.get(Story, item.story_id)
    assert story is not None
    channel = get_channel(db)
    brief = story.brief or {}
    target = int(brief.get("target_seconds") or channel.target_seconds or DEFAULT_SECONDS)
    style = str(brief.get("style") or channel.style_defaults.get("visual_style", "stick_figure"))
    claims = claim_map(db, pack)
    lines = [
        f"Title: {brief.get('title') or story.title}",
        f"Angle: {brief.get('angle', '')}",
        f"Target length: {target} seconds",
        f"Style: {style}",
        f"Tone: {brief.get('tone', '')}",
    ]
    if story.angle_note:
        lines.append(f"Note from the team: {story.angle_note}")
    user_text = (
        f"<brief>\n{chr(10).join(lines)}\n</brief>\n<research_summary>\n{pack.summary}\n</research_summary>\n"
        f"<claims>\n{_claims_text(claims)}\n</claims>"
    )
    try:
        result = llm.run(
            db,
            task="script_draft",
            user_text=user_text,
            schema=sb.storyboard_model(),
            system_extra=channel_profile(channel),
            user_id=pack.requested_by,
            subject_type="content_item",
            subject_id=item.id,
            content_item_id=item.id,
        )
        payload = sb.validate(result.parsed.model_dump(mode="json"))
    except (llm.LLMError, BudgetExceeded, ValidationError) as e:
        db.rollback()
        item = db.get(ContentItem, item_id, populate_existing=True)
        assert item is not None
        item.draft_status, item.draft_error = "failed", str(e)[:500]
        item.status = ItemStatus.script
        record(
            db,
            "script.draft_failed",
            actor=None,
            subject_type="content_item",
            subject_id=item.id,
            data={"video": item.working_title, "error": str(e)[:300]},
        )
        notify(
            db,
            [pack.requested_by],
            kind="draft_failed",
            item=item,
            text=f"The script draft for “{item.working_title}” failed: {str(e)[:200]}",
        )
        db.commit()
        return "failed"
    payload["target_seconds"] = target
    payload = _to_ids(payload, claims)
    latest = latest_version(db, item.id)
    v = _add_version(
        db,
        item,
        payload,
        change="AI draft",
        requested_by=pack.requested_by,
        author_id=None,
        based_on=latest,
        pack=pack,
        model=f"{result.provider}:{result.model}",
        prompt_version=result.prompt_version,
        cost_inr=result.cost_inr,
    )
    item.draft_status, item.draft_error = "", None
    _ask_for_review(db, item, v, None)
    db.commit()
    log.info("script_drafted", item=str(item.id), version=v.number, cost_inr=str(result.cost_inr))
    return "ok"


def rewrite_scene(db: Session, *, actor: User, item_id: uuid.UUID, body: SceneRewriteIn) -> SaveResult:
    """Ask the AI to rewrite one scene; the result is a new version written by the AI at this person's
    request (so they can't approve it themselves while the rule is on)."""
    item = item_for(db, item_id)
    if item.status not in EDITABLE:
        raise AppError(409, "not_editable", "The script can't be changed at this stage.")
    base = version_for(db, body.based_on_version_id)
    if base.item_id != item.id:
        raise AppError(409, "wrong_video", "That version belongs to another video.")
    if body.scene_index >= len(base.payload["scenes"]):
        raise AppError(422, "no_scene", "That scene doesn't exist.")
    pack = db.get(ResearchPack, base.pack_id) if base.pack_id else None
    claims = claim_map(db, pack)
    shown = _to_refs(base.payload, claims)
    user_text = (
        f"<storyboard>\n{json.dumps(shown, ensure_ascii=False)}\n</storyboard>\n"
        f"<scene_index>{body.scene_index}</scene_index>\n<claims>\n{_claims_text(claims)}\n</claims>\n"
        f"<request>\n{body.request or 'Make this scene clearer and more vivid.'}\n</request>"
    )
    result = llm.run(
        db,
        task="scene_rewrite",
        user_text=user_text,
        schema=sb.scene_out_model(),
        system_extra=channel_profile(get_channel(db)),
        user_id=actor.id,
        subject_type="content_item",
        subject_id=item.id,
        content_item_id=item.id,
    )
    payload = json.loads(json.dumps(base.payload))
    scene = result.parsed.model_dump(mode="json")["scene"]
    payload["scenes"][body.scene_index] = _to_ids({"scenes": [scene]}, claims)["scenes"][0]
    payload = sb.validate(payload)
    latest = latest_version(db, item.id)
    assert latest is not None
    note = result.parsed.note.strip()  # type: ignore[attr-defined]
    v = _add_version(
        db,
        item,
        payload,
        change=f"scene {body.scene_index + 1} rewritten by AI" + (f": {note}" if note else ""),
        requested_by=actor.id,
        author_id=None,
        based_on=base,
        pack=pack,
        model=f"{result.provider}:{result.model}",
        prompt_version=result.prompt_version,
        cost_inr=result.cost_inr,
    )
    v.change = v.change[:200]
    _ask_for_review(db, item, v, actor)
    stale = base.id != latest.id
    return SaveResult(
        version=version_out(db, v),
        stale=stale,
        others_changes=sb.diff(base.payload, latest.payload) if stale else [],
    )


# ---------------------------------------------------------------- the script approval gate


def _approval(db: Session, v: ContentVersion) -> Approval | None:
    return db.scalar(
        select(Approval)
        .where(Approval.subject_type == "content_version", Approval.subject_id == v.id)
        .order_by(Approval.decided_at.desc())
    )


def decide(
    db: Session, *, actor: User, version_id: uuid.UUID, decision: Decision, body: DecisionIn
) -> Approval:
    if actor.role not in REVIEWERS:
        raise AppError(403, "forbidden", "Only a Reviewer or the Owner can approve or reject scripts.")
    v = version_for(db, version_id)
    item = item_for(db, v.item_id)
    latest = latest_version(db, item.id)
    if latest is None or latest.id != v.id:
        raise AppError(409, "not_latest", "A newer version exists; review that one.")
    if item.status != ItemStatus.script_review:
        raise AppError(409, "not_in_review", "This script isn't waiting for review.")
    if body.payload_hash != v.payload_hash:
        raise AppError(
            409, "hash_mismatch", "The script changed since you opened it; reload and review again."
        )
    writer = v.author_id or v.requested_by
    rule = get_team_settings(db).approval_rule_enabled
    own = writer == actor.id
    if decision == Decision.approved:
        if own and rule:
            raise AppError(
                403, "own_version", "You wrote or asked for this version; someone else must approve it."
            )
        if v.safety_status == "block":
            raise AppError(409, "safety_block", f"Blocked by the safety check: {v.safety_reason}")
    a = Approval(
        subject_type="content_version",
        subject_id=v.id,
        subject_hash=v.payload_hash,
        decision=decision,
        notes=body.notes,
        decided_by=actor.id,
        decided_at=utcnow(),
        self_approval=own and decision == Decision.approved,
    )
    db.add(a)
    item.status = ItemStatus.production if decision == Decision.approved else ItemStatus.script
    db.flush()
    word = "approved" if decision == Decision.approved else "rejected"
    record(
        db,
        f"script.{word}",
        actor=actor,
        subject_type="content_version",
        subject_id=v.id,
        data={
            "video": item.working_title,
            "number": v.number,
            "notes": body.notes[:300],
            "self_approval": a.self_approval,
        },
    )
    told = [writer] + ([item.assignee_id] if item.assignee_id else [])
    notify(
        db,
        told,
        kind=word,
        item=item,
        actor=actor,
        text=f"{actor.name or actor.email} {word} script v{v.number} of “{item.working_title}”"
        + (f": {body.notes[:200]}" if body.notes else "."),
    )
    return a


# ---------------------------------------------------------------- comments, assignee, notifications


def add_comment(db: Session, *, actor: User, version_id: uuid.UUID, body: CommentIn) -> Comment:
    v = version_for(db, version_id)
    if body.scene_index is not None and body.scene_index >= len(v.payload["scenes"]):
        raise AppError(422, "no_scene", "That scene doesn't exist.")
    c = Comment(
        subject_type="content_version",
        subject_id=v.id,
        item_id=v.item_id,
        scene_index=body.scene_index,
        author_id=actor.id,
        body=body.body,
    )
    db.add(c)
    db.flush()
    record(
        db,
        "comment.added",
        actor=actor,
        subject_type="comment",
        subject_id=c.id,
        data={"version": v.number, "scene": body.scene_index, "body": body.body[:200]},
    )
    return c


def resolve_comment(db: Session, *, actor: User, comment_id: uuid.UUID) -> Comment:
    c = db.get(Comment, comment_id)
    if c is None:
        raise AppError(404, "not_found", "That comment doesn't exist.")
    item_for(db, c.item_id)
    if c.resolved_at is not None:
        raise AppError(409, "resolved", "This comment is already resolved.")
    c.resolved_by, c.resolved_at = actor.id, utcnow()
    record(
        db,
        "comment.resolved",
        actor=actor,
        subject_type="comment",
        subject_id=c.id,
        data={"body": c.body[:200]},
    )
    return c


def assign(db: Session, *, actor: User, item_id: uuid.UUID, assignee_id: uuid.UUID | None) -> ContentItem:
    item = item_for(db, item_id)
    if assignee_id is not None:
        u = db.get(User, assignee_id)
        if u is None or u.status != UserStatus.active:
            raise AppError(422, "no_user", "Assign the video to someone active on the team.")
    before = item.assignee_id
    item.assignee_id = assignee_id
    record(
        db,
        "video.assigned",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={
            "video": item.working_title,
            "to": _name(db, assignee_id) or None,
            "from": _name(db, before) or None,
        },
    )
    if assignee_id is not None and assignee_id != before:
        notify(
            db,
            [assignee_id],
            kind="assigned",
            item=item,
            actor=actor,
            text=f"{actor.name or actor.email} assigned “{item.working_title}” to you.",
        )
    return item


def notifications(db: Session, user: User, limit: int = 50) -> list[NotificationOut]:
    rows = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    return [NotificationOut.model_validate(n, from_attributes=True) for n in rows]


def unread(db: Session, user: User) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
        or 0
    )


def mark_read(db: Session, user: User, ids: list[uuid.UUID] | None) -> int:
    q = select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if ids:
        q = q.where(Notification.id.in_(ids))
    n = 0
    for row in db.scalars(q):
        row.read_at = utcnow()
        n += 1
    return n


# ---------------------------------------------------------------- reading


def _approval_out(db: Session, a: Approval | None) -> ApprovalOut | None:
    if a is None:
        return None
    return ApprovalOut(
        id=a.id,
        decision=a.decision,
        notes=a.notes,
        decided_by=a.decided_by,
        decided_by_name=_name(db, a.decided_by),
        decided_at=a.decided_at,
        self_approval=a.self_approval,
        subject_hash=a.subject_hash,
    )


def _author(db: Session, v: ContentVersion) -> str:
    return _name(db, v.author_id) if v.author_id else f"AI (asked by {_name(db, v.requested_by)})"


def version_out(db: Session, v: ContentVersion) -> VersionOut:
    latest = latest_version(db, v.item_id)
    return VersionOut(
        id=v.id,
        number=v.number,
        parent_id=v.parent_id,
        based_on_version_id=v.based_on_version_id,
        pack_id=v.pack_id,
        payload=v.payload,
        payload_hash=v.payload_hash,
        change=v.change,
        model=v.model,
        prompt_version=v.prompt_version,
        author_id=v.author_id,
        requested_by=v.requested_by,
        author_name=_author(db, v),
        created_at=v.created_at,
        flags=[Flag(**f) for f in v.flags],
        safety_status=v.safety_status,
        safety_reason=v.safety_reason,
        cost_inr=v.cost_inr,
        estimated_seconds=sb.seconds(v.payload),
        approval=_approval_out(db, _approval(db, v)),
        is_latest=latest is not None and latest.id == v.id,
    )


def script_state(db: Session, item_id: uuid.UUID) -> ScriptState:
    item = item_for(db, item_id)
    versions = list(
        db.scalars(
            select(ContentVersion).where(ContentVersion.item_id == item.id).order_by(ContentVersion.number)
        )
    )
    latest = versions[-1] if versions else None
    pack = db.get(ResearchPack, latest.pack_id) if latest and latest.pack_id else _ready_pack(db, item)
    numbers = {v.id: v.number for v in versions}
    comments = db.scalars(select(Comment).where(Comment.item_id == item.id).order_by(Comment.created_at))
    return ScriptState(
        status=item.status,
        drafting=item.draft_status in ("queued", "running"),
        draft_error=item.draft_error if item.draft_status == "failed" else None,
        can_draft=can_draft(db, item),
        versions=[
            VersionSummary(
                id=v.id,
                number=v.number,
                change=v.change,
                author_name=_author(db, v),
                created_at=v.created_at,
                approval=_approval_out(db, _approval(db, v)),
            )
            for v in reversed(versions)
        ],
        latest=version_out(db, latest) if latest else None,
        claims=claim_map(db, pack),
        comments=[
            CommentOut(
                id=c.id,
                subject_id=c.subject_id,
                version_number=numbers.get(c.subject_id),
                scene_index=c.scene_index,
                author_id=c.author_id,
                author_name=_name(db, c.author_id),
                body=c.body,
                created_at=c.created_at,
                resolved_by_name=_name(db, c.resolved_by) or None,
                resolved_at=c.resolved_at,
            )
            for c in comments
        ],
        approval_rule=get_team_settings(db).approval_rule_enabled,
    )


def board(db: Session, viewer: User) -> list[BoardCard]:
    from aimantra.editorial.progress import progress

    items = list(
        db.scalars(
            select(ContentItem)
            .where(ContentItem.channel_id == get_channel(db).id)
            .order_by(ContentItem.updated_at.desc())
        )
    )
    out = []
    for i in items:
        story = db.get(Story, i.story_id)
        v = latest_version(db, i.id)
        open_comments = db.scalar(
            select(func.count())
            .select_from(Comment)
            .where(Comment.item_id == i.id, Comment.resolved_at.is_(None))
        )
        out.append(
            BoardCard(
                id=i.id,
                working_title=i.working_title,
                status=i.status,
                origin=story.origin.value if story else "trend",
                assignee_id=i.assignee_id,
                assignee_name=_name(db, i.assignee_id) or None,
                created_by_name=_name(db, i.created_by),
                updated_at=i.updated_at,
                latest_version=v.number if v else None,
                flags=len(v.flags) if v else 0,
                open_comments=open_comments or 0,
                progress=progress(db, i, viewer, v),
            )
        )
    return out


def version_diff(db: Session, version_id: uuid.UUID, against_id: uuid.UUID | None) -> list[dict[str, Any]]:
    v = version_for(db, version_id)
    other = (
        version_for(db, against_id)
        if against_id
        else (db.get(ContentVersion, v.parent_id) if v.parent_id else None)
    )
    if other is not None and other.item_id != v.item_id:
        raise AppError(409, "wrong_video", "Those versions belong to different videos.")
    return sb.diff(other.payload if other else {}, v.payload)


def members(db: Session) -> list[Member]:
    """Active people, for the assignee picker (names only; managing people stays with the Owner)."""
    rows = db.scalars(select(User).where(User.status == UserStatus.active).order_by(User.email))
    return [Member(id=u.id, name=u.name or u.email, email=u.email, role=u.role.value) for u in rows]
