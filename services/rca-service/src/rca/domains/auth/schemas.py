from datetime import datetime

from rca.core.app_model import AppModel
from rca.core.permissions import Role


class SignInIn(AppModel):
    email: str
    password: str


class SignInOut(AppModel):
    token: str
    expires_at: datetime
    must_change_password: bool


class ChangePasswordIn(AppModel):
    current: str
    next: str


class UserOut(AppModel):
    id: str
    email: str
    name: str
    image: str | None
    role: Role
    must_change_password: bool


class SessionOut(AppModel):
    user: UserOut
    permissions: list[str]
    expires_at: datetime
