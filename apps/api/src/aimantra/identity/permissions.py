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


_EVERYONE = frozenset(Role)

ROLE_PERMISSIONS: dict[Permission, frozenset[Role]] = {
    Permission.self: _EVERYONE,
    Permission.team_manage: frozenset({Role.owner}),
    Permission.activity_view: _EVERYONE,
    Permission.settings_view: _EVERYONE,
    Permission.settings_manage: frozenset({Role.owner}),
    Permission.channel_view: _EVERYONE,
    Permission.channel_manage: frozenset({Role.owner}),
}


def allowed(role: Role, permission: Permission) -> bool:
    return role in ROLE_PERMISSIONS[permission]


def permissions_for(role: Role) -> list[str]:
    return sorted(p.value for p in Permission if allowed(role, p))
