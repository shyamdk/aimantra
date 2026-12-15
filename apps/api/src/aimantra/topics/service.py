"""The topic inbox (docs/02 F4, docs/03 §7.1): ranked trends, topics from a prompt, the story actions,
the editable brief and Generate.

Safety: a prompt is screened before anything else is done with it, and every topic is screened again
when Generate is pressed (the brief may have been edited since). A block stops it with the reason; a
failed or missing check is "review", never "pass"."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.channels.models import Channel
from aimantra.channels.options import VisualStyle
from aimantra.channels.service import get_channel
from aimantra.core.costs import BudgetExceeded, CostEntry
from aimantra.core.db import utcnow
from aimantra.core.errors import AppError
from aimantra.editorial.models import ContentItem, ItemStatus
from aimantra.identity.models import User
from aimantra.identity.service import record
from aimantra.providers import llm
from aimantra.research import service as research
from aimantra.safety import service as safety
from aimantra.topics.models import TopicPrompt
from aimantra.topics.schemas import (
    Brief,
    PromptCreate,
    PromptInfo,
    PromptResult,
    ScoreOut,
    StatusChange,
    TopicBriefOut,
    TopicOut,
    VideoOut,
)
from aimantra.trends import cluster, scoring
from aimantra.trends.fetch import FetchError, system_resolver
from aimantra.trends.fetch import check_url as _check_url
from aimantra.trends.models import Story, StoryOrigin, StoryScore, StoryStatus
from aimantra.trends.service import items_out

View = Literal["trending", "prompts", "shortlisted", "picked", "rejected", "flagged"]
Resolver = Callable[[str], list[str]]


def _story(db: Session, story_id: uuid.UUID) -> Story:
    s = db.get(Story, story_id)
    if s is None or s.channel_id != get_channel(db).id or s.merged_into_id is not None:
        raise AppError(404, "not_found", "That topic doesn't exist.")
    return s


def _defaults(channel: Channel) -> tuple[str, int]:
    return str(channel.style_defaults.get("visual_style", "photo_story")), channel.target_seconds


# ---------------------------------------------------------------- listing


def _prompt_costs(db: Session, prompt_ids: list[uuid.UUID]) -> dict[str, Decimal]:
    if not prompt_ids:
        return {}
    rows = db.execute(
        select(CostEntry.subject_id, func.sum(CostEntry.cost_inr))
        .where(
            CostEntry.subject_type == "topic_prompt", CostEntry.subject_id.in_([str(i) for i in prompt_ids])
        )
        .group_by(CostEntry.subject_id)
    ).all()
    return {str(sid): Decimal(str(total)) for sid, total in rows}


def topics_out(db: Session, stories: list[Story]) -> list[TopicOut]:
    ids = [s.id for s in stories]
    items = items_out(db, ids)
    scores = {sc.story_id: sc for sc in db.scalars(select(StoryScore).where(StoryScore.story_id.in_(ids)))}
    videos = dict(
        db.execute(select(ContentItem.story_id, ContentItem.id).where(ContentItem.story_id.in_(ids))).all()
    )
    prompt_ids = [s.prompt_id for s in stories if s.prompt_id]
    prompts: dict[uuid.UUID, tuple[TopicPrompt, User]] = {}
    if prompt_ids:
        rows = db.execute(
            select(TopicPrompt, User)
            .join(User, User.id == TopicPrompt.author_id)
            .where(TopicPrompt.id.in_(prompt_ids))
        ).all()
        prompts = {p.id: (p, u) for p, u in rows}
    costs = _prompt_costs(db, prompt_ids)
    out = []
    for s in stories:
        sc = scores.get(s.id)
        info = None
        if s.prompt_id and s.prompt_id in prompts:
            p, author = prompts[s.prompt_id]
            ai = p.brief or {}
            info = PromptInfo(
                id=p.id,
                text=p.text,
                options=p.options,
                source_urls=p.source_urls,
                asset_ids=p.asset_ids,
                author_id=author.id,
                author_name=author.name or author.email,
                created_at=p.created_at,
                brief_model=p.brief_model,
                fit=ai.get("fit"),
                fit_reason=str(ai.get("fit_reason", "")),
                cost_inr=costs.get(str(p.id), Decimal(0)),
            )
        its = items.get(s.id, [])
        out.append(
            TopicOut(
                id=s.id,
                title=s.title,
                origin=s.origin,
                status=s.status,
                first_seen_at=s.first_seen_at,
                last_seen_at=s.last_seen_at,
                source_count=len({i.source_id for i in its}),
                items=its,
                angle_note=s.angle_note,
                brief=s.brief,
                safety_status=s.safety_status,
                safety_reason=s.safety_reason,
                score=ScoreOut(
                    total=sc.total,
                    weights_version=sc.weights_version,
                    components=sc.components,
                    reason=sc.reason,
                    flags=sc.flags,
                    model=sc.model,
                    cost_inr=sc.cost_inr,
                )
                if sc
                else None,
                prompt=info,
                content_item_id=videos.get(s.id),
            )
        )
    return out


def list_topics(db: Session, *, view: View, limit: int = 100) -> list[TopicOut]:
    """One tab of the inbox. `trending` is ranked by score (unscored last); rejected, merged and
    banned-topic stories never appear in it."""
    if scoring.apply_weights(db):
        db.flush()
    channel = get_channel(db)
    q = (
        select(Story)
        .outerjoin(StoryScore, StoryScore.story_id == Story.id)
        .where(Story.channel_id == channel.id, Story.merged_into_id.is_(None))
    )
    banned = func.coalesce(func.json_extract_path_text(StoryScore.flags, "banned_topic"), "") != ""
    if view == "trending":
        since = utcnow() - timedelta(hours=cluster.WINDOW_HOURS)
        q = q.where(
            Story.origin == StoryOrigin.trend,
            Story.status.in_([StoryStatus.new, StoryStatus.shortlisted]),
            Story.last_seen_at >= since,
            ~banned,
        ).order_by(StoryScore.total.desc().nulls_last(), Story.last_seen_at.desc())
    elif view == "prompts":
        q = q.where(Story.origin == StoryOrigin.prompt, Story.status != StoryStatus.rejected).order_by(
            Story.created_at.desc()
        )
    elif view == "flagged":
        q = q.where(Story.origin == StoryOrigin.trend, banned).order_by(Story.last_seen_at.desc())
    else:
        q = q.where(Story.status == StoryStatus(view)).order_by(Story.updated_at.desc())
    return topics_out(db, list(db.scalars(q.limit(limit))))


def topic(db: Session, story_id: uuid.UUID) -> TopicOut:
    return topics_out(db, [_story(db, story_id)])[0]


# ---------------------------------------------------------------- actions


def set_status(db: Session, *, actor: User, story_id: uuid.UUID, body: StatusChange) -> Story:
    s = _story(db, story_id)
    has_video = db.scalar(select(ContentItem.id).where(ContentItem.story_id == s.id)) is not None
    if has_video and body.status != "picked":
        raise AppError(409, "has_video", "This topic already has a video; it stays picked.")
    before = s.status
    s.status = StoryStatus(body.status)
    if body.angle_note is not None:
        s.angle_note = body.angle_note or None
    record(
        db,
        "topic.status",
        actor=actor,
        subject_type="story",
        subject_id=s.id,
        data={"title": s.title, "from": before.value, "to": s.status.value, "angle_note": s.angle_note},
    )
    return s


def update_brief(db: Session, *, actor: User, story_id: uuid.UUID, brief: Brief) -> Story:
    s = _story(db, story_id)
    if db.scalar(select(ContentItem.id).where(ContentItem.story_id == s.id)) is not None:
        raise AppError(
            409, "has_video", "This topic already has a video; change the plan on the video instead."
        )
    s.brief = brief.model_dump(mode="json")
    if s.origin == StoryOrigin.prompt:
        s.title = brief.title
    record(
        db, "topic.brief_edited", actor=actor, subject_type="story", subject_id=s.id, data={"brief": s.brief}
    )
    return s


def _check_links(urls: list[str], resolver: Resolver) -> None:
    for n, url in enumerate(urls, start=1):
        try:
            _check_url(url, resolver)
        except FetchError as e:
            raise AppError(422, "bad_link", f"Link {n}: {e}") from None


def _brief_from_ai(
    db: Session, channel: Channel, body: PromptCreate, prompt_id: uuid.UUID, actor: User
) -> llm.LLMResult[TopicBriefOut]:
    options = body.options.model_dump(exclude_none=True, mode="json")
    style, seconds = _defaults(channel)
    extra = scoring.channel_profile(channel) + f"\nDefault style: {style}\nDefault length: {seconds} seconds"
    user_text = f"<prompt>\n{body.text}\n</prompt>\nOptions chosen: {json.dumps(options)}"
    if body.source_urls:
        user_text += "\nLinks given as starting sources: " + ", ".join(body.source_urls)
    return llm.run(
        db,
        task="topic_brief",
        user_text=user_text,
        schema=TopicBriefOut,
        system_extra=extra,
        user_id=actor.id,
        subject_type="topic_prompt",
        subject_id=prompt_id,
    )


def _check_images(db: Session, asset_ids: list[uuid.UUID]) -> None:
    """Attached images must be in the library (uploaded first, so they are checked, cleaned and
    screened like any other) and not removed or blocked."""
    from aimantra.assets.models import Asset, AssetSafety

    for aid in asset_ids:
        a = db.get(Asset, aid)
        if a is None or a.removed_at is not None or a.kind != "image":
            raise AppError(422, "unknown_image", "One of the attached images isn't in the library.")
        if a.safety_status == AssetSafety.blocked:
            name = a.filename or "an attached image"
            raise AppError(422, "blocked_image", f"The safety check blocked {name}.")


def create_prompt(
    db: Session, *, actor: User, body: PromptCreate, resolver: Resolver = system_resolver
) -> PromptResult:
    """Save the prompt as typed, screen it, and (unless blocked) write a brief and a prompt story."""
    _check_links(body.source_urls, resolver)
    _check_images(db, body.asset_ids)
    channel = get_channel(db)
    pid = uuid.uuid4()
    screened = "\n".join(
        [body.text]
        + ([f"Tone: {body.options.tone}"] if body.options.tone else [])
        + [f"Link: {u}" for u in body.source_urls]
    )
    verdict = safety.check(
        db,
        subject_type="topic_prompt",
        subject_id=pid,
        text=screened,
        banned_topics=channel.banned_topics,
        user_id=actor.id,
    )
    prompt = TopicPrompt(
        id=pid,
        channel_id=channel.id,
        text=body.text,
        options=body.options.model_dump(exclude_none=True, mode="json"),
        source_urls=body.source_urls,
        asset_ids=[str(a) for a in dict.fromkeys(body.asset_ids)],
        safety_status=verdict.decision,
        safety_reason=verdict.reason,
        author_id=actor.id,
    )
    if verdict.decision == "block":
        db.add(prompt)
        db.flush()
        record(
            db,
            "topic.prompt_blocked",
            actor=actor,
            subject_type="topic_prompt",
            subject_id=pid,
            data={"reason": verdict.reason},
        )
        return PromptResult(
            prompt_id=pid,
            safety_status="block",
            safety_reason=verdict.reason,
            blocked=True,
            topic=None,
            cost_inr=_prompt_costs(db, [pid]).get(str(pid), Decimal(0)),
        )
    style, seconds = _defaults(channel)
    note = ""
    ai: dict[str, Any] | None = None
    try:
        result = _brief_from_ai(db, channel, body, pid, actor)
        ai = result.parsed.model_dump()
        prompt.brief, prompt.brief_model, prompt.prompt_version = (
            ai,
            f"{result.provider}:{result.model}",
            result.prompt_version,
        )
        title, angle, questions = result.parsed.title, result.parsed.angle, result.parsed.key_questions
    except (llm.LLMError, BudgetExceeded) as e:
        note = (
            f"The AI couldn't write a brief ({e}). "
            "A plain one was made from your prompt; edit it before generating."
        )
        title, angle, questions = " ".join(body.text.split())[:80], "", []
    brief = Brief(
        title=(title.strip() or " ".join(body.text.split())[:80])[:120],
        angle=angle[:1000],
        key_questions=[q[:300] for q in questions[:8]],
        style=body.options.style or VisualStyle(style),
        target_seconds=body.options.target_seconds or seconds,
        tone=body.options.tone or "",
    )
    db.add(prompt)
    db.flush()
    now = utcnow()
    story = Story(
        channel_id=channel.id,
        title=brief.title,
        origin=StoryOrigin.prompt,
        prompt_id=pid,
        first_seen_at=now,
        last_seen_at=now,
        status=StoryStatus.new,
        brief=brief.model_dump(mode="json"),
        safety_status=verdict.decision,
        safety_reason=verdict.reason,
    )
    db.add(story)
    db.flush()
    record(
        db,
        "topic.prompt_created",
        actor=actor,
        subject_type="topic_prompt",
        subject_id=pid,
        data={"story_id": str(story.id), "title": brief.title, "safety": verdict.decision},
    )
    return PromptResult(
        prompt_id=pid,
        safety_status=verdict.decision,
        safety_reason=verdict.reason,
        blocked=False,
        topic=topics_out(db, [story])[0],
        note=note,
        cost_inr=_prompt_costs(db, [pid]).get(str(pid), Decimal(0)),
    )


def _screen_text(db: Session, s: Story) -> str:
    parts = [s.title]
    if s.brief:
        questions = [str(q) for q in s.brief.get("key_questions", [])]
        parts += [str(s.brief.get("title", "")), str(s.brief.get("angle", "")), *questions]
        if s.brief.get("tone"):
            parts.append(f"Tone: {s.brief['tone']}")
    if s.angle_note:
        parts.append(f"Angle: {s.angle_note}")
    if s.prompt_id:
        p = db.get(TopicPrompt, s.prompt_id)
        if p is not None:
            parts.append(p.text)
    for its in items_out(db, [s.id]).values():
        parts += [i.title for i in its[:5]]
    return "\n".join(dict.fromkeys(x for x in parts if x))


def generate(db: Session, *, actor: User, story_id: uuid.UUID) -> tuple[ContentItem | None, safety.Outcome]:
    """Screen the topic as it stands now and, unless blocked, create its video and its first research
    pack (status "Research"). The caller commits either way, so the check and its cost are kept even
    when blocked, and then queues the research job."""
    s = _story(db, story_id)
    if s.status == StoryStatus.rejected:
        raise AppError(409, "rejected", "This topic was rejected; move it back before generating.")
    if db.scalar(select(ContentItem.id).where(ContentItem.story_id == s.id)) is not None:
        raise AppError(409, "exists", "This topic already has a video.")
    channel = get_channel(db)
    verdict = safety.check(
        db,
        subject_type="story",
        subject_id=s.id,
        text=_screen_text(db, s),
        banned_topics=channel.banned_topics,
        user_id=actor.id,
    )
    s.safety_status, s.safety_reason = verdict.decision, verdict.reason
    if verdict.decision == "block":
        record(
            db,
            "topic.generate_blocked",
            actor=actor,
            subject_type="story",
            subject_id=s.id,
            data={"title": s.title, "reason": verdict.reason},
        )
        return None, verdict
    title = str((s.brief or {}).get("title") or s.title)[:300]
    item = ContentItem(
        channel_id=channel.id,
        story_id=s.id,
        working_title=title,
        status=ItemStatus.idea,
        created_by=actor.id,
        assignee_id=actor.id,
    )
    db.add(item)
    s.status = StoryStatus.picked
    db.flush()
    record(
        db,
        "video.created",
        actor=actor,
        subject_type="content_item",
        subject_id=item.id,
        data={"title": title, "story_id": str(s.id), "origin": s.origin.value, "safety": verdict.decision},
    )
    research.start(db, actor=actor, item=item)  # the chain: research (F5) → script (F6) → Script review
    return item, verdict


def list_videos(db: Session) -> list[VideoOut]:
    rows = db.execute(
        select(ContentItem, Story, User)
        .join(Story, Story.id == ContentItem.story_id)
        .join(User, User.id == ContentItem.created_by)
        .where(ContentItem.channel_id == get_channel(db).id)
        .order_by(ContentItem.created_at.desc())
    ).all()
    return [
        VideoOut(
            id=c.id,
            working_title=c.working_title,
            status=c.status,
            origin=s.origin.value,
            story_id=s.id,
            created_by=u.id,
            created_by_name=u.name or u.email,
            created_at=c.created_at,
            safety_status=s.safety_status,
        )
        for c, s, u in rows
    ]
