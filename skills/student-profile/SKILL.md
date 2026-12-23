# Skill: `student-profile`

- **所属 Agent**：`StudentAnalysisAgent`
- **业务目标**：学生个体画像聚合解读（仅读取脱敏后的学业、出勤与积分指标）
- **数据边界**：所有数据必须经后端 Service Tools 按当前用户 Workspace 与授权班级过滤，严禁发送未成年人手机号/住址至外部模型。
- **人工确认门**：输出结果均为草稿/分析建议，不得自动修改正式业务记录。
