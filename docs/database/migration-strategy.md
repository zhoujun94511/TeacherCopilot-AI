# 数据库迁移、演进与数据保留策略

> **工具**：Alembic + SQLAlchemy 2.x Metadata  
> **目标**：保证个人自托管与团队生产部署的每一次版本升级均可预测、可回滚、零静默数据损坏。

---

## 1. Alembic 迁移规范

1. **禁止线上手动改表**：所有表结构、索引、约束变更必须通过 `server/alembic/versions/` 下的版本化迁移脚本管理，禁止在应用启动时使用 `Base.metadata.create_all()` 替代迁移。
2. **命名约定**：`YYYYMMDD_HHMM_<short_slug>.py`（如 `20261215_01_init_auth_workspace.py`），每条迁移必须包含明确的 `upgrade()` 与 `downgrade()`。
3. **Expand-and-Contract（先扩后缩）**：
   - 新增非空字段分两步：先加可空列并回填默认值 → 下个版本加 `NOT NULL` 约束。
   - 重命名或删除字段至少保留一个兼容小版本，确保旧版 Android/iOS 客户端在升级窗口内不崩溃。
4. **索引并发创建**：大数据量表新增索引在生产脚本中采用 `CREATE INDEX CONCURRENTLY`（需在 Alembic 中关闭单语句事务块 `autocommit_block()`）。
5. **CI 与发布前验证**：每次 PR 必须通过「空库 `alembic upgrade head` → `alembic downgrade -1` → 再次 `alembic upgrade head`」迁移可逆测试。

---

## 2. 软删除、归档与历史保留策略

| 数据类别 | 删除/归档策略 | 原因 |
|---|---|---|
| 班级 (`classes`) | 支持归档（`status='archived'`）与软删（`deleted_at`） | 保留往届学生与成绩档案，支持离线端增量同步删除信号 |
| 学生 (`students`) | 状态流转（`transferred`/`graduated`）或软删（`deleted_at`） | 保护历史考勤、成绩、评价引用完整性 |
| 考勤与积分 (`attendance_*`, `point_records`) | 考勤通过 `attendance_events` 留存每次修订；积分采用冲正/作废（`is_voided=true`），不物理覆写 | 满足教育业务可追溯与审计要求 |
| AI 批改任务 (`ai_tasks`) | 允许清理过程任务，但已采纳结果已快照至 `exam_scores.detail_snapshot` | 控制存储体积同时不丢失正式档案 |
| 审计日志 (`audit_logs`) | 只追加（Append-Only），默认保留 365 天（可按合规配置归档/清理） | 安全取证与未成年人数据访问追踪 |

---

## 3. 时区、日期与大查询治理

1. **时区统一**：PostgreSQL 会话时区固定 `UTC`，时间点存 `TIMESTAMPTZ`；自然日业务字段（如 `attendance_sessions.session_date`、`students.birth_date`、`exams.exam_date`）存 `DATE`，避免跨时区日期漂移。
2. **大数据量查询治理**：
   - 所有列表接口强制分页（默认 `page_size=20`，上限 `100`），游标分页用于同步流与审计日志。
   - 高频统计（成绩趋势、考勤月报、积分榜）均建立 `(workspace_id, class_id, ...)` 复合索引，P4/P7 阶段使用 `EXPLAIN ANALYZE` 核验执行计划。

---

## 4. 备份与恢复验证机制

- **逻辑备份**：每日定时 `pg_dump --format=custom --no-owner` 归档至备份卷，保留策略默认为「最近 7 天每日 + 最近 4 周每周」。
- **对象存储备份**：MinIO 桶通过 `mc mirror` 或版本化快照同步至备份目录。
- **恢复演练硬要求（P7 验收必过）**：提供 `scripts/restore-verify.sh`，在临时隔离数据库容器中恢复最新备份并校验核心表行数与迁移版本号，确认备份真正可用。
