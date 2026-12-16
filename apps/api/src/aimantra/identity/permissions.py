"""What each role may do (docs/02 §3). One permission per endpoint, checked in the API.

Later features add their permissions here, so the whole policy reads in one place."""

from __future__ import annotations

import enum

from aimantra.identity.models import Role


class Permission(enum.StrEnum):
    self = "self"  # anything about one's own account: who am I, sign out
    team_manage = "team.manage"  # People screen: invite, change role, disable, revoke sessions
    activity_view = "activity.view"
    settings_view = "settings.view"
    settings_manage = "settings.manage"  # approval rule, budget cap, API keys, feature flags
    channel_view = "channel.view"
    channel_manage = "channel.manage"  # edit the channel profile (F2)
    sources_view = "sources.view"  # trend sources and their status (F3)
    sources_manage = "sources.manage"  # add, edit, turn off or delete sources
    sources_fetch = "sources.fetch"  # "fetch now"
    stories_view = "stories.view"
    stories_act = "stories.act"  # shortlist, reject, pick, edit a brief, start from a prompt, Generate (F4)
    videos_view = "videos.view"
    research_view = "research.view"
    research_edit = "research.edit"  # run, cancel, add, edit or remove claims (F5)
    scripts_edit = "scripts.edit"  # draft, edit, rewrite a scene, comment, assign (F6)
    scripts_approve = "scripts.approve"  # approve or reject a script version (F6)
    assets_view = "assets.view"
    assets_edit = "assets.edit"  # upload, describe, remove own, pick pictures for scenes, suggestions (F7)
    assets_clear = "assets.clear"  # allow an image the safety screen sent for review (F7)
    audio_edit = "audio.edit"  # make or redo a video's voice-over, choose its music (F8)
    video_render = "video.render"  # render a video from its approved script, voice and pictures (F9)


_EVERYONE = frozenset(Role)

ROLE_PERMISSIONS: dict[Permission, frozenset[Role]] = {
    Permission.self: _EVERYONE,
    Permission.team_manage: frozenset({Role.owner}),
    Permission.activity_view: _EVERYONE,
    Permission.settings_view: _EVERYONE,
    Permission.settings_manage: frozenset({Role.owner}),
    Permission.channel_view: _EVERYONE,
    Permission.channel_manage: frozenset({Role.owner}),
    Permission.sources_view: _EVERYONE,
    Permission.sources_manage: frozenset({Role.owner}),
    Permission.sources_fetch: _EVERYONE,  # Editors pick topics (docs/02 §3), so they can refresh them
    Permission.stories_view: _EVERYONE,
    Permission.stories_act: _EVERYONE,  # docs/02 F4: anyone on the team can start a video
    Permission.videos_view: _EVERYONE,
    Permission.research_view: _EVERYONE,
    Permission.scripts_edit: _EVERYONE,
    Permission.scripts_approve: frozenset({Role.owner, Role.reviewer}),  # docs/02 §3
    Permission.research_edit: _EVERYONE,  # docs/02 §3: Editors and Reviewers research; Owners do everything
    Permission.assets_view: _EVERYONE,
    Permission.assets_edit: _EVERYONE,  # docs/02 §3: Editors make videos; everyone can add pictures
    Permission.assets_clear: frozenset({Role.owner, Role.reviewer}),  # the same people who approve
    Permission.audio_edit: _EVERYONE,  # docs/02 §3: Editors make videos; the free voice costs nothing
    Permission.video_render: _EVERYONE,  # docs/02 §3: Editors make videos; rendering is free (the Mac)
}


def allowed(role: Role, permission: Permission) -> bool:
    return role in ROLE_PERMISSIONS[permission]


def permissions_for(role: Role) -> list[str]:
    return sorted(p.value for p in Permission if allowed(role, p))
