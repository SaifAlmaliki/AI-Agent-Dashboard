from rca.core.permissions import (
    ROLE_PERMISSIONS,
    ROLES,
    Permission,
    normalise_role,
    permissions_for,
)

P = Permission
OPERATOR = {P.PLANT_READ, P.INCIDENTS_READ, P.INCIDENTS_DISMISS, P.AGENTS_USE}
ENGINEER = OPERATOR | {P.PLANT_CONFIGURE, P.RCA_APPROVE}
ADMIN = ENGINEER | {P.USERS_MANAGE, P.USAGE_READ_ALL}


def test_role_table_matches_the_spec():
    assert ROLE_PERMISSIONS == {"operator": OPERATOR, "engineer": ENGINEER, "admin": ADMIN}
    assert ROLES == {"operator", "engineer", "admin"}


def test_permission_values():
    assert {p.value for p in Permission} == {
        "plant.read",
        "incidents.read",
        "incidents.dismiss",
        "agents.use",
        "plant.configure",
        "rca.approve",
        "users.manage",
        "usage.read_all",
    }


def test_normalise_role_reads_member_as_operator():
    assert normalise_role("member") == "operator"
    assert [normalise_role(r) for r in ("operator", "engineer", "admin", "root")] == [
        "operator",
        "engineer",
        "admin",
        "root",
    ]
    assert permissions_for(normalise_role("member")) == OPERATOR


def test_unknown_role_has_no_permissions():
    assert permissions_for("member") == frozenset()
    assert permissions_for("root") == frozenset()
    assert permissions_for("admin") == ADMIN
