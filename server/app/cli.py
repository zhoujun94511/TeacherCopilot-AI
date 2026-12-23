import argparse
import asyncio
import getpass
import uuid
from typing import cast

from sqlalchemy import func, or_, select

from app.core.database import db_scalar_one_or_none, get_session_factory
from app.core.security import hash_password
from app.models.auth import User
from app.models.workspace import Workspace, WorkspaceMember


async def create_admin(username: str, email: str, display_name: str, password: str) -> None:
    session_factory = get_session_factory()
    async with session_factory() as db:
        existing = cast(
            User | None,
            await db_scalar_one_or_none(
                db,
                select(User)
                .where(
                    or_(
                        func.lower(User.username) == username.strip().lower(),
                        User.email == email.strip().lower(),
                    )
                )
                .limit(1),
            ),
        )
        if existing is not None:
            print(f"Admin user '{username}' already exists (id={existing.id}).")
            return
        user = User(
            username=username,
            email=email.lower(),
            display_name=display_name,
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(user)
        await db.flush()
        ws = Workspace(
            name=f"{display_name}的工作空间",
            slug=f"ws-admin-{uuid.uuid4().hex[:6]}",
            owner_id=user.id,
            plan_type="personal",
        )
        db.add(ws)
        await db.flush()
        db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner", status="active"))
        await db.commit()
        print(f"Created admin user '{username}' (id={user.id}) and workspace '{ws.name}' (id={ws.id}).")


_create_admin = create_admin


def main() -> None:
    parser = argparse.ArgumentParser(description="TeacherCopilot-AI Admin CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_admin = sub.add_parser("create-admin", help="Initialize the first administrator account")
    p_admin.add_argument("--username", required=True)
    p_admin.add_argument("--email", required=True)
    p_admin.add_argument("--display-name", default="系统管理员")
    p_admin.add_argument("--password", default=None)
    args = parser.parse_args()

    if args.cmd == "create-admin":
        password = args.password or getpass.getpass("Enter strong password (>=8 chars, letters+digits): ")
        asyncio.run(create_admin(args.username, args.email, args.display_name, password))


if __name__ == "__main__":
    main()
