"""Request-scoped backend i18n translator driven by the HTTP Accept-Language header."""

from __future__ import annotations

import re
from contextvars import ContextVar, Token

_request_locale: ContextVar[str] = ContextVar("tc_request_locale", default="zh-CN")

# Canonical English messages keyed by standardized error code
_EN_ERROR_CODES: dict[str, str] = {
    "AUTH_INVALID_CREDENTIALS": "Invalid username or password.",
    "AUTH_TOKEN_MISSING": "Authentication token is required.",
    "AUTH_TOKEN_INVALID": "Invalid authentication token.",
    "AUTH_TOKEN_EXPIRED": "Session expired. Please sign in again.",
    "AUTH_TOKEN_REVOKED": "Session has been revoked. Please sign in again.",
    "AUTH_USER_INACTIVE": "Account is disabled.",
    "AUTH_USER_DISABLED": "Account is disabled.",
    "AUTH_USER_EXISTS": "Username or email is already registered.",
    "EMAIL_ALREADY_EXISTS": "This email address is already in use.",
    "USERNAME_RESERVED": "This username is reserved for platform administrators.",
    "AUTH_PASSWORD_WEAK": "Password must be at least 8 characters and include letters and numbers.",
    "AUTH_OLD_PASSWORD_WRONG": "Current password is incorrect.",
    "QR_EXPIRED": "QR code expired. Please refresh and try again.",
    "QR_ALREADY_USED": "This QR code has already been used.",
    "QR_CANCELLED": "QR sign-in was cancelled. Please refresh the QR code.",
    "QR_ALREADY_SCANNED": "This QR code was already scanned by another device.",
    "QR_NOT_SCANNED": "Please scan the QR code before confirming sign-in.",
    "QR_FORBIDDEN": "Not authorized to operate on this QR sign-in session.",
    "QR_INVALID_SECRET": "Invalid QR polling secret.",
    "WORKSPACE_HEADER_REQUIRED": "X-Workspace-Id header is required.",
    "WORKSPACE_ACCESS_DENIED": "You do not have access to this workspace.",
    "WORKSPACE_NOT_FOUND": "Workspace not found.",
    "WORKSPACE_MEMBER_EXISTS": "This user is already a member of the workspace.",
    "WORKSPACE_LAST_OWNER": "Cannot remove or demote the last workspace owner.",
    "CLASS_ACCESS_DENIED": "You do not have access to this class.",
    "PERMISSION_DENIED": "You do not have permission to perform this action.",
    "RESOURCE_NOT_FOUND": "Requested resource was not found.",
    "RESOURCE_CONFLICT": "Resource already exists or conflicts with current state.",
    "IDEMPOTENCY_CONFLICT": "Idempotency key conflicts with another class or resource.",
    "VALIDATION_ERROR": "Invalid request parameters.",
    "INVALID_OPERATION": "This operation is not allowed in the current state.",
    "INVALID_STATE_TRANSITION": "Invalid state transition.",
    "SESSION_LOCKED": "Attendance session is locked and cannot be modified.",
    "VERSION_CONFLICT": "Version conflict detected. Please refresh and try again.",
    "INTEGRITY_ERROR": "Data integrity constraint conflict. Please refresh and retry.",
    "SYNC_PROTOCOL_UNSUPPORTED": "Client sync protocol version is no longer supported.",
    "SYNC_DEVICE_REVOKED": "This device session has been revoked.",
    "RATE_LIMITED": "Too many requests. Please try again later.",
    "FILE_TYPE_NOT_ALLOWED": "Unsupported file type.",
    "FILE_TOO_LARGE": "File exceeds the maximum allowed size.",
    "FILE_NOT_FOUND": "File not found.",
    "FILE_COMPRESS_FAILED": "Failed to compress image under 2MB. Please try another image.",
    "INVALID_IMAGE_FILE": "Attachment is not a valid image file.",
    "INVALID_HANDSHAKE_KEY": "Invalid AES handshake public key.",
    "AES_KEY_EXPIRED": "AES session key expired. Please re-handshake.",
    "AES_DECRYPT_FAILED": "Failed to decrypt AES-256-GCM request payload.",
    "AES_ENCRYPTION_REQUIRED": "This sensitive endpoint requires AES-256-GCM transport encryption.",
    "PAYLOAD_TOO_LARGE": "Request payload exceeds the maximum allowed size.",
    "AI_PROVIDER_NOT_FOUND": "AI provider configuration not found.",
    "AI_PROVIDER_NOT_CONFIGURED": "AI model provider is not configured. Please add an API key first.",
    "AI_KEY_DECRYPT_FAILED": "Failed to decrypt model API key. Please re-save your API key.",
    "AI_VISION_NOT_SUPPORTED": "Selected AI model does not support images and no OCR text was extracted.",
    "AI_TASK_NOT_FOUND": "AI task not found.",
    "AI_TASK_ALREADY_ADOPTED": "This AI grading task has already been adopted.",
    "AI_CONFIRMATION_REQUIRED": "Teacher review confirmation is required before adopting AI results.",
    "AI_UPSTREAM_TIMEOUT": "AI model request timed out. Please retry.",
    "AI_CALL_FAILED": "AI model request failed. Please check provider settings.",
    "OCR_NOT_CONFIGURED": "OCR service is not configured.",
    "ASR_NOT_CONFIGURED": "Speech recognition service is not configured.",
    "ASR_UPSTREAM_ERROR": "Speech recognition request failed. Please try again.",
    "DB_UNAVAILABLE": "Database service is temporarily unavailable.",
    "PASSCODE_REQUIRED": "A passcode is required to view this report card.",
    "PASSCODE_INVALID": "Incorrect report card passcode.",
    "REGISTRATION_DISABLED": "Self-registration is disabled on this server. Ask your administrator for an account.",
    "STUDENT_NOT_ASSIGNED": "Please assign a student to this grading task before adopting.",
    "STUDENT_NOT_ACTIVE": "Student is no longer active in this class.",
    "DIMENSION_EXISTS": "An evaluation dimension with this name already exists.",
}

# Exact Chinese message -> English mapping for every ok_response / ad-hoc message
_EN_MESSAGE_MAP: dict[str, str] = {
    "成功": "Success",
    "操作成功": "Operation succeeded",
    "登录成功": "Signed in successfully",
    "注册成功": "Registered successfully",
    "刷新成功": "Token refreshed",
    "已退出登录": "Signed out",
    "已安全退出": "Signed out safely",
    "密码已更新": "Password updated",
    "密码已修改，其他设备会话已注销": "Password updated; other device sessions have been signed out",
    "设备已注销": "Device session revoked",
    "工作空间已创建": "Workspace created",
    "成员已加入工作空间": "Member added to workspace",
    "成员已移除": "Member removed",
    "成员角色已更新": "Member role updated",
    "班级已创建": "Class created",
    "班级信息已更新": "Class updated",
    "班级已归档": "Class archived",
    "已全部标记已读": "All notifications marked as read",
    "学生已添加": "Student added",
    "学生信息已更新": "Student updated",
    "学生已删除": "Student deleted",
    "学生已软删除": "Student archived",
    "学生个人信息已彻底匿名化清除": "Student personal data has been permanently anonymized",
    "成长报告卡分享链接已撤销": "Report card share link revoked",
    "监护人已添加": "Guardian added",
    "监护人信息已更新": "Guardian updated",
    "监护人已删除": "Guardian deleted",
    "课程已创建": "Course created",
    "课程表已保存": "Timetable saved",
    "座位表已保存": "Seating chart saved",
    "考勤会话已创建": "Attendance session created",
    "考勤记录已保存": "Attendance records saved",
    "考勤已提交": "Attendance submitted",
    "请假已登记": "Leave request submitted",
    "请假已批准": "Leave approved",
    "请假已驳回": "Leave rejected",
    "已销假": "Leave returned",
    "已完成销假": "Leave return recorded",
    "班级成员授权已保存": "Class member permissions saved",
    "班级成员授权已移除": "Class member permissions removed",
    "作业未交提醒已生成": "Homework reminder generated",
    "积分规则已创建": "Point rule created",
    "积分已记录": "Points recorded",
    "积分记录已作废": "Point record voided",
    "积分记录已撤销": "Point record already voided",
    "已作废": "Voided",
    "评价维度已创建": "Evaluation dimension created",
    "综合素质评价已保存": "Holistic evaluation saved",
    "考试已创建": "Exam created",
    "成绩已保存": "Scores saved",
    "作业已发布": "Homework published",
    "作业完成情况已更新": "Homework submissions updated",
    "背书任务已创建": "Recitation task created",
    "背书状态已更新": "Recitation status updated",
    "家校沟通记录已保存": "Parent communication logged",
    "教学资源已归档": "Teaching resource archived",
    "私有文件已登记": "File uploaded",
    "已标记已读": "Marked as read",
    "推送设备已注册": "Push device registered",
    "冲突已处理": "Conflict resolved",
    "冲突已解决": "Conflict resolved",
    "冲突已解决并留痕": "Conflict resolved and logged",
    "模型供应商已保存": "AI provider saved",
    "模型供应商已更新": "AI provider updated",
    "模型供应商已删除": "AI provider deleted",
    "已设为当前默认供应商": "Set as default AI provider",
    "协议与配置校验通过": "Provider protocol and credentials verified",
    "AI 任务已创建": "AI task created",
    "AI 任务已取消": "AI task cancelled",
    "AI 任务已重新入队": "AI task re-queued",
    "幂等命中已有 AI 任务": "Returned existing idempotent AI task",
    "已进入教师复核阶段": "Moved to teacher review",
    "教师复核修改已保存": "Teacher review edits saved",
    "已采纳": "Adopted",
    "已采纳并写入正式成绩": "Adopted and written to official grades",
    "当前没有可批量采纳的待复核任务": "No pending high-confidence tasks available for batch adoption",
    "对话已创建": "Conversation created",
    "生成成功（请教师人工核对后使用）": "Generated successfully (please review before use)",
    "画质检测完成": "Image quality check completed",
    "语音转写完成": "Voice transcription completed",
    "已保存为班级作业": "Saved as class homework",
    "已写入学生教师评语": "Saved to student teacher note",
    "已生成错题巩固作业": "Wrong-question practice homework generated",
    "批量批改任务已入队": "Batch grading tasks queued",
    "已绑定批改学生": "Student assigned to grading task",
    "成长报告卡分享链接已生成": "Growth report card share link created",
    "任务已取消": "Task cancelled",
    "任务已重试": "Task re-queued",
    "二维码已生成": "QR code generated",
    "扫码成功，请确认登录网页端": "QR code scanned, please confirm web sign-in",
    "已确认登录网页端": "Web sign-in confirmed",
    "已取消扫码登录": "QR sign-in cancelled",
    "二维码已过期，请刷新网页端二维码后重试": "QR code expired. Refresh the web QR code and try again",
    "该二维码已完成登录确认": "This QR code has already been confirmed",
    "该扫码登录已取消，请刷新二维码": "QR sign-in was cancelled. Refresh the QR code",
    "该二维码已被其他设备扫描": "This QR code was already scanned by another device",
    "无权确认其他设备扫描的二维码": "Not authorized to confirm a QR code scanned by another device",
    "无权取消其他设备扫描的二维码": "Not authorized to cancel a QR code scanned by another device",
    "扫码轮询凭据无效": "Invalid QR polling secret",
    "AES 传输握手成功": "AES transport handshake succeeded",
    "AES 加密白名单已更新": "AES encryption whitelist updated",
    "5 分钟内已发送过催交提醒，已复用提醒文案": "Reminder already sent within 5 minutes; reused existing notice",
    "幂等命中已有批量批改任务": "Idempotently matched existing batch grading tasks",
    "个人资料已更新": "Profile updated",
    "作业已删除": "Homework deleted",
    "作业已更新": "Homework updated",
    "家校沟通记录已删除": "Parent communication deleted",
    "家校沟通记录已更新": "Parent communication updated",
    "对话已删除": "Conversation deleted",
    "对话已更新": "Conversation updated",
    "已保存为家校沟通记录": "Saved as parent communication",
    "已保存为教学资源": "Saved as teaching resource",
    "已写入综合评价评语": "Saved to holistic evaluation comment",
    "教学资源已删除": "Teaching resource deleted",
    "教学资源已更新": "Teaching resource updated",
    "文件已删除": "File deleted",
    "积分规则已停用": "Point rule deactivated",
    "积分规则已更新": "Point rule updated",
    "考试已删除": "Exam deleted",
    "考试已更新": "Exam updated",
    "背书任务已删除": "Recitation task deleted",
    "背书任务已更新": "Recitation task updated",
    "评价维度已停用": "Evaluation dimension deactivated",
    "评价维度已更新": "Evaluation dimension updated",
    "跟进状态已更新": "Follow-up status updated",
}

# Dynamic Chinese ok_response message patterns -> English formatter
_EN_DYNAMIC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"^已一键采纳\s*(\d+)\s*份高置信试卷并写入正式成绩$"),
        r"Batch-adopted \1 high-confidence paper(s) into official grades",
    ),
    (
        re.compile(r"^成功导入\s*(\d+)\s*条成绩$"),
        r"Imported \1 score record(s)",
    ),
    (
        re.compile(r"^成功导入\s*(\d+)\s*名学生$"),
        r"Imported \1 student(s)",
    ),
]


def resolve_locale(accept_language: str | None) -> str:
    if not accept_language:
        return "zh-CN"
    first = accept_language.split(",")[0].strip().lower()
    if first.startswith("en"):
        return "en-US"
    return "zh-CN"


def set_request_locale(accept_language: str | None) -> Token[str]:
    return _request_locale.set(resolve_locale(accept_language))


def reset_request_locale(token: Token[str]) -> None:
    _request_locale.reset(token)


def get_request_locale() -> str:
    return _request_locale.get()


def translate_message(code: str | None, message: str) -> str:
    """Translate API response messages to English when Accept-Language requests English."""
    if _request_locale.get() != "en-US":
        return message
    if code and code != "OK" and code in _EN_ERROR_CODES:
        return _EN_ERROR_CODES[code]
    if message in _EN_MESSAGE_MAP:
        return _EN_MESSAGE_MAP[message]
    for pattern, replacement in _EN_DYNAMIC_PATTERNS:
        if pattern.match(message):
            return pattern.sub(replacement, message)
    # If the message is already pure ASCII/English, keep as-is
    if all(ord(ch) < 128 for ch in message):
        return message
    # Fallback for any remaining dynamic Chinese error messages when en-US is requested
    if code and code != "OK":
        return f"Request failed ({code})."
    return "OK"
