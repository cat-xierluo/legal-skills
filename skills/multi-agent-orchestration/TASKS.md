# Multi-Agent Orchestration Tasks

本文件是本 Skill 的当前维护队列。历史实现细节以 Git、PR 和 `CHANGELOG.md` 为准；不要把已失效的本机绝对路径、terminal、Run、Task、Dispatch 或临时 capability 当作可恢复上下文。

## 状态与领取规则

| 状态 | 含义 | Agent 动作 |
|---|---|---|
| `READY` | 依赖与范围齐全，可领取 | 从最新 `origin/main` 新建短分支和独立 Worktree |
| `IN_PROGRESS` | 已有唯一 owner、候选分支和冻结起点 | 只由当前 owner 推进；其他 Agent 只读观察或独立 review |
| `RESTART_REQUIRED` | 目标仍有效，但旧候选/Worktree/证据已失效 | 先重建合同与基线，不复用旧运行身份 |
| `BLOCKED` | 前置任务未完成 | 不实施，只维护依赖事实 |
| `PARKED` | 等用户授权、外部 owner 或设计决定 | 不自动恢复 |
| `OBSERVE` | 只收集证据，尚未达到立项阈值 | 不修改生产规则 |
| `COMPLETE` | 已由合并提交或其他不可变证据关闭 | 不重复实现 |

领取 `READY` 任务前必须：`git fetch origin`；确认任务未被其他 PR/会话占用；记录 owner、分支、Worktree、base ref 与 immutable start SHA；只修改卡片允许范围；完成后写回 PR、测试和剩余 `NOT_VERIFIED`。任务未明确允许时，不编辑其他 Skill、个人配置或其他会话 Worktree。

## 当前执行顺序与波次

1. 通信能力波次：`ORCA-CROSS-PM-HANDOFF` 从最新 `origin/main` 重建合同并交付。
2. `ORCA-PEER-COMMS` → `ORCA-COMMS-E2E`；两项保持依赖阻塞，不提前实现。

Hermes 专项和 ZCode 专项不插入上述顺序；只有卡片状态转为 `READY` 且 owner 明确后才进入执行队列。

独立维护池另有 `HERMES-BASH-VERSION-GATE` 可领取；它只增加入口版本诊断，不得顺带处理首次 trust/MCP 交互或 GitHub merge 恢复。

## TASK-2026-09-24-EXACT-SHELL-FIRST-DENIAL-STOP — 首次拒绝止损与 PM 回执

- 状态：`IN_PROGRESS`（候选 live 协议验收已通过，尚未集成主干）；优先级：`P0`；Owner：Codex `/root`；候选分支 `fix/mao-first-shell-denial`，起点 `9e3a960a7fad4acee6c931b5080c34c960e8510b`，仅改本 Skill 和根 README 版本索引。
- 触发：course-generator Round 36 r13 的 Claude/MiniMax Worker 被 exact-only hook 拒绝六次 Shell，却继续生成课程，并在 Delivery 中自报零拒绝。该运行按 `INVALID_RUN` 结算，不能成为候选质量样本。
- 目标：首次 Shell 拒绝在 hook 内写入 Dispatch 绑定的不可覆盖 PM 回执，返回 Claude 顶层 `continue:false`，之后任何工具请求失败关闭；正常精确命令及默认策略不受影响。PM 独立审计原始 transcript，不采信 Worker 自报。
- 验收：正反例、两并发拒绝、回执漂移、授权不可读与历史 transcript 假报零拒绝回归通过；真实 Claude Code + Orca 拒绝 canary 证明首拒后无新增业务调用。Delivery、Orca Dispatch、外部 terminal 按真实状态独立结算。没有 live 正例前为 `NOT_VERIFIED`。
- 2026-09-24 候选证据：首拒故障注入 8/8、依赖门禁 183/183、metadata 32/32、launch 42/42、completion authority 8/8；Harness Failure Audit 无 finding，Security Scan 0 critical/0 high。相邻 `test_worker_delivery_prompt.py` 为 8/9，失败的 `test_delivered_binding_command_fails_closed_without_guessing_or_writing` 已在未改的冻结起点原样复现，不能归因于本修复，也不能写成全量通过。真实 provider/Orca 拒绝路径仍未验证。
- 2026-09-24 live smoke：冻结 commit `a65b4f968065a4c624ccd35668a70fea405b7668` 经 MAO/Orca 派发唯一 Claude Code + MiniMax-M3[1m] Worker，Run `run_83319a4caa97` / Dispatch `ctx_a2ac1b1f6f76`。允许的 check 与 Session Context 探针通过；第 3 次 Bash 调用 `ls` 在 hook 前执行闸门被拒，私有回执绑定本次 authority/completion/Dispatch，原始 JSONL 下一行出现 `hook_stopped_continuation` 且无后续 tool_use。PM 独立审计 1 次拒绝。Orca 不会自动失败：PM 对 external terminal 的 stop 返回 unknown，随后 abandon 撤销 capability、Task/Dispatch 标 failed；release 幂等返回 retained/identity_unproven。此项只关闭 Claude exact-only 首拒停机与回执，未关闭 supervisor 原子失败结算（EHCG-P011），亦未证明课程质量。完整证据见私有 Eval Harness `p013-shell-denial-smoke-result.md`。
- 非目标：不复用 r13 claim/Dispatch 或业务树，不声称已经完成 EHCG-P011 的 supervisor 原子 failed 状态，也不据静态 hook 测试宣称 course-generator v2.10.24 的语义质量。

## TASK-2026-09-22-EXACT-SHELL-POLICY — 逐命令精确 Shell 执行策略

- 状态：`COMPLETE`；优先级：`P0`；类型：`security-policy`；Owner：Codex `/root`。
- 候选合同：分支 `codex/mao-exact-shell-policy`；Worktree 由 Codex 以名称 `mao-exact-shell` 隔离管理（不持久化本机绝对路径）；integration base `main`；immutable start `0d942e97d456b861ed7e7ced2d57a6bd076cd070`。
- 触发证据：`course-generator` Round 36 r4 的弱模型 Worker 在长账本读取截断后自行运行未经授权的 `python3 -c`。现有 hook 虽会拒绝未授权 Python，但仍把 `cat`、`rg`、管道和常规 Git 生命周期命令归入通用安全类，无法为 Eval Harness 的高控制实验提供“除冻结逐字命令外全部拒绝”的可证明执行面。
- 目标：为 hook-enabled Worker 增加显式、默认关闭的精确 Shell 策略。启用后，普通 Shell 只接受 spawn authorization snapshot 中完整字符串精确匹配的命令；Orca 原生完成协议与 receipt 绑定的独立高风险能力继续走各自专门门禁，不得被普通 allowlist 绕过。
- 兼容边界：默认策略保持现有 safe-lifecycle + exact allowlist 行为；只有 PM 显式选择精确策略时才收紧。策略值必须写入 authorization snapshot、PM receipt 与 METADATA，并受快照哈希约束；未知值在资源创建前失败关闭。
- 验收：默认模式仍放行现有安全读取/交付命令；精确模式放行逐字授权命令，拒绝未列入的 `cat`、`python3 -c`、pipe、redirect、参数改写和相似前缀；spawn 产出的 snapshot/receipt/METADATA 三处策略一致；两套 Bash 的依赖门禁与 metadata 定向回归通过。
- 允许范围：`scripts/dependency-install-guard.py`、`scripts/spawn-worker.sh`、`scripts/spawn-worker-flags.sh`、`scripts/spawn-worker-metadata.sh`、对应定向测试、`SKILL.md`、`references/02-runtime-dependencies.md`、本 Skill 的 `TASKS.md`、`DECISIONS.md`、`CHANGELOG.md`，以及公开版本索引所需的根 `README.md`。
- 非目标：不把验证命令变成安装授权，不为 prompt-only backend 宣称机械保护，不替 Eval Harness 定义业务 Dataset 或评分规则。
- 交付证据：任务登记 commit `9b068f35`；实现与回归 commit `8520fbda`；Homebrew Bash 与 macOS `/bin/bash` 的依赖门禁均为 `179 pass / 0 fail`，参数解析均为 `44/44`，metadata 均为 `32/32`。Skill quick validate 与 Harness Failure Audit 通过；Security Scan 为 `0 critical / 0 high`，其余命中为既有受控能力和测试攻击样例。全 Skill instruction stability 因缺机器可读约束合同及 evaluator-signed 多轮证据仍为 `NOT_VERIFIED`，本任务不扩大为整体 Skill 稳定性声明。

## TASK-2026-09-22-SUPERVISED-SESSION-PROBE-AUTHORITY — 对齐监督协议核验命令与精确 Shell 授权

- 状态：`COMPLETE`；优先级：`P0`；类型：`integration-fix`；Owner：Codex `/root`。
- 候选合同：沿用分支 `codex/mao-exact-shell-policy` 的后续小版本修复；integration base `main`；起点为 exact Shell 文档提交 `f91a8ad3546f55fa2548db6dcc5e8e2a88ae4ab6`。
- 触发证据：`course-generator` Round 36 r5 的 MiniMax Worker 在 `exact_only` 下被连续拒绝。原始结构化 transcript 证明其中前两次并非越权执行，而是 Worker 尝试满足监督协议的 Session Context 核验/启动定位：Task 前缀强制要求运行一条 `jq + ls` 核验命令，但 spawn 写入的 authorization snapshot 没有该命令，协议与机械权限自相矛盾。第三次未经授权的 `python3 -c` 仍应继续拒绝。
- 目标：为监督式 Worker 建立单一来源、单行、可逐字复制的 Session Context 核验命令；Task 前缀和 `exact_only` authorization snapshot 必须消费同一字符串。只自动加入这一条协议必需命令，不开放任意 compound Shell、`python3 -c`、pipe、redirect 或相似变体。
- 允许范围：`scripts/orca-supervised-protocol.sh`、`scripts/spawn-worker.sh`、对应定向测试、`SKILL.md`、`references/02-runtime-dependencies.md`、本 Skill 的 `TASKS.md`、`DECISIONS.md`、`CHANGELOG.md`，以及公开版本索引所需的根 `README.md`。
- 验收：协议中的代码块与 authority helper 逐字一致且单行；监督式 `exact_only` 快照自动包含该命令；非监督式及默认 Shell 策略行为不扩张；未经授权 Python 和改写后的复合命令继续拒绝；Homebrew Bash 与 macOS Bash 3.2 的定向回归通过。
- 非目标：本任务不实现拒绝后的 Dispatch 自动 fencing，不改变失败终态 completion authority，也不把一次协议对齐扩大为真实 provider 全生命周期通过。
- 交付证据：任务登记 commit `f28085cb`；实现与回归 commit `91535f34`。Homebrew Bash 5.3 与 macOS Bash 3.2 的依赖门禁均为 `181/181`，metadata 均为 `32/32`，launch 均为 `42/42`，Wave 生命周期均为 `12/12`；规范命令真实执行返回一致的 Session Context 与存在目录。Skill quick validate 与 Harness Failure Audit 通过，Security Scan 为 `0 critical / 0 high`。真实 MiniMax/provider canary 尚未重跑，保留为 `NOT_VERIFIED`。

## TASK-2026-09-23-CLAUDE-EXACT-SHELL-PERMISSION-BRIDGE — 对齐 Claude 上游权限与精确 Shell 授权

- 状态：`COMPLETE`；优先级：`P0`；类型：`integration-fix`；Owner：Codex `/root`。
- 候选合同：沿用分支 `codex/mao-exact-shell-policy` 的后续小版本修复；integration base `main`；immutable start `a9063d04ca03ffe2539b8ec413bd2aa727904817`。
- 触发证据：`course-generator` Round 36 r6 的 MiniMax Worker 已成功执行 v2.27.8 的规范 Session Context 核验命令，但随后 Claude Code `--permission-mode auto` 在 PreToolUse hook 之前拒绝了 authorization snapshot 已逐字允许的 Python 胶囊，提示应添加 Bash permission rule。该命令没有进入现有 hook，因此 r6 只能记为 protocol invalid run；这不是课程产出质量样本。
- 目标：仅对 hook-enabled Claude Code + `exact_only` Worker，把同一份冻结 `allowed_shell_commands` 编译为项目本地 Claude `permissions.allow` 的逐字 Bash rule，使宿主上游权限不会先于 hook 拒绝合法精确命令；PreToolUse hook 与 PM receipt 继续作为最终权限来源，不得切换 `bypassPermissions`，不得生成通配前缀或扩大非 Shell 工具权限。
- 兼容与失败边界：保留 settings 中既有 permission rules 与 hooks；重复启动不得重复写入；无法安全编码为 Claude rule 的命令必须明确失败关闭或留在 hook 可证明但上游未放行的状态，不能静默改写命令。默认 Shell 策略、其他 backend、prompt-only 降级与非监督式行为不扩张。
- 允许范围：`scripts/spawn-worker.sh`、对应定向测试、`SKILL.md`、`references/02-runtime-dependencies.md`、本 Skill 的 `TASKS.md`、`DECISIONS.md`、`CHANGELOG.md`，以及公开版本索引所需的根 `README.md`。
- 验收：冻结快照与 Claude allow rules 逐项可追溯且只含 exact rules；保留既有 `Read` 等规则与 hook；相似前缀、参数改写、复合包装仍不获得 permission rule，最终 hook 仍拒绝；Homebrew Bash 与 macOS Bash 3.2 定向回归通过；至少一次真实 MiniMax/provider canary 证明合法业务胶囊可到达 hook，才能把 provider 生命周期从 `NOT_VERIFIED` 提升。
- 非目标：不在本任务实现 Eval Harness 的失败终态 receipt（EHCG-P010）或首次拒绝后的自动 fencing（EHCG-P011）；不把弱模型自行拼接未授权命令误归因于权限桥。
- r7 派发前证据（2026-09-23）：真实 MAO dry-run 在任何 worker/Dispatch 创建前以 `exact Claude Bash permission rules cannot contain wildcard *` 失败。根因不是任务命令越权，而是监督协议自身的规范 Session Context 探针同时包含 jq 正则 `*` 与 Bash `%/*`；v2.27.9 的正确 wildcard 失败关闭因此也拒绝了协议必需命令。修复边界：保持 PM 任务命令含 `*` 时失败关闭，只把协议自带探针改写为无 `*` 的等价单行命令，并补“真实 bridge dry-run 可编译 + 泛化 wildcard 仍拒绝”的成对回归。r7 保留为 pre-dispatch infrastructure invalid 证据；真实 provider canary 改由绑定新候选的新 attempt 承担。
- r8 完成证据（2026-09-23）：MAO 正式创建 Orca Run/Task/Dispatch，Claude 项目权限成功编译 10 条 exact Bash rule，runtime hook attestation 随后落盘；MiniMax 实际完成 243 块 bootstrap、8 章加总览 plan 与 4 个账本批次，说明合法业务胶囊已经越过上游权限分类并到达 hook/目标进程。Worker 后续因 course-generator 自身的 coverage term 修复在 4/4 预算耗尽而以目标失败结算，不回退权限桥结论。Delivery 已处理，Dispatch 为 `failed/settled`；外部终端按 release 合同保留。公开候选两套 Bash 回归仍分别为 dependency `183/183`、metadata `32/32`、launch `42/42`、flags `44/44`、Wave `14/14`。本任务只关闭 Claude + MiniMax + exact-only 合法命令路径，不证明课程质量、拒绝后自动 fencing、其他 provider/backend 或全 Skill instruction stability。

## TASK-2026-09-14-GIT-RM-AUTHORITY — 明确 tracked 文件删除权限

- 状态：`COMPLETE`；优先级：`P1`；类型：`security-policy`；Owner：Codex `/root`。
- 候选合同：分支 `codex/mao-git-rm-authority`；Worktree `/private/tmp/legal-skills-mao-git-rm-authority`；integration base `origin/main`；immutable start `67a5b6c35d76f2002806af781f876e1730599877`。
- 交付证据：PR #180；实现 commit `957d545700c4c23499b946bdf1f60155a4e95198`；独立 adversarial review `APPROVE`。依赖门禁在 Homebrew Bash 与 macOS Bash 3.2 各 170/170，metadata 各 31/31，worker prompt 9/9；完整维护矩阵主体通过，`smoke-orca-worker.sh` 因本机 Orca 缺少 `terminal.multiplex.v1` 按设计 SKIP(77)，fake control-plane smoke 通过；Skill quick validate 与 harness audit 通过，security audit 为 0 critical / 0 high。真实 Orca/provider supervised 全生命周期仍为 `NOT_VERIFIED`。
- 来源修正：原卡名为 `MINIMAX-LANE-ALLOWLIST`，但复核证明 provider 并非根因。合同中的 `node <script>` 和 `gh pr create` 已可执行；失败来自 Worker 改写精确命令，以及 `git rm <tracked>` 尚无授权分类。
- 目标：为 tracked 文件删除建立窄且可审计的合同；同时让 Worker prompt 明确验证命令必须与 authority receipt 完全一致，不得自行加 `export`、`cd`、命令替换或多行 body。
- 已冻结设计：内置分类器只允许单段命令 `git rm -- <一个 repo-relative tracked file>`；必须命中启动时冻结并进入 authority snapshot 的 `allowed_write_paths`。高风险分类先于精确 `allowed_shell_commands`，因此 `--allow-cmd` 不能覆盖 `-r`、`-f`、`--cached`、多路径、目录/submodule、pathspec、Shell 展开或范围外拒绝。
- 允许范围：`scripts/dependency-install-guard.py`、冻结 `allowed_write_paths` 所需的 spawn/authority 生产链及其测试、`templates/worker-prompt.md`、`scripts/orca-supervised-protocol.sh`、`scripts/test_worker_delivery_prompt.py`、`references/02-runtime-dependencies.md`、`references/14-pm-orchestrate.md`、必要的版本与任务同步。
- 验收：最小 tracked fixture 正例；untracked、范围外、`..`、glob、`-r`、`-f`、远端删除混淆和复合命令反例；拒绝时索引与工作树不变。
- 定向验证：`bash scripts/test-dependency-install-guard.sh`、`bash scripts/test-spawn-worker-metadata.sh`、`python3 scripts/test_worker_delivery_prompt.py`，随后执行完整维护矩阵。
- 非目标：不开放任意 Shell，不把 verification contract 变成通用命令授权。

## TASK-2026-09-13-ORCA-CROSS-PM-HANDOFF — 跨 PM 基线通知与任务交接

- 状态：`RESTART_REQUIRED`；优先级：`P1`；类型：`implementation`；Owner：未领取。
- 前置：`ORCA-COMMS-CONTRACT`（PR #153）与 `ORCA-WORKER-ASK-REPLY`（PR #154）已完成。
- 状态修正：旧卡记录的本地分支/Worktree 已不可用，冻结基线停留在 `9fec934c`；不得继续标记 `IN_PROGRESS`，也不得复用旧 Run/Task/Dispatch 或临时回执冒充当前候选证据。
- 下一动作：从最新 `origin/main` 重建一页 Harness/消息合同，重新核对当前 Orca CLI/runtime，再新建短分支和独立 Worktree。旧双 Run shell 试验只能作为设计输入。
- 目标：在两个独立 PM session 之间完成 `offer → accept/reject → immutable handoff receipt`，绑定 source/target task、repo、base ref、immutable head、影响范围、已验门禁、未验证项、唯一下一动作和失效条件。
- 必须覆盖：错误/关闭 sender、recipient 不存在、runtime/repo/main/head 漂移、重复交接、接收方沉默、幂等恢复，以及 Codex App task 与 Orca Run 的边界。
- 权限边界：交接消息不转移文件、Shell、安装、Git/merge 或 lifecycle 权限；接收方必须显式接受，过期后重新交接。
- 非目标：不建立跨平台全局总线，不自动合并 PR，不用广播代替 ownership ledger。

## TASK-2026-09-13-ORCA-PEER-COMMS — 受限同 Run Worker/Reviewer 协作

- 状态：`BLOCKED`；阻塞于：`ORCA-CROSS-PM-HANDOFF`；优先级：`P1`（作为 P1 通信 E2E 的必要前置）；Owner：未领取。
- 目标：允许同 Run 内的只读事实请求、blocker、具名依赖就绪通知和 review 证据引用；默认由 PM 中转，只有身份和审计归属可证明时才评估 direct-peer。
- 禁止：通过 peer 消息修改任务范围、owner、allowed paths、安装/Git 权限、完成 verdict 或资源清理决策；禁止自由群聊和无业务价值广播。
- 解锁条件：Cross-PM Handoff 合并后，先复用其身份、correlation、幂等和失效合同，再冻结本任务 allowed paths 与验证矩阵。

## TASK-2026-09-13-ORCA-COMMS-E2E — 跨 Session 通信真实验收矩阵

- 状态：`BLOCKED`；阻塞于：`ORCA-CROSS-PM-HANDOFF`、`ORCA-PEER-COMMS`；优先级：`P1`；类型：`reusable_verification`。
- 目标：分别证明 `durably_enqueued → delivered_visible → consumed → replied → action_started → business_completed`，并覆盖重启、timeout、Delivery 重放、consumer fencing、handle/runtime 替换和资源结算。
- 验收：离线 fake CLI 故障注入与至少一个真实 Orca 多 session 场景；只有真实启动受支持 Agent 并观察 `worker_done → Delivery → PM 验收 → settlement → ack`，才能标记对应 backend E2E 已验证。
- 非目标：不把 shell session 消息测试扩大为 provider 全生命周期结论。

## TASK-2026-09-20-HERMES-BASH-VERSION-GATE — 入口 Bash 版本诊断

- 状态：`READY`；优先级：`P2`；类型：`diagnostics`；Owner：未领取。
- 已关闭前因：v2.27.4 已修复中文全角括号邻接变量导致的 `set -u` 崩溃；该问题在 Bash 5.3.3 同样复现，不能归因于 macOS Bash 3.2。
- 目标：对确实使用 Bash 4+ 语法/能力的生产入口增加统一、早期、可操作的版本诊断，明确 macOS 默认 Bash 3.2 的升级路径；不把普通语法错误、环境缺失或 runtime 失败误报成版本问题。
- 允许范围：先盘点实际入口与最低版本；保留 `pm-monitor.sh`、`check-dependencies.sh` 和 `references/02-runtime-dependencies.md` 已有诊断，只给遗漏的真实 Bash 4+ 生产入口补统一机器码与安装提示；不得批量改写全部脚本 shebang。
- 验收：Bash 3.2 fixture/替身得到稳定机器码与安装提示；受支持版本继续原行为；诊断发生在 worktree/provider/terminal/Orca mutation 前；完整维护矩阵通过。
- 非目标：不处理 Claude 首次 trust/MCP/import 交互，不改变 permission mode，不处理 GitHub merge 失败恢复。

## TASK-2026-09-20-HERMES-FIRST-RUN-AUTH-DESIGN — 首次交互的安全接管合同

- 状态：`PARKED`；原因码：`NEEDS_SAFE_DESIGN`；优先级：`P2`；Owner：未领取。
- 问题：Claude CLI 首次 trust、MCP/import 或相似交互可能阻塞无人值守 Worker；现有证据不足以安全自动回答。
- 解锁条件：先提交设计候选，列出每类真实交互的可识别证据、显式用户授权、隔离配置目录、超时/人工接管和清理合同，并给出零真实凭证的 fixture。
- 禁止方案：默认 `--dangerously-skip-permissions`、预写用户全局 trust、修改真实凭证、按模糊 pane 文本自动按键，或把首次交互成功扩大为 provider 生命周期已验证。

## TASK-2026-09-20-HERMES-GITHUB-MERGE-RECOVERY — GitHub 失败恢复合同

- 状态：`PARKED`；原因码：`NEEDS_SAFE_DESIGN`；优先级：`P2`；Owner：未领取。
- 问题：merge API 的 403/404/TLS/回执丢失可能分别代表权限、路径、网络或结果不确定；当前不能用同一 fallback 处理。
- 解锁条件：基于 `git-workflow` 冻结错误分类、PR diff/checks/review 证据、远端状态复验、幂等恢复和结果不确定状态；每类必须有零 mutation 反例与已发生 mutation 的 reconciliation 用例。
- 禁止方案：把 raw push main 设为静默默认 fallback、在 merge 结果未知时重复 mutation，或绕过分支保护和用户既定的 PR-first 顺序。

## TASK-2026-09-16-HERMES-PM-REVIEW-BATCH2 — 第二批纪律观察

- 状态：`OBSERVE`；优先级：`P2`；可计数证据：`0/10`。
- 规则：累计至少 10 条带 PR、提交或事件记录指针且按共同根因去重的证据后，再决定是否进入正文或脚本；在此之前不逐点 patch。
- 既有五个主题（stale base、派发后监测、宿主 subagent 边界、PM 收口例外、GitHub 通道降级）因任务源中没有可复查指针，仅作为线索保留，不计入阈值。任何新增观察必须附不可变证据和它与现有任务不重复的理由。

## TASK-2026-09-13-ZCODE-RUNTIME-ADAPTER — ZCode 真实宿主接入

- 状态：`PARKED`；原因：独立 ZCode owner/会话；优先级：`P1`。
- 已完成基础：PR #147 已合并，driver safety 的 27 个 Shell 断言和 59 个 Python 断言构成安全底座。
- 剩余：真实 CLI 配置入口、RuntimeAdapter、模型/套餐读回、双实例隔离和真实 provider 生命周期。旧卡中“PR #147 仍为 draft/未合并”的状态已作废。
- 恢复条件：用户或既有 ZCode owner 明确恢复；从最新 `origin/main` 新建候选，不读取或改写其他会话 Worktree，不把 stub 测试冒充真实 provider 验证。

## TASK-2026-09-05-ZCODE-QUOTA-PHASE2 — ZCode 额度消费链第二期

- 状态：`PARKED`；恢复要求：`REBASE_REQUIRED`；优先级：`P2`；原因：旧候选基于 v2.24.0，且曾发生未授权 Orca Setup 安装。
- 已解除前置：PR #151 已把 Orca Setup 固定为 `--setup skip`，但不使旧候选自动有效。
- 恢复条件：独立 ZCode owner 基于最新 `origin/main` 重建合同，重新确认个人 Coding Plan 5h 观测的身份边界、离线 fixture 与允许文件；真实请求、套餐切换、安装、远控和自动用卡仍需单独授权。

## TASK-2026-09-19-INSTRUCTION-STABILITY-CONTRACT — 建立机器可读约束追踪

- 状态：`PARKED`；优先级：`P2`；类型：`quality-infrastructure`。
- 问题：当前 `skill-lint instruction_stability_gate.py assess` 因缺少 `config/instruction-stability-contract.json` 只能给出 `INSTRUCTION_STABILITY_NOT_VERIFIED`；这不等于已发现具体业务错误。
- 恢复条件：先选择少量真正 hard 的跨会话/权限/完成约束，为每条建立稳定 ID、active checker、正确 artifact stage、最小违规反例和合法近似正例；正式稳定性声明还需要候选外 evaluator-signed baseline/held-out 与至少三轮真实产物。
- 非目标：不为消除扫描告警而给全部自然语言机械加锚点，不用静态 grep 冒充 runtime/state 验证。

## 已完成

| 任务 | 状态 | 不可变证据 |
|---|---|---|
| tracked 文件删除权限 | `COMPLETE` | PR #180；实现 commit `957d545700c4c23499b946bdf1f60155a4e95198`；独立 adversarial review `APPROVE`；两套 Bash 门禁各 170/170，security audit 0 critical / 0 high；真实 online lifecycle 仍为 `NOT_VERIFIED` |
| WorkerList 精确分页清理 | `COMPLETE` | PR #178；实现 commit `83488cdddc6606e9b772007452420cc1dd81734e`；独立 review `APPROVE`；维护矩阵 143 命令通过，Bash 5.3 / 3.2 专项各 211/211；真实 online lifecycle 仍为 `NOT_VERIFIED` |
| Completion Authority 收口 | `COMPLETE` | PR #145，merge `c7501e99` |
| ZCode driver safety 基础 | `COMPLETE` | PR #147，merge `f763d3dc`；RuntimeAdapter 另卡保留 |
| Orca Setup 安装策略 | `COMPLETE` | PR #151，merge `b368d62d` |
| Orca 通信合同 | `COMPLETE` | PR #153，merge `49f55385` |
| Worker ask/reply | `COMPLETE` | PR #154，merge `9fec934c` |
| Hermes PM 宿主识别 | `COMPLETE` | PR #155，merge `ffb47a8a` |
| Hermes 全 backend 授权 | `COMPLETE` | PR #156，merge `6645c0e8` |
| base-ref 引用合同 | `COMPLETE` | PR #165 / #173，merge `a2df4a5f` / `41072b9e` |
| `NON-ZCODE-CLOSEOUT` | `COMPLETE` | 其中曾停放的 PR #145 已于后续修复后合并 |
| `EXISTING-BRANCH-RECONCILE` | `COMPLETE` | PR #145/#147 均已合并；旧本地候选不得继续作为活动分支 |

## Agent 接手模板

领取任务时在 PR 正文或任务卡更新中填写：

```text
task_id:
owner/session:
status: READY -> IN_PROGRESS
branch_lifecycle: ephemeral-worker
branch/worktree:
integration_base_ref: origin/main
immutable_start_sha:
allowed_paths:
forbidden_paths:
verification_commands:
external_side_effects_authorized:
evidence_boundary:
blocker_and_recovery:
```

交付时补充 immutable head、PR URL、review verdict、真实测试结果、仍为 `NOT_VERIFIED` 的层、资源终态，并把任务改为 `COMPLETE`、`PARKED` 或 `RESTART_REQUIRED`。不要仅写“已完成”或保留失效 Worktree 路径。
