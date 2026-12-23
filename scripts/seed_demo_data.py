#!/usr/bin/env python3
"""Seed realistic K-12 teacher demo data into the live TeacherCopilot API for UI acceptance."""

import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("TC_API_BASE", "http://localhost:8080/api/v1").rstrip("/")
USERNAME = os.environ.get("TC_ADMIN_USER", "admin")
PASSWORD = os.environ.get("TC_ADMIN_PASS", "AdminPass2026")


def api(method: str, path: str, headers: dict, payload: dict | None = None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    h = {**headers, "Content-Type": "application/json"}
    req = urllib.request.Request(f"{BASE}{path}", data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {body}") from e


def main() -> None:
    login = api("POST", "/auth/login", {}, {"username_or_email": USERNAME, "password": PASSWORD})["data"]
    h = {"Authorization": f"Bearer {login['access_token']}", "X-Workspace-Id": login["workspaces"][0]["id"]}

    # 1. Classes (3 realistic K-12 classes)
    existing_classes = {c["name"]: c for c in api("GET", "/classes", h)["data"]["items"]}
    desired_classes = [
        ("三年级1班", "三年级"),
        ("三年级2班", "三年级"),
        ("四年级1班", "四年级"),
    ]
    class_map: dict[str, str] = {}
    for cname, grade in desired_classes:
        if cname in existing_classes:
            class_map[cname] = existing_classes[cname]["id"]
        else:
            created = api("POST", "/classes", h, {"name": cname, "grade_level": grade})["data"]
            class_map[cname] = created["id"]

    c1_id = class_map["三年级1班"]
    c2_id = class_map["三年级2班"]

    # 2. Students: 16 students in 三年级1班 (triggers real TablePagination across 2 pages!) + 8 in 三年级2班
    c1_roster = [
        ("30101", "林小明", "male", "数学课代表，思维活跃"),
        ("30102", "周小红", "female", "班长，组织能力强"),
        ("30103", "张小刚", "male", "体育委员，需加强计算细心度"),
        ("30104", "陈思雨", "female", "语文朗读优秀"),
        ("30105", "王浩然", "male", "英语口语突出"),
        ("30106", "李欣怡", "female", "学习委员，笔记工整"),
        ("30107", "赵子轩", "male", "科学实验积极分子"),
        ("30108", "孙梦琪", "female", "美术特长，板报负责人"),
        ("30109", "刘宇航", "male", "课堂回答积极"),
        ("30110", "吴若曦", "female", "阅读量丰富，作文优秀"),
        ("30111", "郑嘉豪", "male", "近两周进步明显"),
        ("30112", "黄梓涵", "female", "音乐课代表"),
        ("30113", "徐铭泽", "male", "作业书写需提醒"),
        ("30114", "朱婉清", "female", "乐于助人，小组长"),
        ("30115", "胡俊杰", "male", "逻辑推理能力强"),
        ("30116", "郭语桐", "female", "值日认真负责"),
    ]
    c2_roster = [
        ("30201", "沈泽宇", "male", "班长"),
        ("30202", "韩可馨", "female", "语文课代表"),
        ("30203", "杨明轩", "male", "数学成绩稳定"),
        ("30204", "何诗涵", "female", "英语朗读流畅"),
        ("30205", "罗天佑", "male", "热爱足球"),
        ("30206", "高静怡", "female", "纪律委员"),
        ("30207", "马子墨", "male", "书法特长"),
        ("30208", "梁佳宁", "female", "热心班级事务"),
    ]

    def ensure_students(cid: str, roster: list[tuple[str, str, str, str]]) -> list[dict]:
        existing = {s["name"]: s for s in api("GET", f"/classes/{cid}/students", h)["data"]["items"]}
        for no, stu_name, gender, note in roster:
            if stu_name not in existing:
                api("POST", f"/classes/{cid}/students", h, {
                    "student_no": no,
                    "name": stu_name,
                    "gender": gender,
                    "teacher_note": note,
                })
        return api("GET", f"/classes/{cid}/students", h)["data"]["items"]

    c1_students = ensure_students(c1_id, c1_roster)
    ensure_students(c2_id, c2_roster)
    stu_by_name = {s["name"]: s["id"] for s in c1_students}

    # 3. Three Exams + full class scores (populates ECharts score distribution & Student 360° trend line!)
    existing_exams = {e["title"]: e for e in api("GET", f"/classes/{c1_id}/exams", h)["data"]["items"]}
    exam_defs = [
        ("第一单元数学测验", "数学", "2026-10-12", [92, 96, 74, 88, 85, 95, 79, 83, 68, 91, 62, 87, 56, 90, 94, 82]),
        ("期中数学综合测试", "数学", "2026-11-11", [95, 98, 78, 90, 89, 97, 84, 86, 73, 93, 71, 89, 64, 92, 96, 85]),
        ("期末模拟数学测评", "数学", "2026-12-10", [97, 99, 82, 93, 91, 98, 86, 88, 77, 95, 76, 91, 69, 94, 98, 88]),
    ]
    for title, subject, edate, scores in exam_defs:
        if title in existing_exams:
            eid = existing_exams[title]["id"]
        else:
            eid = api("POST", f"/classes/{c1_id}/exams", h, {
                "title": title,
                "subject": subject,
                "exam_date": edate,
                "full_score": 100,
                "pass_score": 60,
                "excellent_score": 85,
            })["data"]["id"]
        score_items = []
        for idx, (_, name, _, _) in enumerate(c1_roster):
            sid = stu_by_name.get(name)
            if sid:
                sc = scores[idx]
                comment = "表现优异，继续保持" if sc >= 90 else ("稳步提升" if sc >= 75 else "建议加强基础计算练习")
                score_items.append({"student_id": sid, "score": sc, "comment": comment})
        api("PUT", f"/exams/{eid}/scores", h, {"scores": score_items})

    # 4. Point ledger records (if empty)
    existing_pts = api("GET", f"/classes/{c1_id}/points", h)["data"]["items"]
    if len(existing_pts) < 6:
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
            ("王浩然", 3, "英语情景剧表现出色"),
            ("郭语桐", 3, "值日卫生评比满分"),
        ]
        for sname, delta, reason in sample_pts:
            sid = stu_by_name.get(sname)
            if sid:
                api("POST", f"/classes/{c1_id}/points", h, {"student_id": sid, "delta": delta, "reason": reason})

    # 5. Leave requests (if empty)
    existing_leaves = api("GET", f"/classes/{c1_id}/leaves", h)["data"]["items"]
    if len(existing_leaves) == 0:
        for sname, ltype, reason in [
            ("张小刚", "sick", "发烧 38.2℃，医院就诊休息一天"),
            ("孙梦琪", "personal", "随家人参加市级少儿绘画比赛"),
        ]:
            sid = stu_by_name.get(sname)
            if sid:
                api("POST", f"/classes/{c1_id}/leaves", h, {
                    "student_id": sid,
                    "leave_type": ltype,
                    "start_at": "2026-12-15T08:00:00Z",
                    "end_at": "2026-12-15T17:00:00Z",
                    "reason": reason,
                })

    # 6. Weekly schedule for 三年级1班
    schedule_items = [
        (1, 1, "语文"), (1, 2, "数学"), (1, 3, "英语"), (1, 4, "科学"), (1, 5, "体育"), (1, 6, "班会"),
        (2, 1, "数学"), (2, 2, "语文"), (2, 3, "道德与法治"), (2, 4, "音乐"), (2, 5, "英语"), (2, 6, "美术"),
        (3, 1, "语文"), (3, 2, "数学"), (3, 3, "体育"), (3, 4, "英语"), (3, 5, "信息科技"), (3, 6, "科学"),
        (4, 1, "数学"), (4, 2, "语文"), (4, 3, "美术"), (4, 4, "体育"), (4, 5, "语文"), (4, 6, "音乐"),
        (5, 1, "英语"), (5, 2, "数学"), (5, 3, "语文"), (5, 4, "科学"), (5, 5, "道德与法治"), (5, 6, "体育"),
    ]
    api("PUT", f"/classes/{c1_id}/schedules", h, {
        "items": [{"week_day": d, "period": p, "subject": sub} for d, p, sub in schedule_items]
    })

    # 7. Homeworks, Teaching Resources & Parent Communications (if empty)
    if len(api("GET", f"/classes/{c1_id}/homeworks", h)["data"]["items"]) == 0:
        for title, subject in [
            ("分数加减法计算练习（第 42 页 1-8 题）", "数学"),
            ("背诵古诗《望天门山》并完成生字抄写", "语文"),
            ("Unit 5 重点句型朗读打卡 5 分钟", "英语"),
        ]:
            api("POST", f"/classes/{c1_id}/homeworks", h, {"title": title, "subject": subject})

    if len(api("GET", "/resources", h)["data"]["items"]) == 0:
        for cat, title in [
            ("教案", "三年级数学《长方形与正方形周长》示范教案"),
            ("课件", "《秋天的雨》多媒体朗读教学课件"),
            ("试卷", "2026 秋季三年级数学期末复习冲刺卷（含解析）"),
        ]:
            api("POST", "/resources", h, {"category": cat, "title": title})

    if len(api("GET", f"/classes/{c1_id}/communications", h)["data"]["items"]) == 0:
        for sname, channel, summary in [
            ("林小明", "wechat", "反馈近期数学课堂表现积极，建议拓展奥数思维题。"),
            ("徐铭泽", "phone", "与家长沟通作业书写速度与专注力培养，家长表示积极配合。"),
            ("郑嘉豪", "in_person", "肯定期中考试明显进步，共同制定下一阶段阅读计划。"),
        ]:
            sid = stu_by_name.get(sname)
            if sid:
                api("POST", f"/classes/{c1_id}/communications", h, {
                    "student_id": sid,
                    "channel": channel,
                    "summary": summary,
                    "result": "已达成家校协同计划",
                })

    print("DEMO_SEED_DONE: 3 classes, 24 students, 3 exams (48 scores), 12 points, 2 leaves, 30 schedule slots, 3 homeworks, 3 resources, 3 communications.")


if __name__ == "__main__":
    main()
