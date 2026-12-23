# TeacherCopilot-AI 全栈测试策略与验收标准

## 1. 测试金字塔与执行命令

| 平台 | 测试层次 | 执行命令 |
|---|---|---|
| **Backend (`server/`)** | pytest 集成测试（认证/轮换/重放吊销、Fail-Closed 隔离、P2 业务、P3 离线同步与冲突、P4 扩展业务、P5 AI 护栏与幂等采纳、P6 私有文件与推送）+ Alembic 全量升降级 | `cd server && ../.venv/bin/pytest -v` |
| **Web (`apps/web/`)** | `vue-tsc --noEmit` 严格类型检查 + `vite build` + Vitest 组件单测 + Playwright E2E（部署态） | `cd apps/web && npm run build && npm run test:unit` |
| **Android (`apps/android/`)** | Gradle KTS 多模块配置 + Kotlin 编译 + JUnit（同步状态机、冲突保留、指数退避、业务规则）+ Compose UI Test（模拟器） | `cd apps/android && JAVA_HOME=/opt/homebrew/opt/openjdk@17 gradle :sync:test --no-daemon` |
| **iOS (`apps/ios/`)** | Swift 6 编译 + SwiftPM XCTest（Design Tokens、OpenAPI 解码、业务规则、离线同步状态机）+ XCUITest（Simulator） | `cd apps/ios && swift test` |
| **三端契约** | OpenAPI 3.1 路径数、共享错误码、三端品牌色 Token 一致性 | `.venv/bin/python scripts/verify_contracts_and_tokens.py` |

## 2. 诚实汇报原则
- 区分「已实现」「已测试」「已验证」「受环境限制无法验证」。
- 未在真实 Docker/浏览器/Android 模拟器/iOS Simulator 上执行的验证项，一律明确标注环境限制，绝不伪称通过。
