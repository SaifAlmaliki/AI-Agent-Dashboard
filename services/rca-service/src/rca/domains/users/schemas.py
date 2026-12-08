from datetime import datetime
from typing import Literal

from pydantic import Field

from rca.core.app_model import AppModel
from rca.core.permissions import Role
from rca.domains.auth.schemas import MAX_EMAIL_LENGTH

MAX_NAME_LENGTH = 200


class UserAdminOut(AppModel):
    id: str
    name: str
    email: str
    role: Role
    disabled: bool
    must_change_password: bool
    created_at: datetime
    last_sign_in_at: datetime | None


class CreateUserIn(AppModel):
    name: str = Field(max_length=MAX_NAME_LENGTH)
    email: str = Field(max_length=MAX_EMAIL_LENGTH)
    role: Role
    password: str


class ResetPasswordIn(AppModel):
    password: str


class SetRoleIn(AppModel):
    role: Role


class DisableIn(AppModel):
    intent: Literal["disable", "delete"]


class BrowserRef(AppModel):
    agent_id: str
    context_id: str
    session_id: str | None


class UserCleanup(AppModel):
    """What Node must clean up outside the database before the account is deleted."""

    browsers: list[BrowserRef]


class GeneratedPassword(AppModel):
    password: str
