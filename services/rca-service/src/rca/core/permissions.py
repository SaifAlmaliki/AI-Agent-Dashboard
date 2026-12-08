"""The one table of what each role may do. Endpoints ask for a `Permission` through
`rca.api.deps.require`; nothing else looks at roles."""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Literal, get_args


class Permission(StrEnum):
    PLANT_READ = "plant.read"
    INCIDENTS_READ = "incidents.read"
    INCIDENTS_DISMISS = "incidents.dismiss"
    AGENTS_USE = "agents.use"
    PLANT_CONFIGURE = "plant.configure"
    RCA_APPROVE = "rca.approve"
    USERS_MANAGE = "users.manage"
    USAGE_READ_ALL = "usage.read_all"


Role = Literal["operator", "engineer", "admin"]
ROLES: frozenset[str] = frozenset(get_args(Role))

_OPERATOR = frozenset(
    {
        Permission.PLANT_READ,
        Permission.INCIDENTS_READ,
        Permission.INCIDENTS_DISMISS,
        Permission.AGENTS_USE,
    }
)
_ENGINEER = _OPERATOR | {Permission.PLANT_CONFIGURE, Permission.RCA_APPROVE}
_ADMIN = _ENGINEER | {Permission.USERS_MANAGE, Permission.USAGE_READ_ALL}

ROLE_PERMISSIONS: Mapping[Role, frozenset[Permission]] = MappingProxyType(
    {"operator": _OPERATOR, "engineer": _ENGINEER, "admin": _ADMIN}
)


def normalise_role(role: str) -> str:
    """Read the retired `member` role as `operator` (until Task 5 removes it everywhere)."""
    return "operator" if role == "member" else role


def permissions_for(role: str) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())
