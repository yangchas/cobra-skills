---
name: card-dispatch-workflow
description: >-
  Executor-agnostic multi-agent card dispatch, role separation, preflight validation,
  and structured completion callback workflow. Supports Codex, Claude, Gemini, local
  subagents, or custom CLI runners. Use whenever orchestrating isolated builder/runner/
  scout/auditor tasks via task cards and verifying completion before merging.
---

# Card Dispatch & Callback Workflow（多执行器派卡、角色分工与回调验收）

本 Skill 定义了一套**不绑定具体项目与模型厂商**的“主代理调度 + 独立执行器（`codex` / `claude` / `gemini` / `subagent` / 自定义 CLI）+ 回调门禁验收”工程协作标准。

---

## 一、核心原则：调度与执行分离

1. **主代理（Orchestrator / Brain）职责**：
   - 调研根因、划分工作边界、编写任务卡（Card）、创建隔离 worktree；
   - 派发前执行 `preflight` 校验；
   - 执行器完成后通过 `callback` 脚本与独立门禁（测试/红队脚本）核验成果，确认无误后再 `git merge --no-ff` 合入主干并清理 worktree。
   - **主代理不得在未派卡或未隔离的情况下直接手改生产源码或历史账本。**
2. **执行器（Executor）职责**：
   - 严格在卡片规定的 `SCOPE_WRITE` 白名单内工作；
   - 执行前记录工作区基线快照，结束时按统一 `REPORT` 格式输出 `VERDICT` 与可验证证据；
   - **不得擅自 `git merge` / `push` 主干，不得触碰白名单外文件。**

---

## 二、五类标准角色分工（`ROLE`）

| `ROLE` | 权限边界 | 适用场景 | 推荐隔离方式 |
| :--- | :--- | :--- | :--- |
| **`builder`** | 可写指定源码/测试与报告 | 生产代码新增/修改、Bug 修复、单测编写 | 独立 `git worktree` + 分支 |
| **`runner`** | 仅写报告/证据目录与指定运行产物，严禁改源码 | 历史回测、因子统计、实盘数据补算/修复 | 只读源码 + 指定数据/证据目录 |
| **`scout`** | 只读代码、日志、配置与数据库 | 根因排查、链路审计、现状盘点 | 只读沙箱 |
| **`auditor`** | 仅写独立审计报告，严禁改源码与业务数据 | 未来函数审查、安全审计、Diff 对抗评审 | 独立审计目录 |
| **`scribe`** | 仅写文档/Skill/总结报告 | 文档沉淀、复盘整理、Skill 固化 | 工作区文档范围 |

---

## 三、多执行器路由（Executor-Agnostic）

卡片头通过 `EXECUTOR:` 指定执行器（优先级：**卡片头 `EXECUTOR:` > 环境变量 `CARD_EXECUTOR` > 默认值**），支持但不限于：
- **`codex`**：`codex exec -m <MODEL> -c model_reasoning_effort=<EFFORT> -s <SANDBOX> -C <WORKDIR> ...`
- **`claude`**：`claude -p --model <MODEL> --effort <EFFORT> --permission-mode bypassPermissions ...`
- **`gemini`**：`gemini -p ...` 或 IDE/CLI Subagent（`invoke_subagent`）
- **`subagent`**：Agent 平台原生子代理（如 `self` / `research` / 自定义 `TypeName`）
- **`custom`**：任意自定义包装脚本（由环境变量 `CARD_CUSTOM_CMD` 传入）

> 模型与推理强度同样通过 `MODEL:` / `EFFORT:` 在卡头按任务难度灵活覆盖，简单任务用轻量模型，复杂工程/回测用高推理模型。

---

## 四、标准任务卡协议（`cards/<ID>.md`）

每张卡片必须包含以下核心头字段与正文结构：

```markdown
ID: C1001
STATUS: ready
ROLE: builder          # builder | runner | scout | auditor | scribe
EXECUTOR: codex        # 可选：codex | claude | gemini | subagent | custom
MODEL:                 # 可选：覆盖默认模型
EFFORT:                # 可选：low | medium | high
COMMIT: yes            # yes（builder 在分支提交）| no
SCOPE_WRITE: <明确允许写入的文件或目录白名单，逗号分隔>
ORACLE: <机器可判定的成功标准，如 pytest 全过 / REDTEAM_GATE: PASS>
NOT_DO: <显式禁区，如 不发真邮件 / 不改生产配置 / 不 merge/push>
REPORT: reports/C1001.md
GOAL:
1. ...
```

### 报告强制格式（`<= 40` 行，便于回调脚本机读）
```markdown
VERDICT: DONE | BLOCKED | PARTIAL
FACTS: <关键事实与数值>
CHANGES: <修改的文件列表与一句话说明>
EVIDENCE: <实跑命令与关键输出行>
OPEN: <未决风险、阻塞原因或需主代理决策项>
```

---

## 五、全生命周期闭环与回调脚本

### 1. 派前检查（`scripts/preflight_check.py`）
- 校验必填字段、合法 `ROLE` 与 `EXECUTOR`、以及 `SCOPE_WRITE` 非空；
- 重派同一张卡前，**先归档上次运行的 `reports/<ID>.md` 与 `runs/<ID>.log`**，避免覆盖失败现场；
- 留存运行前文件哈希快照（`runs/<ID>.before`），便于事后审计是否越界修改。

### 2. 失败处理与连续两次失败复盘铁律
- **单次失败（`BLOCKED` / `PARTIAL` / 门禁失败）**：先排查是卡片指令歧义、`SCOPE_WRITE` 遗漏、还是前置假设错误；**必须先修正卡片内容或权限后再重派**，严禁原封不动盲目重跑。
- **连续两次失败**：**立即停止继续派卡**，强制转入深度复盘（只读核查数据、权限、代码结构或假设本身），问题拆小并验证清楚后再重新立卡。

### 3. 干完回调脚本（`scripts/card_callback.py`）
任务结束后运行回调脚本，把报告 `VERDICT` 与自动化门禁结果汇总为**一行明确状态 + 标准化退出码**：

| 退出码 | 含义 | 主代理后续动作 |
| :---: | :--- | :--- |
| **`0`** | `DONE` 且门禁 `GREEN` | 核验 diff -> 主干复跑门禁 -> `git merge --no-ff` 合入 -> `--ack` |
| **`4`** | `BLOCKED` | 读取 `OPEN` 阻塞原因 -> 补齐前提/权限或修正卡片后重派 |
| **`5`** | `PARTIAL` | 检查未完成项或由主代理补跑最终验收门禁 |
| **`6`** | `DONE` 但门禁 `RED` | 严禁合入！定位失败用例并修卡返工 |
| **`7`** | 无报告或格式非法 | 检查执行器日志归档并排查崩溃原因 |

```bash
# 1. 派前校验
python3 scripts/preflight_check.py cards/C1001.md

# 2. 一键全自动执行（dispatch.sh -> postcard.py -> card_callback.py）
CARD_FW_DIR=./fw CARD_REPO_DIR=. CARD_EXECUTOR=codex bash scripts/runcard.sh C1001

# 3. 或者手动分步：派发 -> 机械范围核查 -> 回调汇总 -> 确认归档
bash scripts/dispatch.sh cards/C1001.md
python3 scripts/postcard.py C1001
python3 scripts/card_callback.py C1001
python3 scripts/card_callback.py --ack C1001
```

> 随包附带通用角色提示词模板 [`templates/roles/`](./templates/roles/COMMON.md)（`COMMON.md` / `builder.md` / `runner.md` / `scout.md` / `auditor.md` / `scribe.md`），可直接复制到新项目的 `fw/roles/` 使用。

---

## 六、本地系统映射（可选）
- 若在 **Cobra** 生产环境运行，本地 `/home/exedev/fw/bin/` 对应的实体脚本映射见 [cobra-fw-binding.md](./references/cobra-fw-binding.md)。
