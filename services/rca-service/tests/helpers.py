"""Shared test helpers: fake principals and assertions. App-row builders live in
`tests/fixtures/builders.py`, never here."""

from rca.core.auth import Principal
from rca.core.security import RunClaims

BAD_ID = "not-a-uuid"


class StaticPrincipals:
    """A `PrincipalSource` over fixed tables: session tokens by token, run principals by task id."""

    def __init__(
        self, sessions: dict[str, Principal], runs: dict[str, Principal] | None = None
    ) -> None:
        self.sessions = sessions
        self.runs = runs or {}

    async def for_session(self, token: str) -> Principal | None:
        return self.sessions.get(token)

    async def for_run(self, claims: RunClaims) -> Principal | None:
        return self.runs.get(claims.task_id)


async def assert_not_found_for_bad_ids(
    client, method: str, path_template: str, headers: dict, foreign_id: str, json=None
) -> None:
    """A malformed id and another user's id both answer 404 `not_found`, never 500 or 403.
    `path_template` holds one `{id}`; `json` is the body for routes that need one."""
    for bad in (BAD_ID, foreign_id):
        r = await client.request(method, path_template.format(id=bad), headers=headers, json=json)
        assert r.status_code == 404, (bad, r.status_code, r.text)
        assert r.json()["code"] == "not_found", (bad, r.text)
