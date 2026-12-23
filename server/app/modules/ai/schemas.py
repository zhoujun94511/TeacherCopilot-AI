import uuid
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

ProviderType = Literal[
    "anthropic",
    "qwen",
    "gemini",
    "deepseek",
    "openai",
    "ollama",
    "openai_compatible",
    "dify",
]


class CreateProviderRequest(BaseModel):
    name: str = Field(default="", max_length=100)
    provider_type: ProviderType = "openai_compatible"
    base_url: str = Field(default="", max_length=500)
    api_key: str = ""
    model_name: str = Field(default="", max_length=120)
    capabilities: dict[str, Any] | None = None
    default_params: dict[str, Any] = Field(
        default_factory=lambda: {"temperature": 0.1, "stream": True, "thinking_mode": "default"}
    )
    is_default: bool = False


class UpdateProviderRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    provider_type: ProviderType | None = None
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = None
    model_name: str | None = Field(default=None, min_length=1, max_length=120)
    capabilities: dict[str, Any] | None = None
    default_params: dict[str, Any] | None = None
    is_active: bool | None = None


class CreateAITaskRequest(BaseModel):
    task_type: Literal["exam_grading", "homework_grading", "analysis", "comment", "lesson_plan"]
    class_id: uuid.UUID
    source_type: Literal["exam", "homework"] | None = None
    source_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)
    provider_id: uuid.UUID | None = None
    image_filenames: list[str] = Field(default_factory=list, max_length=20)
    input_payload: dict[str, Any] = Field(default_factory=dict)


class RecordRawResultRequest(BaseModel):
    raw_model_text: str = Field(min_length=2)


class TeacherReviewRequest(BaseModel):
    total_score: Decimal = Field(ge=0, le=Decimal("9999.99"))
    overall_comment: str | None = None
    questions: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


class QualityCheckRequest(BaseModel):
    file_id: uuid.UUID


class BatchAdoptRequest(BaseModel):
    task_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    exam_id: uuid.UUID | None = None
    only_green: bool = True



class CreateConversationRequest(BaseModel):
    skill_name: str = Field(default="lesson-planning", max_length=64)
    title: str = Field(min_length=1, max_length=160)
    class_id: uuid.UUID | None = None


class UpdateConversationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    skill_name: str | None = Field(default=None, min_length=1, max_length=64)


class ChatMessageRequest(BaseModel):
    prompt: str = Field(default="", max_length=8000)
    provider_id: uuid.UUID | None = None
    image_file_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None
    skill_name: str | None = Field(default=None, max_length=64)


class ApplyAIActionRequest(BaseModel):
    action_type: Literal[
        "create_homework",
        "update_student_note",
        "create_resource",
        "create_communication",
        "update_evaluation_comment",
    ]
    class_id: uuid.UUID
    title: str = Field(default="", max_length=120)
    subject: str = Field(default="综合", max_length=64)
    content: str = Field(min_length=1, max_length=100_000)
    student_id: uuid.UUID | None = None
    category: str = Field(default="教案", max_length=64)
    tags: list[str] = Field(default_factory=list, max_length=20)
    channel: Literal["phone", "wechat", "in_person", "sms"] = "wechat"
    result: str | None = Field(default=None, max_length=1000)
    term_label: str | None = Field(default=None, max_length=32)
    teacher_confirmed: bool = False


SKILL_SYSTEM_PROMPTS: dict[str, str] = {
    "lesson-planning": "你是一名资深中小学教研员，请生成结构清晰、可落地课堂的教学设计/教案大纲。",
    "grade-analysis": "你是一名中小学学情分析专家，请结合班级真实考试数据剖析薄弱知识点与分层辅导建议。",
    "homework-analysis": "你是一名中小学学科教师，请设计分层作业方案或分析作业共性问题。",
    "attendance-summary": "你是一名资深班主任，请结合班级考勤与请假数据总结出勤情况与跟进建议。",
    "class-meeting": "你是一名优秀班主任，请策划互动性强、主题鲜明的主题班会流程方案。",
    "exam-generator": "你是一名命题教研员，请按知识点难度梯度生成针对性练习或测验题目与参考答案。",
    "parent-message": "你是一名经验丰富的班主任，请起草温和、具体、尊重家长的家校沟通草稿（提醒教师确认后再发送）。",
    "semester-comments": "你是一名中小学班主任，请生成鼓励性与具体建议并重的期末评语草稿。",
    "student-analysis": "你是一名学生成长导师，请结合该生近期表现给出具体可执行的个性化辅导方案。",
    "weekly-report": "请帮助班主任整理清晰简洁的班级周报草稿。",
}


