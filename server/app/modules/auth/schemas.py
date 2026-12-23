import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)
    workspace_name: str | None = Field(default=None, max_length=120)
    device_identifier: str = Field(default="web-default", min_length=1, max_length=128)
    platform: Literal["web", "android", "ios"] = "web"
    device_name: str | None = Field(default=None, max_length=128)


class LoginRequest(BaseModel):
    username_or_email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)
    device_identifier: str = Field(default="web-default", min_length=1, max_length=128)
    platform: Literal["web", "android", "ios"] = "web"
    device_name: str | None = Field(default=None, max_length=128)
    app_version: str | None = Field(default=None, max_length=32)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=256)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=256)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UpdateProfileRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None


class UserProfile(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    display_name: str
    is_active: bool
    is_platform_admin: bool = False
    created_at: datetime


class WorkspaceSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    role: str


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int
    device_id: uuid.UUID
    user: UserProfile
    workspaces: list[WorkspaceSummary]


class DeviceItem(BaseModel):
    id: uuid.UUID
    device_identifier: str
    platform: str
    device_name: str | None
    app_version: str | None
    is_revoked: bool
    last_seen_at: datetime


class QrLoginCreateRequest(BaseModel):
    device_identifier: str = Field(default="web-browser", min_length=1, max_length=128)
    device_name: str | None = Field(default="Web Browser", max_length=128)
