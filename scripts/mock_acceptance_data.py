#!/usr/bin/env python3
"""
TeacherCopilot-AI 三端全业务验收 Mock 数据与一键还原工具

用法:
  python3 scripts/mock_acceptance_data.py apply    # 自动备份当前库快照，并注入全业务验收 Mock 数据
  python3 scripts/mock_acceptance_data.py status   # 查看当前快照状态与各业务表实时数据量
  python3 scripts/mock_acceptance_data.py restore  # 一键无损还原至 Mock 前的数据库快照
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_DIR = ROOT / ".mock_snapshots"
SNAPSHOT_SQL = SNAPSHOT_DIR / "pre_mock_snapshot.sql"
SNAPSHOT_META = SNAPSHOT_DIR / "snapshot_meta.json"

PG_CONTAINER = os.environ.get("TC_PG_CONTAINER", "deploy-postgres-1")
API_CONTAINER = os.environ.get("TC_API_CONTAINER", "deploy-api-1")


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def pg_creds() -> tuple[str, str]:
    env = load_env()
    user = os.environ.get("POSTGRES_USER") or env.get("POSTGRES_USER", "teacher")
    db = os.environ.get("POSTGRES_DB") or env.get("POSTGRES_DB", "teacher_copilot")
    return user, db


def run_cmd(cmd: list[str], *, input_bytes: bytes | None = None, capture: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        cmd,
        input=input_bytes,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"命令执行失败 ({' '.join(cmd)}): {err}")
    return proc


def take_snapshot(force: bool = False) -> bool:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    if SNAPSHOT_SQL.exists() and not force:
        print(f"[Mock] 已存在原始快照：{SNAPSHOT_SQL}（保留原基线，不覆盖；如需重拍请加 --force-snapshot）")
        return False
    user, db = pg_creds()
    print(f"[Mock] 正在从 {PG_CONTAINER} 备份当前数据库快照...")
    res = run_cmd(["docker", "exec", PG_CONTAINER, "pg_dump", "-U", user, "-d", db, "--no-owner", "--no-acl"])
    SNAPSHOT_SQL.write_bytes(res.stdout)
    meta = {
        "created_at": datetime.now(UTC).isoformat(),
        "pg_container": PG_CONTAINER,
        "postgres_user": user,
        "postgres_db": db,
        "size_bytes": len(res.stdout),
    }
    SNAPSHOT_META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Mock] 快照已保存：{SNAPSHOT_SQL} ({len(res.stdout) / 1024:.1f} KB)")
    return True


def restore_snapshot() -> None:
    if not SNAPSHOT_SQL.exists():
        print("[Mock] 未找到可还原的快照文件（.mock_snapshots/pre_mock_snapshot.sql）。")
        sys.exit(1)
    user, db = pg_creds()
    print(f"[Mock] 正在一键还原数据库至 Mock 前快照（{SNAPSHOT_SQL}）...")
    reset_sql = b"DROP SCHEMA public CASCADE; CREATE SCHEMA public;\n"
    run_cmd(["docker", "exec", "-i", PG_CONTAINER, "psql", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", db], input_bytes=reset_sql)
    run_cmd(["docker", "exec", "-i", PG_CONTAINER, "psql", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", db], input_bytes=SNAPSHOT_SQL.read_bytes())
    SNAPSHOT_SQL.unlink(missing_ok=True)
    SNAPSHOT_META.unlink(missing_ok=True)
    print("[Mock] 数据库已完整还原至 Mock 前状态，快照已清理。")
    print_status()


IN_CONTAINER_SEED_SCRIPT = r'''
import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, func, select

from app.core.database import get_session_factory
from app.models.ai import AIConversation, AIMessage, AITask, AITaskLog, AITaskResult
from app.models.auth import User
from app.models.core_business import (
    AttendanceRecord,
    AttendanceSession,
    ClassSchedule,
    Exam,
    ExamScore,
    LeaveRequest,
    PointRecord,
    Student,
    StudentGuardian,
)
from app.models.extended_business import (
    CommunicationRecord,
    EvaluationDimension,
    EvaluationRecord,
    Homework,
    TeachingResource,
)
from app.models.files_notifications import Notification
from app.models.sync import SyncConflict
from app.models.workspace import Classroom, Workspace, WorkspaceMember


async def seed() -> None:
    sf = get_session_factory()
    async with sf() as db:
        user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one_or_none()
        if user is None:
            user = (await db.execute(select(User).limit(1))).scalar_one()
        ws_member = (await db.execute(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id).limit(1))).scalar_one()
        ws = (await db.execute(select(Workspace).where(Workspace.id == ws_member.workspace_id))).scalar_one()
        ws_id = ws.id
        uid = user.id
        now = datetime.now(timezone.utc)
        today = date.today()

        # 1. Classes (3 realistic K-12 classes, all populated — zero empty classes)
        existing_classes = {
            c.name: c
            for c in (
                await db.execute(select(Classroom).where(Classroom.workspace_id == ws_id, Classroom.deleted_at.is_(None)))
            ).scalars().all()
        }
        class_defs = [
            ("三年级1班", "三年级", "2026-2027 第一学期"),
            ("三年级2班", "三年级", "2026-2027 第一学期"),
            ("四年级1班", "四年级", "2026-2027 第一学期"),
        ]
        classes: dict[str, Classroom] = {}
        for cname, grade, term in class_defs:
            if cname in existing_classes:
                classes[cname] = existing_classes[cname]
            else:
                c = Classroom(workspace_id=ws_id, name=cname, grade_level=grade, academic_year=term, created_by=uid)
                db.add(c)
                await db.flush()
                classes[cname] = c

        c1, c2, c3 = classes["三年级1班"], classes["三年级2班"], classes["四年级1班"]

        # 2. Students + Primary Guardians (16 + 8 + 6 = 30 students)
        rosters = {
            c1.id: [
                ("30101", "林小明", "male", "数学课代表，思维活跃", "林建国", "父亲", "13800138101"),
                ("30102", "周小红", "female", "班长，组织能力强", "周敏", "母亲", "13800138102"),
                ("30103", "张小刚", "male", "体育委员，需加强计算细心度", "张伟", "父亲", "13800138103"),
                ("30104", "陈思雨", "female", "语文朗读优秀", "陈芳", "母亲", "13800138104"),
                ("30105", "王浩然", "male", "英语口语突出", "王强", "父亲", "13800138105"),
                ("30106", "李欣怡", "female", "学习委员，笔记工整", "李静", "母亲", "13800138106"),
                ("30107", "赵子轩", "male", "科学实验积极分子", "赵磊", "父亲", "13800138107"),
                ("30108", "孙梦琪", "female", "美术特长，板报负责人", "孙丽", "母亲", "13800138108"),
                ("30109", "刘宇航", "male", "课堂回答积极", "刘洋", "父亲", "13800138109"),
                ("30110", "吴若曦", "female", "阅读量丰富，作文优秀", "吴梅", "母亲", "13800138110"),
                ("30111", "郑嘉豪", "male", "近两周进步明显", "郑涛", "父亲", "13800138111"),
                ("30112", "黄梓涵", "female", "音乐课代表", "黄燕", "母亲", "13800138112"),
                ("30113", "徐铭泽", "male", "作业书写需提醒", "徐明", "父亲", "13800138113"),
                ("30114", "朱婉清", "female", "乐于助人，小组长", "朱霞", "母亲", "13800138114"),
                ("30115", "胡俊杰", "male", "逻辑推理能力强", "胡军", "父亲", "13800138115"),
                ("30116", "郭语桐", "female", "值日认真负责", "郭琳", "母亲", "13800138116"),
            ],
            c2.id: [
                ("30201", "沈泽宇", "male", "班长", "沈波", "父亲", "13900139201"),
                ("30202", "韩可馨", "female", "语文课代表", "韩雪", "母亲", "13900139202"),
                ("30203", "杨明轩", "male", "数学成绩稳定", "杨帆", "父亲", "13900139203"),
                ("30204", "何诗涵", "female", "英语朗读流畅", "何娟", "母亲", "13900139204"),
                ("30205", "罗天佑", "male", "热爱足球", "罗勇", "父亲", "13900139205"),
                ("30206", "高静怡", "female", "纪律委员", "高萍", "母亲", "13900139206"),
                ("30207", "马子墨", "male", "书法特长", "马超", "父亲", "13900139207"),
                ("30208", "梁佳宁", "female", "热心班级事务", "梁红", "母亲", "13900139208"),
            ],
            c3.id: [
                ("40101", "许晨阳", "male", "奥数社团成员", "许峰", "父亲", "13700137301"),
                ("40102", "邓雨萱", "female", "广播站播音员", "邓敏", "母亲", "13700137302"),
                ("40103", "冯浩宇", "male", "编程兴趣小组", "冯刚", "父亲", "13700137303"),
                ("40104", "曹思语", "female", "学习委员", "曹琳", "母亲", "13700137304"),
                ("40105", "彭俊熙", "male", "篮球队主力", "彭伟", "父亲", "13700137305"),
                ("40106", "曾心怡", "female", "合唱团成员", "曾芳", "母亲", "13700137306"),
            ],
        }

        stu_map_c1: dict[str, Student] = {}
        for cid, rows in rosters.items():
            existing_s = {
                s.name: s
                for s in (
                    await db.execute(select(Student).where(Student.class_id == cid, Student.deleted_at.is_(None)))
                ).scalars().all()
            }
            for no, name, gender, note, gname, grel, gphone in rows:
                stu = existing_s.get(name)
                if stu is None:
                    stu = Student(
                        workspace_id=ws_id,
                        class_id=cid,
                        student_no=no,
                        name=name,
                        gender=gender,
                        teacher_note=note,
                        status="active",
                    )
                    db.add(stu)
                    await db.flush()
                if cid == c1.id:
                    stu_map_c1[name] = stu
                # Ensure primary guardian
                g_cnt = (
                    await db.execute(
                        select(func.count(StudentGuardian.id)).where(
                            StudentGuardian.student_id == stu.id, StudentGuardian.deleted_at.is_(None)
                        )
                    )
                ).scalar_one()
                if g_cnt == 0:
                    db.add(
                        StudentGuardian(
                            workspace_id=ws_id,
                            student_id=stu.id,
                            name=gname,
                            relation=grel,
                            phone=gphone,
                            is_primary=True,
                        )
                    )

        # 3. Weekly Schedule (Mon-Fri, 6 periods/day) for c1 & c2
        for cid in (c1.id, c2.id):
            s_cnt = (
                await db.execute(
                    select(func.count(ClassSchedule.id)).where(ClassSchedule.class_id == cid, ClassSchedule.deleted_at.is_(None))
                )
            ).scalar_one()
            if s_cnt == 0:
                slots = [
                    (1, 1, "语文"), (1, 2, "数学"), (1, 3, "英语"), (1, 4, "科学"), (1, 5, "体育"), (1, 6, "班会"),
                    (2, 1, "数学"), (2, 2, "语文"), (2, 3, "道德与法治"), (2, 4, "音乐"), (2, 5, "英语"), (2, 6, "美术"),
                    (3, 1, "语文"), (3, 2, "数学"), (3, 3, "体育"), (3, 4, "英语"), (3, 5, "信息科技"), (3, 6, "科学"),
                    (4, 1, "数学"), (4, 2, "语文"), (4, 3, "美术"), (4, 4, "体育"), (4, 5, "语文"), (4, 6, "音乐"),
                    (5, 1, "英语"), (5, 2, "数学"), (5, 3, "语文"), (5, 4, "科学"), (5, 5, "道德与法治"), (5, 6, "体育"),
                ]
                for wd, pr, sub in slots:
                    db.add(
                        ClassSchedule(
                            workspace_id=ws_id,
                            class_id=cid,
                            week_day=wd,
                            period=pr,
                            subject=sub,
                            teacher_name=user.display_name,
                            room="301 教室" if cid == c1.id else "302 教室",
                        )
                    )

        # 4. Attendance Sessions & Records (Yesterday locked + Today submitted)
        att_cnt = (
            await db.execute(
                select(func.count(AttendanceSession.id)).where(AttendanceSession.class_id == c1.id, AttendanceSession.deleted_at.is_(None))
            )
        ).scalar_one()
        sample_att_record_id = None
        if att_cnt == 0:
            for offset_days, label, st_status in [(1, "第2节·数学", "locked"), (0, "第1节·晨检点名", "submitted")]:
                sess = AttendanceSession(
                    workspace_id=ws_id,
                    class_id=c1.id,
                    session_date=today - timedelta(days=offset_days),
                    period_label=label,
                    status=st_status,
                    created_by=uid,
                    submitted_at=now - timedelta(days=offset_days, hours=1),
                )
                db.add(sess)
                await db.flush()
                for idx, (sname, stu) in enumerate(stu_map_c1.items()):
                    rec_status = "present"
                    if offset_days == 0 and sname == "张小刚":
                        rec_status = "leave"
                    elif offset_days == 0 and sname == "徐铭泽":
                        rec_status = "late"
                    rec = AttendanceRecord(
                        workspace_id=ws_id,
                        session_id=sess.id,
                        class_id=c1.id,
                        student_id=stu.id,
                        status=rec_status,
                        updated_by=uid,
                    )
                    db.add(rec)
                    await db.flush()
                    if offset_days == 0 and sname == "徐铭泽":
                        sample_att_record_id = rec.id

        # 5. Leave Requests (All 4 statuses: 2 pending, 1 approved, 1 returned, 1 rejected)
        lv_cnt = (
            await db.execute(
                select(func.count(LeaveRequest.id)).where(LeaveRequest.class_id == c1.id, LeaveRequest.deleted_at.is_(None))
            )
        ).scalar_one()
        if lv_cnt < 5:
            await db.execute(delete(LeaveRequest).where(LeaveRequest.class_id == c1.id))
            leave_defs = [
                ("张小刚", "sick", "pending", "上午发烧 38.1℃，家长陪同前往儿童医院复诊", None, None),
                ("孙梦琪", "personal", "pending", "代表学校参加市级少儿绘画现场赛", None, None),
                ("林小明", "sick", "approved", "上午牙科复查（已附医院预约单，中午返校）", now - timedelta(hours=2), None),
                ("王浩然", "personal", "returned", "家中事务请假半天，已按时返校", now - timedelta(days=1), now - timedelta(hours=18)),
                ("徐铭泽", "personal", "rejected", "家庭出游（期中复习周建议正常到校）", now - timedelta(days=2), None),
            ]
            for sname, ltype, lstatus, reason, app_at, ret_at in leave_defs:
                stu = stu_map_c1[sname]
                db.add(
                    LeaveRequest(
                        workspace_id=ws_id,
                        class_id=c1.id,
                        student_id=stu.id,
                        leave_type=ltype,
                        start_at=now.replace(hour=8, minute=0, second=0, microsecond=0),
                        end_at=now.replace(hour=17, minute=0, second=0, microsecond=0),
                        reason=reason,
                        status=lstatus,
                        created_by=uid,
                        approved_by=uid if app_at else None,
                        approved_at=app_at,
                        returned_by=uid if ret_at else None,
                        returned_at=ret_at,
                    )
                )

        # 6. Points Ledger
        pts_cnt = (await db.execute(select(func.count(PointRecord.id)).where(PointRecord.class_id == c1.id))).scalar_one()
        if pts_cnt < 10:
            sample_pts = [
                ("周小红", 5, "主动协助整理班级图书角"),
                ("林小明", 4, "数学压轴题分享清晰解法"),
                ("李欣怡", 5, "连续一周作业全优"),
                ("郑嘉豪", 3, "期中测试进步超过 8 分"),
                ("陈思雨", 4, "早读领读声音洪亮"),
                ("张小刚", 3, "运动会接力赛奋勇拼搏"),
                ("徐铭泽", -1, "课间走廊追逐提醒"),
                ("朱婉清", 4, "帮助同学辅导生字词"),
                ("胡俊杰", 5, "科学小制作获年级一等奖"),
                ("吴若曦", 4, "优秀作文入选班级板报"),
            ]
            for sname, delta, reason in sample_pts:
                db.add(
                    PointRecord(
                        workspace_id=ws_id,
                        class_id=c1.id,
                        student_id=stu_map_c1[sname].id,
                        delta=delta,
                        reason=reason,
                        created_by=uid,
                    )
                )

        # 7. Exams + Full Scores (3 exams × 16 students)
        existing_exams = {
            e.title: e
            for e in (await db.execute(select(Exam).where(Exam.class_id == c1.id, Exam.deleted_at.is_(None)))).scalars().all()
        }
        exam_defs = [
            ("第一单元数学测验", "数学", date(2026, 10, 12), [92, 96, 74, 88, 85, 95, 79, 83, 68, 91, 62, 87, 56, 90, 94, 82]),
            ("期中数学综合测试", "数学", date(2026, 11, 11), [95, 98, 78, 90, 89, 97, 84, 86, 73, 93, 71, 89, 64, 92, 96, 85]),
            ("期末模拟数学测评", "数学", date(2026, 12, 10), [97, 99, 82, 93, 91, 98, 86, 88, 77, 95, 76, 91, 69, 94, 98, 88]),
        ]
        midterm_exam = None
        roster_names = [r[1] for r in rosters[c1.id]]
        for title, sub, edate, scores in exam_defs:
            ex = existing_exams.get(title)
            if ex is None:
                ex = Exam(
                    workspace_id=ws_id,
                    class_id=c1.id,
                    title=title,
                    subject=sub,
                    exam_date=edate,
                    full_score=Decimal("100.00"),
                    pass_score=Decimal("60.00"),
                    excellent_score=Decimal("85.00"),
                    created_by=uid,
                )
                db.add(ex)
                await db.flush()
            if title == "期中数学综合测试":
                midterm_exam = ex
            existing_sc = {
                sc.student_id: sc
                for sc in (await db.execute(select(ExamScore).where(ExamScore.exam_id == ex.id))).scalars().all()
            }
            for idx, sname in enumerate(roster_names):
                stu = stu_map_c1[sname]
                if stu.id not in existing_sc:
                    sc_val = scores[idx]
                    db.add(
                        ExamScore(
                            workspace_id=ws_id,
                            exam_id=ex.id,
                            student_id=stu.id,
                            score=Decimal(str(sc_val)),
                            comment="表现优异，继续保持" if sc_val >= 90 else ("稳步提升" if sc_val >= 75 else "建议加强基础计算练习"),
                            updated_by=uid,
                        )
                    )

        # 8. Evaluation Dimensions + Records
        dim_cnt = (await db.execute(select(func.count(EvaluationDimension.id)).where(EvaluationDimension.workspace_id == ws_id))).scalar_one()
        if dim_cnt == 0:
            for idx, (dname, weight) in enumerate([("学业表现", "0.40"), ("品德行为", "0.30"), ("实践创新", "0.30")]):
                db.add(EvaluationDimension(workspace_id=ws_id, name=dname, weight=Decimal(weight), sort_order=idx, is_active=True))
            await db.flush()

        eval_cnt = (await db.execute(select(func.count(EvaluationRecord.id)).where(EvaluationRecord.class_id == c1.id))).scalar_one()
        if eval_cnt == 0:
            for sname, s1, s2, s3, grade, cmt in [
                ("林小明", 95, 92, 94, "A", "数学思维敏捷，乐于帮助同学解答难题。"),
                ("周小红", 98, 96, 95, "A", "品学兼优，班干部工作认真负责。"),
                ("张小刚", 78, 86, 90, "B", "体育特长突出，计算细心度正在稳步提升。"),
                ("陈思雨", 91, 94, 88, "A", "朗读与表达能力强，课堂专注度高。"),
                ("李欣怡", 96, 95, 92, "A", "学习习惯极佳，笔记清晰工整。"),
                ("郑嘉豪", 76, 85, 84, "B", "近期进步显著，课堂参与度明显提高。"),
            ]:
                tot = round(s1 * 0.4 + s2 * 0.3 + s3 * 0.3, 1)
                db.add(
                    EvaluationRecord(
                        workspace_id=ws_id,
                        class_id=c1.id,
                        student_id=stu_map_c1[sname].id,
                        term_label="2026-2027 第一学期",
                        dimension_scores={"学业表现": s1, "品德行为": s2, "实践创新": s3},
                        total_score=Decimal(str(tot)),
                        final_grade=grade,
                        teacher_comment=cmt,
                        status="published",
                        evaluated_by=uid,
                    )
                )

        # 9. Homeworks, Teaching Resources & Parent Communications
        if (await db.execute(select(func.count(Homework.id)).where(Homework.class_id == c1.id, Homework.deleted_at.is_(None)))).scalar_one() == 0:
            for title, sub, content in [
                ("分数加减法计算练习（第 42 页 1-8 题）", "数学", "请用竖式与通分步骤工整书写，家长签字确认。"),
                ("背诵古诗《望天门山》并完成生字抄写", "语文", "熟练背诵并默写重点诗句，生字每字三遍。"),
                ("Unit 5 重点句型朗读打卡 5 分钟", "英语", "跟读录音并练习日常对话 3 组。"),
                ("乘法口诀速算打卡（20 题）", "数学", "限时 3 分钟完成，错题当场订正。"),
            ]:
                db.add(Homework(workspace_id=ws_id, class_id=c1.id, title=title, subject=sub, content=content, due_at=now + timedelta(days=1), created_by=uid))

        if (await db.execute(select(func.count(TeachingResource.id)).where(TeachingResource.workspace_id == ws_id, TeachingResource.deleted_at.is_(None)))).scalar_one() == 0:
            for cat, title, tags in [
                ("教案", "三年级数学《两位数乘两位数》互动教案", ["数学", "三年级", "公开课"]),
                ("课件", "期中复习错题精讲 PPT 提纲", ["期中", "错题讲评"]),
                ("模板", "期末鼓励型家长沟通评语范例库", ["家校沟通", "评语"]),
                ("习题", "应用题审题与单位规范专项训练", ["应用题", "专项"]),
            ]:
                db.add(TeachingResource(workspace_id=ws_id, class_id=c1.id, category=cat, title=title, tags=tags, uploaded_by=uid))

        if (await db.execute(select(func.count(CommunicationRecord.id)).where(CommunicationRecord.class_id == c1.id))).scalar_one() == 0:
            for sname, channel, summary, result in [
                ("林小明", "phone", "确认上午牙科复查时间及午间返校安排", "家长已确认 12:30 前送回教室"),
                ("张小刚", "wechat", "同步期中数学计算粗心丢分情况与家庭练习建议", "家长反馈每晚监督 10 分钟口算"),
                ("郑嘉豪", "wechat", "表扬近两周期中数学提升 9 分，鼓励继续保持", "家长非常开心并感谢老师关注"),
                ("徐铭泽", "in_person", "放学面谈作业书写规范与课间安全提醒", "学生承诺按时工整完成作业"),
            ]:
                db.add(
                    CommunicationRecord(
                        workspace_id=ws_id,
                        class_id=c1.id,
                        student_id=stu_map_c1[sname].id,
                        channel=channel,
                        summary=summary,
                        result=result,
                        communicated_at=now - timedelta(hours=6),
                        created_by=uid,
                    )
                )

        # 10. Multi-Tier AI Grading Tasks + Per-Question Results (2 Green + 2 Yellow Flagged + 1 Completed)
        task_cnt = (await db.execute(select(func.count(AITask.id)).where(AITask.class_id == c1.id))).scalar_one()
        if task_cnt < 5 and midterm_exam is not None:
            task_specs = [
                ("林小明", "review_required", 0, Decimal("96.00"), "计算准确，解题步骤清晰规范，无存疑题可直接采纳。", [
                    {"no": "1", "score": 30, "max_score": 30, "confidence": 0.98, "result": "correct", "student_answer": "120, 40, 200", "reference_answer": "120, 40, 200", "comment": "口算全对"},
                    {"no": "2", "score": 36, "max_score": 40, "confidence": 0.94, "result": "partial", "student_answer": "竖式第3小题进位漏标", "reference_answer": "40分", "comment": "过程清晰"},
                    {"no": "3", "score": 30, "max_score": 30, "confidence": 0.96, "result": "correct", "student_answer": "24×3=72（人）答：共72人。", "reference_answer": "72人", "comment": "算式与单位完整"},
                ], None),
                ("周小红", "review_required", 0, Decimal("98.00"), "卷面整洁，全部题目高置信度判定正确。", [
                    {"no": "1", "score": 30, "max_score": 30, "confidence": 0.99, "result": "correct", "student_answer": "全对", "reference_answer": "30分", "comment": "准确"},
                    {"no": "2", "score": 38, "max_score": 40, "confidence": 0.95, "result": "correct", "student_answer": "步骤完整", "reference_answer": "40分", "comment": "优秀"},
                    {"no": "3", "score": 30, "max_score": 30, "confidence": 0.97, "result": "correct", "student_answer": "答语规范", "reference_answer": "30分", "comment": "满分"},
                ], None),
                ("张小刚", "review_required", 1, Decimal("82.00"), "前4题高置信度，第5题应用题手写单位模糊，建议教师快速复核。", [
                    {"no": "1", "score": 28, "max_score": 30, "confidence": 0.95, "result": "correct", "student_answer": "口算错1题", "reference_answer": "30分", "comment": "细心度待提高"},
                    {"no": "2", "score": 34, "max_score": 40, "confidence": 0.92, "result": "partial", "student_answer": "竖式正确，验算略简", "reference_answer": "40分", "comment": "良好"},
                    {"no": "5", "score": 6, "max_score": 10, "confidence": 0.48, "result": "partial", "student_answer": "24 × 3 = 72", "reference_answer": "24 × 3 = 72（人），答：3个班共72人。", "comment": "手写单位字迹偏淡，请人工复核是否补分"},
                ], None),
                ("赵子轩", "review_required", 2, Decimal("76.00"), "第4题与第5题存在涂改痕迹，请人工确认得分。", [
                    {"no": "1", "score": 26, "max_score": 30, "confidence": 0.93, "result": "partial", "student_answer": "口算对13/15", "reference_answer": "30分", "comment": "基础尚可"},
                    {"no": "4", "score": 12, "max_score": 20, "confidence": 0.51, "result": "partial", "student_answer": "360÷9=40（有涂改）", "reference_answer": "40", "comment": "涂改处需人工核对"},
                    {"no": "5", "score": 5, "max_score": 10, "confidence": 0.42, "result": "wrong", "student_answer": "24+3=27", "reference_answer": "24×3=72（人）", "comment": "列式混淆加乘，需复核步骤分"},
                ], None),
                ("李欣怡", "completed", 0, Decimal("97.00"), "教师已复核并采纳写入正式成绩。", [
                    {"no": "1", "score": 30, "max_score": 30, "confidence": 0.99, "result": "correct", "student_answer": "全对", "reference_answer": "30分", "comment": "满分"},
                    {"no": "2", "score": 37, "max_score": 40, "confidence": 0.96, "result": "correct", "student_answer": "步骤完整", "reference_answer": "40分", "comment": "工整"},
                    {"no": "3", "score": 30, "max_score": 30, "confidence": 0.98, "result": "correct", "student_answer": "24×3=72（人）", "reference_answer": "72人", "comment": "满分"},
                ], now - timedelta(hours=3)),
            ]
            for sname, tstatus, low_cnt, tot, cmt, qlist, adopted_at in task_specs:
                stu = stu_map_c1[sname]
                task = AITask(
                    workspace_id=ws_id,
                    class_id=c1.id,
                    created_by=uid,
                    task_type="exam_grading",
                    source_type="exam",
                    source_id=midterm_exam.id,
                    student_id=stu.id,
                    status=tstatus,
                    model_name="mock-vlm-grading",
                    input_payload={"exam_title": midterm_exam.title, "student_name": sname},
                    adopted_at=adopted_at,
                    adopted_by=uid if adopted_at else None,
                )
                db.add(task)
                await db.flush()
                db.add(
                    AITaskResult(
                        workspace_id=ws_id,
                        task_id=task.id,
                        raw_ai_output={"questions": qlist, "overall_comment": cmt},
                        total_score=tot,
                        full_score=Decimal("100.00"),
                        overall_comment=cmt,
                        low_confidence_count=low_cnt,
                    )
                )
                db.add(AITaskLog(workspace_id=ws_id, task_id=task.id, level="info", stage="ocr", message="PP-OCRv5 识别完成，平均置信度 93%"))
                db.add(AITaskLog(workspace_id=ws_id, task_id=task.id, level="warning" if low_cnt > 0 else "info", stage="grading", message=f"逐题判分完成，低置信度题 {low_cnt} 道"))

        # 11. AI Conversations
        if (await db.execute(select(func.count(AIConversation.id)).where(AIConversation.workspace_id == ws_id))).scalar_one() == 0:
            conv = AIConversation(workspace_id=ws_id, class_id=c1.id, created_by=uid, skill_name="lesson-planning", title="三年级数学《两位数乘两位数》教案起草")
            db.add(conv)
            await db.flush()
            db.add(AIMessage(workspace_id=ws_id, conversation_id=conv.id, role="user", content="请为三年级1班设计一节40分钟《两位数乘两位数》互动教案"))
            db.add(AIMessage(workspace_id=ws_id, conversation_id=conv.id, role="assistant", content="### 教学目标\n1. 理解两位数乘两位数的算理与竖式对位规则。\n2. 通过班级购书情境完成 3 组分层课堂练习。", provider_type="openai_compatible", model_name="demo-copilot"))

        # 12. Sync Conflicts (1 open + 1 resolved)
        if (await db.execute(select(func.count(SyncConflict.id)).where(SyncConflict.workspace_id == ws_id))).scalar_one() == 0:
            ent_id = sample_att_record_id or uuid.uuid4()
            db.add(
                SyncConflict(
                    workspace_id=ws_id,
                    class_id=c1.id,
                    operation_id=uuid.uuid4(),
                    entity_type="attendance_record",
                    entity_id=ent_id,
                    conflict_type="VERSION_CONFLICT",
                    local_payload={"student": "徐铭泽", "status": "late", "note": "手机离线点名记录迟到 5 分钟"},
                    server_payload={"student": "徐铭泽", "status": "present", "note": "Web 端已登记出勤"},
                    server_version=2,
                    status="open",
                )
            )
            db.add(
                SyncConflict(
                    workspace_id=ws_id,
                    class_id=c1.id,
                    operation_id=uuid.uuid4(),
                    entity_type="attendance_session",
                    entity_id=uuid.uuid4(),
                    conflict_type="SESSION_LOCKED",
                    local_payload={"period_label": "第2节·数学", "action": "补录考勤"},
                    server_payload={"period_label": "第2节·数学", "status": "locked"},
                    server_version=3,
                    status="resolved",
                    resolution_strategy="keep_server",
                    resolution_note="已核对并采用服务端锁定快照",
                    resolved_by=uid,
                    resolved_at=now - timedelta(hours=5),
                )
            )

        # 13. Categorized Notifications (AI Grading, Leave, Sync, Homework)
        if (await db.execute(select(func.count(Notification.id)).where(Notification.workspace_id == ws_id))).scalar_one() == 0:
            notifs = [
                ("ai_grading", "AI 批改已完成 4 份待复核试卷", "三年级1班 · 期中数学综合测试（含 2 份绿卷可直采、2 份存疑题待复核）", False),
                ("leave_request", "新增 2 条家长请假申请待审批", "张小刚（病假）、孙梦琪（事假）提交请假申请", False),
                ("sync_conflict", "离线考勤记录存在 1 项版本冲突", "三年级1班 · 徐铭泽今日晨检状态存在移动端与云端版本差异", False),
                ("homework", "数学口算打卡提醒已发送", "已向三年级1班未提交学生推送作业提醒", True),
            ]
            for cat, title, body, is_read in notifs:
                db.add(
                    Notification(
                        workspace_id=ws_id,
                        user_id=uid,
                        category=cat,
                        title=title,
                        body=body,
                        is_read=is_read,
                        read_at=now - timedelta(hours=2) if is_read else None,
                    )
                )

        await db.commit()
        print("SEED_OK")


asyncio.run(seed())
'''


IN_CONTAINER_STATUS_SCRIPT = r'''
import asyncio
from sqlalchemy import text
from app.core.database import get_session_factory

TABLES = [
    ("classes", "班级"),
    ("students", "学生"),
    ("student_guardians", "监护人"),
    ("class_schedules", "课表节次"),
    ("attendance_sessions", "考勤会话"),
    ("attendance_records", "考勤记录"),
    ("leave_requests", "请假申请"),
    ("point_records", "积分流水"),
    ("exams", "考试"),
    ("exam_scores", "成绩记录"),
    ("evaluation_dimensions", "评价维度"),
    ("evaluation_records", "综合评价"),
    ("homeworks", "作业"),
    ("teaching_resources", "教学资源"),
    ("communication_records", "家校沟通"),
    ("ai_tasks", "AI 批改任务"),
    ("ai_conversations", "AI 对话"),
    ("sync_conflicts", "同步冲突"),
    ("notifications", "通知中心"),
]

async def main():
    sf = get_session_factory()
    async with sf() as db:
        for tbl, label in TABLES:
            cnt = (await db.execute(text(f"SELECT COUNT(*) FROM {tbl}"))).scalar_one()
            print(f"  {label:<10} ({tbl:<22}): {cnt}")

asyncio.run(main())
'''


def print_status() -> None:
    print("\n=== TeacherCopilot-AI 数据库状态 ===")
    if SNAPSHOT_SQL.exists() and SNAPSHOT_META.exists():
        meta = json.loads(SNAPSHOT_META.read_text(encoding="utf-8"))
        print(f"  快照状态 : 已备份（可一键还原） · 时间 {meta.get('created_at', '')} · {meta.get('size_bytes', 0) / 1024:.1f} KB")
    else:
        print("  快照状态 : 无活跃 Mock 快照（当前为原始基线状态）")
    res = run_cmd(["docker", "exec", "-i", API_CONTAINER, "python", "-"], input_bytes=IN_CONTAINER_STATUS_SCRIPT.encode("utf-8"))
    print(res.stdout.decode("utf-8", errors="replace").rstrip())


def apply_mock(force_snapshot: bool = False) -> None:
    take_snapshot(force=force_snapshot)
    print(f"[Mock] 正在向 {API_CONTAINER} 注入三端全业务验收 Mock 数据...")
    res = run_cmd(["docker", "exec", "-i", API_CONTAINER, "python", "-"], input_bytes=IN_CONTAINER_SEED_SCRIPT.encode("utf-8"))
    out = res.stdout.decode("utf-8", errors="replace").strip()
    if "SEED_OK" not in out:
        raise RuntimeError(f"Mock 注入异常输出: {out}")
    print("[Mock] 三端全业务验收 Mock 数据注入完成！")
    print_status()
    print("\n验收完成后一键还原命令：")
    print("  python3 scripts/mock_acceptance_data.py restore\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="TeacherCopilot-AI 三端全业务验收 Mock 数据与一键还原工具")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_apply = sub.add_parser("apply", help="自动备份快照并注入全业务 Mock 数据")
    p_apply.add_argument("--force-snapshot", action="store_true", help="强制覆盖已有原始快照")
    sub.add_parser("restore", help="一键无损还原至 Mock 前快照")
    sub.add_parser("status", help="查看快照状态与各业务表数据量")

    args = parser.parse_args()
    if args.cmd == "apply":
        apply_mock(force_snapshot=args.force_snapshot)
    elif args.cmd == "restore":
        restore_snapshot()
    elif args.cmd == "status":
        print_status()


if __name__ == "__main__":
    main()
