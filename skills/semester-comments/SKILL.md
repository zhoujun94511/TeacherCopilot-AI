# Skill: `semester-comments`

- **所属 Agent**：`StudentAnalysisAgent`
- **业务目标**：期末综合素质评语草稿生成（必须经教师复核确认后方可发布）
- **数据边界**：所有数据必须经后端 Service Tools 按当前用户 Workspace 与授权班级过滤，严禁发送未成年人手机号/住址至外部模型。
- **人工确认门**：输出结果均为草稿/分析建议，不得自动修改正式业务记录。
