"""Where a video is and who moves it on: one line for the board card and the steps on the video page.

Worked out from what is already stored (the research pack, the draft status, the script versions and
their approval, the pictures and the voice-over), so nothing new is saved. `who` is from the point of
view of the person looking: "you" when the next move is theirs, "others" when it waits for someone else.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aimantra.assets.models import SceneAsset
from aimantra.audio.models import AudioTrack
from aimantra.editorial.models import ContentItem, ContentVersion, ItemStatus
from aimantra.editorial.schemas import Progress
from aimantra.identity.models import User
from aimantra.identity.permissions import Permission, allowed
from aimantra.identity.service import get_team_settings
from aimantra.research.models import PackStatus, ResearchPack

# The steps shown on the video page, in order. The board's columns map onto them.
STEPS = ("Research", "Script", "Review", "Pictures and voice", "Video", "Publish")
_STEP = {
    ItemStatus.idea: 0,
    ItemStatus.research: 0,
    ItemStatus.script: 1,
    ItemStatus.script_review: 2,
    ItemStatus.production: 3,
    ItemStatus.video_review: 4,
    ItemStatus.ready: 5,
    ItemStatus.published: 5,
}


def _ordinal(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def _p(item: ContentItem, who: str, text: str, *, busy: bool = False) -> Progress:
    return Progress(step=_STEP[item.status], steps=list(STEPS), who=who, text=text, busy=busy)


def _research(db: Session, item: ContentItem, pack: ResearchPack | None, viewer: User) -> Progress:
    from aimantra.editorial.service import can_draft

    edit = allowed(viewer.role, Permission.scripts_edit)
    if pack is None:
        return _p(item, "you" if edit else "others", "Not started: open it and start the research.")
    if pack.status == PackStatus.queued:
        ahead = db.scalar(
            select(func.count())
            .select_from(ResearchPack)
            .where(
                ResearchPack.status.in_((PackStatus.queued, PackStatus.reading, PackStatus.researching)),
                ResearchPack.created_at < pack.created_at,
            )
        )
        if ahead:
            return _p(item, "studio", f"Queued for research ({_ordinal(ahead + 1)} in line).", busy=True)
        return _p(item, "studio", "Research is about to start.", busy=True)
    if pack.status == PackStatus.reading:
        return _p(item, "studio", "Reading the source articles…", busy=True)
    if pack.status == PackStatus.researching:
        return _p(item, "studio", "Researching: the AI is checking facts and sources…", busy=True)
    if pack.status == PackStatus.blocked:
        return _p(item, "problem", "The safety check blocked the research. Open it to see why.")
    if pack.status == PackStatus.failed:
        return _p(item, "problem", "Research failed. Open it to see why and run it again.")
    if pack.status == PackStatus.cancelled:
        return _p(item, "you" if edit else "others", "Research was cancelled. Open it to run it again.")
    # ready
    if item.draft_status == "queued":
        return _p(item, "studio", "Research done. The first script is queued…", busy=True)
    if item.draft_status == "running":
        return _p(item, "studio", "Research done. Writing the first script…", busy=True)
    if item.draft_status == "failed":
        return _p(item, "problem", "Writing the first script failed. Open the Script tab to try again.")
    if can_draft(db, item):
        return _p(
            item, "you" if edit else "others", "Research is ready. Open the Script tab and write the script."
        )
    return _p(item, "others", "Research is ready.")


def _review(db: Session, item: ContentItem, v: ContentVersion, viewer: User) -> Progress:
    from aimantra.editorial.service import REVIEWERS, _name, _reviewers

    if v.safety_status == "block":
        return _p(item, "problem", "The safety check blocked this script. Edit it and save a new version.")
    rule = get_team_settings(db).approval_rule_enabled
    writer = v.author_id or v.requested_by
    can_approve = viewer.role in REVIEWERS and not (rule and viewer.id == writer)
    check = " The safety check asks for a careful look." if v.safety_status == "review" else ""
    if can_approve:
        return _p(item, "you", f"Your turn: read script v{v.number}, then approve it or send it back.{check}")
    others = [u for u in _reviewers(db) if not (rule and u == writer)]
    if not others:
        return _p(
            item,
            "problem",
            "Nobody else can approve it. Invite a Reviewer, or an Owner can turn off the approval rule "
            "in Settings → Team.",
        )
    names = ", ".join(_name(db, u) for u in others[:2]) + (" or others" if len(others) > 2 else "")
    mine = " (you wrote or asked for it)" if rule and viewer.id == writer else ""
    return _p(item, "others", f"Waiting for {names} to approve it{mine}.{check}")


def _production(db: Session, item: ContentItem, v: ContentVersion, viewer: User) -> Progress:
    from aimantra.assets.service import PICTURE_KINDS

    edit = allowed(viewer.role, Permission.scripts_edit)
    who = "you" if edit else "others"
    need = {s["index"] for s in v.payload.get("scenes", []) if s["visual"]["kind"] in PICTURE_KINDS}
    have = set(db.scalars(select(SceneAsset.scene_index).where(SceneAsset.version_id == v.id)))
    missing = len(need - have)
    track = db.scalar(
        select(AudioTrack)
        .where(AudioTrack.item_id == item.id, AudioTrack.version_id == v.id)
        .order_by(AudioTrack.number.desc())
    )
    if track is not None and track.status in ("queued", "working"):
        return _p(item, "studio", "Making the voice-over…", busy=True)
    from aimantra.assets import pictures as making

    if n := making.running(db, v.id):
        return _p(item, "studio", f"Making {n} picture{'s' if n != 1 else ''}…", busy=True)
    pictures = f"choose pictures for {missing} scene{'s' if missing != 1 else ''}" if missing else ""
    if track is not None and track.status == "failed":
        return _p(item, "problem", "The voice-over failed. Open the Voice tab to see why and try again.")
    voice = "" if track is not None and track.status == "ready" else "make the voice-over"
    todo = " and ".join(x for x in (pictures, voice) if x)
    if todo:
        return _p(item, who, f"Script approved. Next: {todo}.")
    return _render(db, item, v, viewer)


def _render(db: Session, item: ContentItem, v: ContentVersion, viewer: User) -> Progress:
    from aimantra.render.models import Render, RenderStatus
    from aimantra.render.service import queue_position

    who = "you" if allowed(viewer.role, Permission.video_render) else "others"
    r = db.scalar(select(Render).where(Render.version_id == v.id).order_by(Render.number.desc()).limit(1))
    if r is None:
        return _p(item, who, "Pictures and voice-over are done. Next: render the video (Video tab).")
    if r.status == RenderStatus.queued:
        n = queue_position(db, r) or 1
        return _p(item, "studio", f"Waiting to render ({_ordinal(n)} in line)…", busy=True)
    if r.status == RenderStatus.rendering:
        return _p(item, "studio", "Rendering the video…", busy=True)
    if r.status == RenderStatus.checking:
        return _p(item, "studio", "Checking the video…", busy=True)
    if r.status == RenderStatus.failed:
        return _p(item, "problem", "The render failed. Open the Video tab to see why and try again.")
    failed = [c["label"].lower() for c in r.checks if not c["ok"]]
    if failed:
        return _p(item, "problem", f"The video failed its checks ({', '.join(failed)}). See the Video tab.")
    return _p(item, "others", "The video is rendered and passed its checks. Video review comes next.")


def progress(db: Session, item: ContentItem, viewer: User, latest: ContentVersion | None) -> Progress:
    from aimantra.editorial.service import _approval
    from aimantra.research.service import latest_pack

    if item.status in (ItemStatus.idea, ItemStatus.research):
        return _research(db, item, latest_pack(db, item.id), viewer)
    edit = allowed(viewer.role, Permission.scripts_edit)
    who = "you" if edit else "others"
    if item.status == ItemStatus.script:
        if item.draft_status in ("queued", "running"):
            return _p(item, "studio", "Writing a new script draft…", busy=True)
        if item.draft_status == "failed":
            return _p(item, "problem", "The script draft failed. Open the Script tab to try again.")
        a = _approval(db, latest) if latest else None
        if a is not None and a.decision.value == "rejected":
            return _p(item, who, "Sent back by the reviewer. Read their note, edit the script and save it.")
        return _p(item, who, "Write or edit the script. Saving it sends it for review.")
    if latest is None:
        return _p(item, "others", "No script yet.")
    if item.status == ItemStatus.script_review:
        if item.draft_status in ("queued", "running"):
            return _p(item, "studio", "Writing a new script draft…", busy=True)
        return _review(db, item, latest, viewer)
    if item.status == ItemStatus.production:
        return _production(db, item, latest, viewer)
    if item.status == ItemStatus.video_review:
        return _p(item, "others", "The video is waiting for review.")
    if item.status == ItemStatus.ready:
        return _p(item, "others", "Ready to publish.")
    return _p(item, "others", "Published.")
