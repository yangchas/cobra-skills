# Cobra Quant Skills

A-share quantitative research, intraday tape forensics, lookahead auditing, and production operations skills.

## Skill Layers（通用方法论 vs 系统私有运维）

### 1. 通用 A 股量化研发与复盘 Skills（可独立迁移复用）
不依赖特定生产目录结构，可直接复制到任意 A 股量化研究项目使用：

| Skill | 用途 |
| :--- | :--- |
| [pit-lookahead-audit](./pit-lookahead-audit/SKILL.md) | 7 项点时点（PIT）与未来函数防偷价审查清单 |
| [strategy-backtest-mining](./strategy-backtest-mining/SKILL.md) | 离散选股、Top-K 截断、非重叠账本、摩擦力与参数高原验证 |
| [opening-auction-factor-mining](./opening-auction-factor-mining/SKILL.md) | 集合竞价与早盘连续因子挖掘（IC/IR/分层/偏回归） |
| [strategy-discovery-sop](./strategy-discovery-sop/SKILL.md) | 从交易直觉→机制归因→样本外压测→组合路由的端到端研发 SOP |
| [intraday-tape-forensic-review](./intraday-tape-forensic-review/SKILL.md) | 竞价三切片 + 09:30–09:45 逐分钟资金流 + 情绪推演脚本（`--backtest` 可离线运行） |
| [card-dispatch-workflow](./card-dispatch-workflow/SKILL.md) | 跨模型/跨执行器（Codex/Claude/Gemini/Subagent）派卡、角色隔离、回调与门禁验收流 |
| [frontend-design](./frontend-design/SKILL.md) | 通用 UI 视觉与交互设计规范 |
| [ui-ux-pro-max](./ui-ux-pro-max/SKILL.md) | 多端 UI/UX 设计系统与排版规范 |

### 2. 系统私有生产运维 Skills（绑定 Cobra 运行时拓扑）
仅适用于 Cobra 生产环境（TDengine / Redis / `guardiand` / `kpl-feeder`）：

| Skill | 用途 |
| :--- | :--- |
| [cobra-system-playbook](./cobra-system-playbook/SKILL.md) | Cobra 主仓协作规范、派卡流程与 `strategy-ctl` 运维规则 |
| [cobra-data-scheduler-atlas](./cobra-data-scheduler-atlas/SKILL.md) | TDengine / Redis / `guardiand` / KPL 数据链路与邮件渲染规范 |
| [production-lifecycle-sop](./production-lifecycle-sop/SKILL.md) | 策略准入/退役 6 联单与 `guardiand` 平滑上线原子检查 |

## 环境变量约定（跨环境运行脚本时可选配置）
```bash
export PYTHON_BIN=python3                              # Python 解释器路径
export CORE_DATA_ROOT=/path/to/core-data             # 影子账本/热点数据根目录
export TD_CONFIG=/path/to/taos-cfg                   # TDengine 连接配置目录
export ENGINE_CORE_SRC=/path/to/engine_core/src      # 若脚本需复用底层适配器
```
