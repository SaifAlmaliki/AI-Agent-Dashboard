from datetime import datetime

from pydantic import Field

from rca.core.app_model import AppModel
from rca.core.permissions import Role
from rca.core.security import MAX_LENGTH

MAX_EMAIL_LENGTH = 254  # RFC 5321 path limit


class SignInIn(AppModel):
    """Bounded so an oversized field is refused before any hashing."""

    email: str = Field(max_length=MAX_EMAIL_LENGTH)
    password: str = Field(max_length=MAX_LENGTH)


class SignInOut(AppModel):
    token: str
    expires_at: datetime
    must_change_password: bool


class ChangePasswordIn(AppModel):
    current: str
    next: str


class SetupStatusOut(AppModel):
    has_admin: bool


class UserOut(AppModel):
    id: str
    email: str
    name: str
    image: str | None
    role: Role
    must_change_password: bool


class StreamTokenOut(AppModel):
    token: str
    expires_in: int  # seconds


class SessionOut(AppModel):
    user: UserOut
    permissions: list[str]
    expires_at: datetime
