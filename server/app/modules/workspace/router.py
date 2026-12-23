import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_get, db_scalar_one_or_none, get_db
from app.core.dependencies import (
    AuthContext,
    WorkspaceContext,
    ensure_class_access,
    get_auth_context,
    get_workspace_context,
)
from app.core.exceptions import AppError, ok_response
from app.models.audit import AuditLog
from app.models.auth import User
from app.models.base import utcnow
from app.models.core_business import Student
from app.models.workspace import ClassMember, Classroom, Workspace, WorkspaceMember
from app.modules.workspace.class_ops_router import router as _class_ops_router
from app.modules.workspace.schemas import (
    ClassItem,
    CreateClassRequest,
    CreateWorkspaceRequest,
    WorkspaceItem,
)

router = APIRouter(tags=["workspaces"])
router.include_router(_class_ops_router)


@router.get("/workspaces")
async def list_workspaces(
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(
            WorkspaceMember.user_id == auth.user.id,
            WorkspaceMember.status == "active",
            Workspace.archived_at.is_(None),
        )
        .order_by(Workspace.created_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    items = [
        WorkspaceItem(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            plan_type=ws.plan_type,
            role=role,
            created_at=ws.created_at,
        ).model_dump(mode="json")
        for ws, role in rows
    ]
    return ok_response({"items": items}, "success", getattr(request.state, "request_id", ""))


@router.post("/workspaces")
async def create_workspace(
    req: CreateWorkspaceRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    ws = Workspace(
        name=req.name.strip(),
        slug=f"ws-{uuid.uuid4().hex[:10]}",
        owner_id=auth.user.id,
        plan_type=req.plan_type,
    )
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=auth.user.id, role="owner", status="active"))
    db.add(
        AuditLog(
            workspace_id=ws.id,
            actor_id=auth.user.id,
            device_id=auth.device.id,
            action="workspace.create",
            entity_type="workspace",
            entity_id=str(ws.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    item = WorkspaceItem(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        plan_type=ws.plan_type,
        role="owner",
        created_at=ws.created_at,
    )
    return ok_response(item.model_dump(mode="json"), "工作空间已创建", getattr(request.state, "request_id", ""))


class InviteWorkspaceMemberRequest(BaseModel):
    identifier: str = Field(min_length=2, max_length=120)
    role: Literal["owner", "admin", "teacher", "viewer"] = "teacher"


class UpdateWorkspaceMemberRequest(BaseModel):
    role: Literal["owner", "admin", "teacher", "viewer"]


async def _require_workspace_membership(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, *, require_admin: bool = False
) -> WorkspaceMember:
    ws = await db_get(db, Workspace, workspace_id)
    if ws is None or ws.archived_at is not None:
        raise AppError("WORKSPACE_NOT_FOUND", "工作空间不存在", status_code=404)
    membership = await db_scalar_one_or_none(
        db,
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.status == "active",
        ),
    )
    if membership is None:
        raise AppError("PERMISSION_DENIED", "无权访问该工作空间", status_code=403)
    if require_admin and membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间所有者或管理员可管理成员", status_code=403)
    return membership


@router.get("/workspaces/{workspace_id}/members")
async def list_workspace_members(
    workspace_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    caller = await _require_workspace_membership(db, workspace_id, auth.user.id, require_admin=False)
    rows = (await db.execute(select(WorkspaceMember, User)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.status == "active",
            )
            .order_by(WorkspaceMember.created_at.asc())
        )
    ).all()
    items = [
        {
            "id": str(m.id),
            "workspace_id": str(m.workspace_id),
            "user_id": str(u.id),
            "username": u.username,
            "display_name": u.display_name,
            "email": u.email,
            "role": m.role,
            "status": m.status,
            "created_at": m.created_at.isoformat(),
        }
        for m, u in rows
    ]
    return ok_response(
        {"items": items, "caller_role": caller.role},
        "success",
        getattr(request.state, "request_id", ""),
    )


@router.post("/workspaces/{workspace_id}/members")
async def add_workspace_member(
    workspace_id: uuid.UUID,
    req: InviteWorkspaceMemberRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    caller = await _require_workspace_membership(db, workspace_id, auth.user.id, require_admin=True)
    if req.role == "owner" and caller.role != "owner":
        raise AppError("PERMISSION_DENIED", "仅工作空间所有者可授予 owner 角色", status_code=403)

    ident = req.identifier.strip()
    ident_lower = ident.lower()
    target_user = await db_scalar_one_or_none(
        db,
        select(User)
        .where(
            User.is_active.is_(True),
            or_(func.lower(User.username) == ident_lower, User.email == ident_lower),
        )
        .limit(1),
    )
    if target_user is None:
        raise AppError("RESOURCE_NOT_FOUND", f"未找到已注册账号：{ident}", status_code=404)

    existing = await db_scalar_one_or_none(
        db,
        select(WorkspaceMember)
        .where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user.id,
        )
        .with_for_update(),
    )
    member: Any
    if existing is not None:
        if existing.status == "active":
            raise AppError("WORKSPACE_MEMBER_EXISTS", "该用户已是当前工作空间成员", status_code=409)
        existing.status = "active"
        existing.role = req.role
        member = existing
    else:
        try:
            async with db.begin_nested():
                member = WorkspaceMember(
                    workspace_id=workspace_id,
                    user_id=target_user.id,
                    role=req.role,
                    status="active",
                )
                db.add(member)
                await db.flush()
        except IntegrityError as exc:
            raise AppError("WORKSPACE_MEMBER_EXISTS", "该用户已是当前工作空间成员", status_code=409) from exc

    db.add(
        AuditLog(
            workspace_id=workspace_id,
            actor_id=auth.user.id,
            device_id=auth.device.id,
            action="workspace.member_add",
            entity_type="workspace_member",
            entity_id=str(member.id),
            details={"target_user_id": str(target_user.id), "role": req.role},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {
            "id": str(member.id),
            "workspace_id": str(member.workspace_id),
            "user_id": str(target_user.id),
            "username": target_user.username,
            "display_name": target_user.display_name,
            "email": target_user.email,
            "role": member.role,
            "status": member.status,
        },
        "成员已加入工作空间",
        getattr(request.state, "request_id", ""),
    )


@router.patch("/workspaces/{workspace_id}/members/{member_id}")
async def update_workspace_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    req: UpdateWorkspaceMemberRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    caller = await _require_workspace_membership(db, workspace_id, auth.user.id, require_admin=True)
    member = await db_get(db, WorkspaceMember, member_id)
    if member is None or member.workspace_id != workspace_id or member.status != "active":
        raise AppError("RESOURCE_NOT_FOUND", "工作空间成员不存在", status_code=404)
    if (member.role == "owner" or req.role == "owner") and caller.role != "owner":
        raise AppError("PERMISSION_DENIED", "仅工作空间所有者可调整 owner 角色", status_code=403)
    if member.role == "owner" and req.role != "owner":
        owner_count = len(
            (
                await db.execute(
                    select(WorkspaceMember.id)
                    .where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.role == "owner",
                        WorkspaceMember.status == "active",
                    )
                    .with_for_update()
                )
            ).all()
        )
        if owner_count <= 1:
            raise AppError("WORKSPACE_LAST_OWNER", "工作空间至少需保留一名所有者", status_code=400)

    old_role = member.role
    member.role = req.role
    db.add(
        AuditLog(
            workspace_id=workspace_id,
            actor_id=auth.user.id,
            device_id=auth.device.id,
            action="workspace.member_role_update",
            entity_type="workspace_member",
            entity_id=str(member.id),
            details={"old_role": old_role, "new_role": req.role},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response(
        {"id": str(member.id), "role": member.role},
        "成员角色已更新",
        getattr(request.state, "request_id", ""),
    )


@router.delete("/workspaces/{workspace_id}/members/{member_id}")
async def remove_workspace_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
):
    caller = await _require_workspace_membership(db, workspace_id, auth.user.id, require_admin=True)
    member = await db_get(db, WorkspaceMember, member_id)
    if member is None or member.workspace_id != workspace_id or member.status != "active":
        raise AppError("RESOURCE_NOT_FOUND", "工作空间成员不存在", status_code=404)
    if member.role == "owner" and caller.role != "owner":
        raise AppError("PERMISSION_DENIED", "仅工作空间所有者可移除 owner", status_code=403)
    if member.role == "owner":
        owner_count = len(
            (
                await db.execute(
                    select(WorkspaceMember.id)
                    .where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.role == "owner",
                        WorkspaceMember.status == "active",
                    )
                    .with_for_update()
                )
            ).all()
        )
        if owner_count <= 1:
            raise AppError("WORKSPACE_LAST_OWNER", "无法移除工作空间最后一名所有者", status_code=400)

    member.status = "removed"
    await db.execute(
        delete(ClassMember).where(
            ClassMember.workspace_id == workspace_id,
            ClassMember.user_id == member.user_id,
        )
    )
    db.add(
        AuditLog(
            workspace_id=workspace_id,
            actor_id=auth.user.id,
            device_id=auth.device.id,
            action="workspace.member_remove",
            entity_type="workspace_member",
            entity_id=str(member.id),
            details={"target_user_id": str(member.user_id)},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response({"id": str(member.id), "status": "removed"}, "成员已移除", getattr(request.state, "request_id", ""))


@router.get("/classes")
async def list_classes(
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role in ("owner", "admin"):
        stmt = (
            select(Classroom)
            .where(Classroom.workspace_id == ws_ctx.workspace.id, Classroom.deleted_at.is_(None))
            .order_by(Classroom.name.asc())
        )
    else:
        stmt = (
            select(Classroom)
            .join(ClassMember, ClassMember.class_id == Classroom.id)
            .where(
                Classroom.workspace_id == ws_ctx.workspace.id,
                Classroom.deleted_at.is_(None),
                ClassMember.user_id == ws_ctx.user.id,
            )
            .order_by(Classroom.name.asc())
        )
    rows = (await db.execute(stmt)).scalars().all()
    class_ids = [c.id for c in rows]
    stu_counts: dict[uuid.UUID, int] = {}
    if class_ids:
        count_rows = (
            await db.execute(
                select(Student.class_id, func.count(Student.id))
                .where(
                    Student.workspace_id == ws_ctx.workspace.id,
                    Student.class_id.in_(class_ids),
                    Student.deleted_at.is_(None),
                )
                .group_by(Student.class_id)
            )
        ).all()
        stu_counts = {cid: int(cnt or 0) for cid, cnt in count_rows}
    items = [
        ClassItem(
            id=c.id,
            workspace_id=c.workspace_id,
            name=c.name,
            grade_level=c.grade_level,
            enrollment_year=c.enrollment_year,
            seat_columns=c.seat_columns,
            status=c.status,
            version=c.version,
            student_count=stu_counts.get(c.id, 0),
            created_at=c.created_at,
        ).model_dump(mode="json")
        for c in rows
    ]
    return ok_response({"items": items}, "success", getattr(request.state, "request_id", ""))


@router.post("/classes")
async def create_class(
    req: CreateClassRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role == "viewer":
        raise AppError("PERMISSION_DENIED", "只读成员无权创建班级", status_code=403)
    cls = Classroom(
        workspace_id=ws_ctx.workspace.id,
        name=req.name.strip(),
        grade_level=req.grade_level,
        enrollment_year=req.enrollment_year,
        seat_columns=req.seat_columns,
    )
    db.add(cls)
    await db.flush()
    db.add(
        ClassMember(
            workspace_id=ws_ctx.workspace.id,
            class_id=cls.id,
            user_id=ws_ctx.user.id,
            role="homeroom_teacher",
            can_approve_leave=True,
        )
    )
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="class.create",
            entity_type="class",
            entity_id=str(cls.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    item = ClassItem(
        id=cls.id,
        workspace_id=cls.workspace_id,
        name=cls.name,
        grade_level=cls.grade_level,
        enrollment_year=cls.enrollment_year,
        seat_columns=cls.seat_columns,
        status=cls.status,
        version=cls.version,
        created_at=cls.created_at,
    )
    return ok_response(item.model_dump(mode="json"), "班级已创建", getattr(request.state, "request_id", ""))


@router.get("/classes/{class_id}")
async def get_class_detail(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    cls = await ensure_class_access(db, ws_ctx, class_id, require_write=False)
    item = ClassItem(
        id=cls.id,
        workspace_id=cls.workspace_id,
        name=cls.name,
        grade_level=cls.grade_level,
        enrollment_year=cls.enrollment_year,
        seat_columns=cls.seat_columns,
        status=cls.status,
        version=cls.version,
        created_at=cls.created_at,
    )
    return ok_response(item.model_dump(mode="json"), "success", getattr(request.state, "request_id", ""))


class UpdateClassRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    grade_level: str | None = Field(default=None, max_length=32)
    enrollment_year: int | None = Field(default=None, ge=1990, le=2100)
    status: str | None = Field(default=None, pattern=r"^(active|archived)$")


@router.patch("/classes/{class_id}")
async def update_class(
    class_id: uuid.UUID,
    req: UpdateClassRequest,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    # Lock Classroom row FOR UPDATE to prevent lost updates on concurrent edits (BE-P1-04)
    cls = await db_scalar_one_or_none(
        db,
        select(Classroom)
        .where(
            Classroom.id == class_id,
            Classroom.workspace_id == ws_ctx.workspace.id,
            Classroom.deleted_at.is_(None),
        )
        .with_for_update(),
    )
    if cls is None:
        raise AppError("RESOURCE_NOT_FOUND", "班级不存在", status_code=404)
    changes = req.model_dump(exclude_unset=True)
    for req_field in ("name", "status"):
        if req_field in changes and changes[req_field] is None:
            raise AppError("VALIDATION_ERROR", f"字段 {req_field} 不能为空 (null)", status_code=422)
    if changes.get("status") == "archived" and ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可归档班级", status_code=403)
    if "name" in changes:
        clean_name = (changes["name"] or "").strip()
        if not clean_name:
            raise AppError("VALIDATION_ERROR", "班级名称不能为空", status_code=422)
        changes["name"] = clean_name
    if "grade_level" in changes:
        changes["grade_level"] = changes["grade_level"].strip() if changes["grade_level"] else None
    for field, val in changes.items():
        setattr(cls, field, val)
    cls.version += 1
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="class.update",
            entity_type="class",
            entity_id=str(cls.id),
            details={"fields": sorted(changes.keys())},
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    item = ClassItem(
        id=cls.id,
        workspace_id=cls.workspace_id,
        name=cls.name,
        grade_level=cls.grade_level,
        enrollment_year=cls.enrollment_year,
        seat_columns=cls.seat_columns,
        status=cls.status,
        version=cls.version,
        created_at=cls.created_at,
    )
    return ok_response(item.model_dump(mode="json"), "班级信息已更新", getattr(request.state, "request_id", ""))


@router.delete("/classes/{class_id}")
async def archive_class(
    class_id: uuid.UUID,
    request: Request,
    ws_ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
):
    if ws_ctx.membership.role not in ("owner", "admin"):
        raise AppError("PERMISSION_DENIED", "仅工作空间管理员可归档班级", status_code=403)
    await ensure_class_access(db, ws_ctx, class_id, require_write=True)
    cls = await db_scalar_one_or_none(
        db,
        select(Classroom)
        .where(
            Classroom.id == class_id,
            Classroom.workspace_id == ws_ctx.workspace.id,
            Classroom.deleted_at.is_(None),
        )
        .with_for_update(),
    )
    if cls is None:
        raise AppError("RESOURCE_NOT_FOUND", "班级不存在", status_code=404)
    cls.status = "archived"
    cls.deleted_at = utcnow()
    cls.version += 1
    db.add(
        AuditLog(
            workspace_id=ws_ctx.workspace.id,
            actor_id=ws_ctx.user.id,
            device_id=ws_ctx.device.id,
            action="class.archive",
            entity_type="class",
            entity_id=str(cls.id),
            request_id=getattr(request.state, "request_id", ""),
        )
    )
    await db.commit()
    return ok_response({"archived": True, "id": str(cls.id)}, "班级已归档", getattr(request.state, "request_id", ""))
