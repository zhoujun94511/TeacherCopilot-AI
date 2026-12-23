# Skill: `parent-message`（家校沟通草稿生成）

- **所属 Agent**：`ClassTeacherAgent`
- **数据最小化**：严禁将监护人手机号、家庭住址等未成年人敏感 PII 发送给外部模型；上下文仅包含脱敏后的学习/出勤/积分事实摘要。
- **人工确认门**：仅输出草稿文本，必须经教师编辑并勾选确认（`teacher_confirmed=true`）方可保存至 `communication_records` 或发送。
