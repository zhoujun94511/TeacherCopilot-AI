import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    plan_type: str = Field(default="personal", pattern=r"^(personal|team)$")


class WorkspaceItem(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    plan_type: str
    role: str
    created_at: datetime


class CreateClassRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    grade_level: str | None = Field(default=None, max_length=32)
    enrollment_year: int | None = Field(default=None, ge=2000, le=2100)
    seat_columns: int = Field(default=6, ge=3, le=10)


class ClassItem(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    grade_level: str | None
    enrollment_year: int | None
    seat_columns: int
    status: str
    version: int
    student_count: int = 0
    created_at: datetime
