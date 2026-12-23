# Skill: `student-analysis`

- **所属 Agent**：`StudentAnalysisAgent`
- **业务目标**：学生学情进退分析（正式统计由后端确定性算出，AI 仅生成可读解读与教学建议）
- **数据边界**：所有数据必须经后端 Service Tools 按当前用户 Workspace 与授权班级过滤，严禁发送未成年人手机号/住址至外部模型。
- **人工确认门**：输出结果均为草稿/分析建议，不得自动修改正式业务记录。
