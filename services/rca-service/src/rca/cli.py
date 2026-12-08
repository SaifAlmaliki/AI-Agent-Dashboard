"""Operator commands, run inside the API container:
`docker compose exec rca-api python -m rca.cli create-admin --email … --name …`."""

import argparse
import asyncio
import sys
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncEngine

from rca.core.db import create_engine
from rca.core.errors import DomainError
from rca.core.security import generate_password
from rca.core.settings import get_settings
from rca.domains.users import service

PROMOTE_QUESTION = (
    "That email already has an account. Promote it to admin, set this password, re-enable it "
    "and sign it out everywhere? [y/N] "
)
NOTHING_CHANGED = "Nothing changed."


def _engine() -> AsyncEngine:
    return create_engine(get_settings().RCA_DATABASE_URL)


async def _create_admin(
    name: str, email: str, password: str, *, yes: bool, ask: Callable[[str], str]
) -> str:
    """Creates the admin, or promotes the account that has this email once the user agrees.
    Returns what happened, in words."""
    engine = _engine()
    try:
        # Look first: the password is only hashed (slowly) for the path that is taken
        if await service.email_exists(engine, email):
            if not yes and ask(PROMOTE_QUESTION).strip().lower() != "y":
                return NOTHING_CHANGED
            await service.promote_to_admin(engine, email=email, password=password)
            return f"Promoted {email} to admin."
        await service.create_admin(engine, name=name, email=email, password=password)
        return f"Created admin {email}."
    finally:
        await engine.dispose()


def create_admin(args: argparse.Namespace, ask: Callable[[str], str]) -> int:
    generated = args.password is None
    password = generate_password() if generated else args.password
    try:
        outcome = asyncio.run(_create_admin(args.name, args.email, password, yes=args.yes, ask=ask))
    except DomainError as exc:
        print(exc.detail, file=sys.stderr)
        return 1
    except EOFError:
        print("No answer to the question. Pass --yes to promote the account.", file=sys.stderr)
        return 1
    print(outcome)
    if generated and outcome != NOTHING_CHANGED:
        print(f"Password: {password}")
        print("Store this password somewhere safe. It won't be shown again.")
    return 0


def main(argv: list[str] | None = None, ask: Callable[[str], str] = input) -> int:
    parser = argparse.ArgumentParser(prog="python -m rca.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="create an admin, or promote an account")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument("--password", help="default: a generated one, printed once")
    admin.add_argument("--yes", action="store_true", help="promote an existing account unasked")
    args = parser.parse_args(argv)
    return create_admin(args, ask)


if __name__ == "__main__":
    sys.exit(main())
