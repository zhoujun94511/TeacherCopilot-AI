"""Dynamic registry for teaching AI skills defined under `skills/*/SKILL.md`."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.modules.ai.schemas import SKILL_SYSTEM_PROMPTS

_DEFAULT_SKILL_META: dict[str, tuple[str, str, str, str]] = {
    "attendance-summary": (
        "考勤阶段汇总",
        "班级考勤阶段汇总（基于后端统计的出勤率、迟到/缺勤分布生成周/月总结）",
        "homeroom",
        "你是一名资深班主任，请结合班级考勤与请假数据总结出勤情况与跟进建议。",
    ),
    "class-meeting": (
        "主题班会策划",
        "主题班会流程与发言稿材料生成",
        "homeroom",
        "你是一名优秀班主任，请策划互动性强、主题鲜明的主题班会流程方案。",
    ),
    "evaluation-summary": (
        "综合素质评价汇总",
        "综合素质评价阶段汇总与改进建议",
        "homeroom",
        "你是一名中小学德育与班主任专家，请结合综合素质评价维度数据总结亮点与改进方向。",
    ),
    "exam-generator": (
        "分层试题与测验生成",
        "分层试题与单元测验卷草稿生成（含参考答案与分值结构）",
        "teaching",
        "你是一名命题教研员，请按知识点难度梯度生成针对性练习或测验题目与参考答案。",
    ),
    "exam-grading": (
        "AI 试卷与作业批改",
        "多模态 AI 试卷与作业批改（强制教师复核后采纳）",
        "grading",
        "你是中小学资深阅卷老师与 AI 试卷批改助手，遵循严格核验与人工复核原则。",
    ),
    "grade-analysis": (
        "成绩分布与学情分析",
        "考试成绩分布与薄弱点分析（基于程序计算的均分、及格率、优秀率生成分析报告）",
        "analysis",
        "你是一名中小学学情分析专家，请结合班级真实考试数据剖析薄弱知识点与分层辅导建议。",
    ),
    "homework-analysis": (
        "作业完成与错题分析",
        "作业完成率与共性错题归因分析",
        "teaching",
        "你是一名中小学学科教师，请设计分层作业方案或分析作业共性问题。",
    ),
    "leave-summary": (
        "请假趋势与销假摘要",
        "班级请假趋势与逾期未销假提醒摘要",
        "homeroom",
        "你是一名细心的班主任，请结合班级请假记录汇总请假趋势与待跟进销假提醒。",
    ),
    "lesson-planning": (
        "教案与课件大纲生成",
        "教案与课件大纲生成（结合学段、学科、课时目标与教学重难点）",
        "teaching",
        "你是一名资深中小学教研员，请生成结构清晰、可落地课堂的教学设计/教案大纲。",
    ),
    "parent-message": (
        "家校沟通草稿生成",
        "起草温和、具体、尊重家长的家校沟通草稿（需教师确认后发送）",
        "homeroom",
        "你是一名经验丰富的班主任，请起草温和、具体、尊重家长的家校沟通草稿（提醒教师确认后再发送）。",
    ),
    "points-analysis": (
        "积分激励分布分析",
        "班级积分流水结构与激励分布分析",
        "homeroom",
        "你是一名班级管理顾问，请结合班级积分记录分析学生激励分布与表扬建议。",
    ),
    "semester-comments": (
        "期末评语草稿生成",
        "期末综合素质评语草稿生成（必须经教师复核确认后方可发布）",
        "analysis",
        "你是一名中小学班主任，请生成鼓励性与具体建议并重的期末评语草稿。",
    ),
    "student-analysis": (
        "学生学情进退分析",
        "学生学情进退分析（正式统计由后端确定性算出，AI 仅生成可读解读与教学建议）",
        "analysis",
        "你是一名学生成长导师，请结合该生近期表现给出具体可执行的个性化辅导方案。",
    ),
    "student-profile": (
        "学生个体画像解读",
        "学生个体画像聚合解读（仅读取脱敏后的学业、出勤与积分指标）",
        "analysis",
        "你是一名学生发展指导老师，请基于脱敏学业、出勤与积分数据撰写客观温暖的个体画像解读。",
    ),
    "teaching-summary": (
        "阶段教学工作总结",
        "阶段/学期教学工作总结草稿生成",
        "teaching",
        "你是一名经验丰富的学科备课组长，请撰写条理清晰、数据支撑的阶段/学期教学工作总结。",
    ),
    "weekly-report": (
        "班级每周工作周报",
        "班级每周工作周报草稿生成",
        "homeroom",
        "请帮助班主任整理清晰简洁的班级周报草稿。",
    ),
}

_AGENT_CATEGORY_MAP: dict[str, str] = {
    "TeachingAgent": "teaching",
    "ClassTeacherAgent": "homeroom",
    "StudentAnalysisAgent": "analysis",
    "OfficeAssistantAgent": "grading",
}

_TITLE_PAREN_RE = re.compile(r"^\s*#\s+Skill:\s*`[^`]+`\s*[（(]([^）)]+)[）)]", re.MULTILINE)
_AGENT_RE = re.compile(r"\*\*所属\s*Agent\*\*\s*[：:]\s*`?([A-Za-z0-9_-]+)`?")
_GOAL_RE = re.compile(r"\*\*业务目标\*\*\s*[：:]\s*(.+)")


@dataclass(frozen=True)
class SkillDefinition:
    id: str
    name: str
    description: str
    category: str
    has_schema: bool
    system_prompt: str
    agent: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "has_schema": self.has_schema,
        }


def _find_skills_dir() -> Path | None:
    env_dir = os.environ.get("SKILLS_DIR", "").strip()
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir))
    here = Path(__file__).resolve()
    # Repo root: TeacherCopilot-AI/skills (parents[3]) or Docker /app/skills (parents[2])
    for idx in (3, 2, 4):
        if idx < len(here.parents):
            candidates.append(here.parents[idx] / "skills")
    for path in candidates:
        if path.is_dir():
            return path
    return None


def _parse_skill_dir(skill_dir: Path) -> SkillDefinition:
    skill_id = skill_dir.name
    skill_md = skill_dir / "SKILL.md"
    raw_text = skill_md.read_text(encoding="utf-8").strip() if skill_md.is_file() else ""
    has_schema = (skill_dir / "output_schema.json").is_file()

    default_name, default_desc, default_cat, default_prompt = _DEFAULT_SKILL_META.get(
        skill_id,
        (
            skill_id,
            f"教学 AI 技能：{skill_id}",
            "general",
            SKILL_SYSTEM_PROMPTS.get(skill_id, "你是 TeacherCopilot-AI 智能教师助理。"),
        ),
    )

    name = default_name
    m_title = _TITLE_PAREN_RE.search(raw_text)
    if m_title and m_title.group(1).strip():
        name = m_title.group(1).strip()

    agent = ""
    category = default_cat
    m_agent = _AGENT_RE.search(raw_text)
    if m_agent:
        agent = m_agent.group(1).strip()
        category = _AGENT_CATEGORY_MAP.get(agent, default_cat)

    description = default_desc
    m_goal = _GOAL_RE.search(raw_text)
    if m_goal and m_goal.group(1).strip():
        description = m_goal.group(1).strip()

    base_prompt = SKILL_SYSTEM_PROMPTS.get(skill_id) or default_prompt
    if raw_text:
        system_prompt = f"{base_prompt}\n\n[技能规范与边界]\n{raw_text}"
    else:
        system_prompt = base_prompt

    return SkillDefinition(
        id=skill_id,
        name=name,
        description=description,
        category=category,
        has_schema=has_schema,
        system_prompt=system_prompt,
        agent=agent,
    )


@lru_cache(maxsize=1)
def _load_registry() -> dict[str, SkillDefinition]:
    registry: dict[str, SkillDefinition] = {}
    skills_dir = _find_skills_dir()
    if skills_dir is not None:
        for child in sorted(skills_dir.iterdir(), key=lambda p: p.name):
            if child.is_dir() and (child / "SKILL.md").is_file():
                defn = _parse_skill_dir(child)
                registry[defn.id] = defn

    # Merge fallback defaults so all core skills remain available even in minimal deployments
    for skill_id, (name, desc, cat, base_prompt) in _DEFAULT_SKILL_META.items():
        if skill_id not in registry:
            registry[skill_id] = SkillDefinition(
                id=skill_id,
                name=name,
                description=desc,
                category=cat,
                has_schema=False,
                system_prompt=SKILL_SYSTEM_PROMPTS.get(skill_id, base_prompt),
            )
    return dict(sorted(registry.items(), key=lambda kv: kv[0]))


def reload_skills_registry() -> dict[str, SkillDefinition]:
    """Clear cache and reload skills from disk (useful in tests)."""
    _load_registry.cache_clear()
    return _load_registry()


def list_skills() -> list[dict[str, Any]]:
    """Return public metadata for all registered skills."""
    return [defn.to_public_dict() for defn in _load_registry().values()]


def get_skill(skill_id: str) -> SkillDefinition | None:
    return _load_registry().get((skill_id or "").strip())


def resolve_skill_system_prompt(skill_id: str | None) -> str:
    """Resolve rich system prompt instructions for any registered skill id."""
    key = (skill_id or "").strip()
    if key:
        defn = get_skill(key)
        if defn is not None:
            return defn.system_prompt
        if key in SKILL_SYSTEM_PROMPTS:
            return SKILL_SYSTEM_PROMPTS[key]
    return "你是 TeacherCopilot-AI 智能教师助理。"
