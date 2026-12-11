# Cobra 本地 `/home/exedev/fw/bin/` 映射说明

在 Cobra 生产环境中使用本工作流时，对应以下本地实体脚本：

| 通用步骤 | Cobra 本地脚本 | 说明 |
| :--- | :--- | :--- |
| 派前校验 | `/home/exedev/fw/bin/preflight_card <card>` | 校验卡头、路径与 `PLAN-MASTER` 对齐 |
| 角色权限校验 | `/home/exedev/fw/bin/role_guard` | 按 `ROLE` 限制工具与目录权限 |
| 多执行器派发 | `/home/exedev/fw/bin/dispatch <card>` | 支持卡头 `EXECUTOR: codex\|claude` 或 `FW_EXECUTOR` 环境变量，自动归档旧日志并注入 `TD_CONFIG` / `REDIS_URL` / `CORE_DATA_ROOT` |
| 干完回调 | `/home/exedev/fw/bin/card_callback <ID>` | 解析 `fw/reports/<ID>.md` 与 `fw/evidence/<ID>/AUTO.md`，写入 `fw/callbacks/<ID>.json`（`--ack` 确认） |
| 实盘门禁 | `/home/exedev/fw/bin/real_gate` / `redteam_gate.py --check-live` | 生产代码/配置合入 `main` 前强制取得 `REDTEAM_GATE: PASS` |
| 卡后评审 | `/home/exedev/fw/bin/review_card` / `spec_lint` / `postcard` | 规格检查与卡片归档 |
