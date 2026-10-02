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

## TASK-2026-09-28-ORCA-SETTLEMENT-READBACK — 对齐真实 Orca 回读与外部终端结算

- 状态：`READY`；优先级：`P1`；类型：`runtime-compatibility`；Owner：未领取。来源：Eval Harness 的 P014 主线接入检查；这是该任务短生命周期验证的直接前置，不变更通信波次排序。
- 已复现事实：现行 `scripts/runtime_settlement.py` SHA-256 `6ca9c93e3394f0013a6bae627eba3d5573de19a8e4299d6daf39dae8d7fab08d` 对已保全真实 `worker-show` 回执报 `IDENTITY_MISMATCH: dispatch.run_id`；原始响应为 `runId` / `processIncarnation` / `runtimeEpoch` 等 camelCase。另一个独立资源谓词检查中，真实 `exited + exactWorker`、无 residual 的 `external/not_requested` 终端仍不能结算，因为当前规则只接受 Orca-owned `released`。
- 私有证据入口：由 P014 PM 保管的 `eval-harness/evals/ehcg-p014-integration-260928/`。原始退出响应完整哈希 `f79199c81126509135a22cf556086ad72589be3f3d384d857ee210c4aa06ffe6`；不向公开仓复制真实工作树、任务身份、capability 或课程数据。当前复现是历史原件只读重放，不是新 runtime 观察，不补签旧 attempt。
- 目标：让真实新旧 Orca 响应形状被严格消费，并按实际 owner 证明外部终端已关闭且完成结算；保留 `released` 与 `external closed/accounted` 的区别，不改写上游原始状态、不按 missing/失联推断退出。
- 允许范围：本 Skill 的 `scripts/runtime_settlement.py`、必要的 `scripts/provider-lease.py` 结算消费者、对应 runtime/provider 测试和短脱敏 fixtures、`references/23-runtime-settlement.md` 及随行版本文档；实现前现查基线并冻结确切文件。禁止改历史证据、私有 provider 配置、通用权限策略、用户全局 settings 或其他 Skill。
- 可观察验收：真实结构最小脱敏回放可被读取；snake_case/camelCase 双字段出现时必须同值，矛盾、缺项或错绑 Run/Task/Dispatch/runtime/incarnation/terminal 均拒绝。外部终端的正向退出必须与精确 owner、关闭后态、无残留、lease 与 Delivery 证据组合；仅 retained、terminal missing、退出自报或重复旧回执不得完成结算。旧 owned-release、terminal-loss、lease/ack 顺序及递归哈希回归保持。
- 执行与停止：先用私有原件只读复现，再在隔离短分支实现和独立复验；代码通过后才允许一次新鲜 MiniMax 短 live，经 MAO/Orca 且在首个业务文件前冻结 prepare。首个确定性阻塞即保全，不自动追加长课或重复 claim。P014 本地代码接入不等于本卡完成，本卡也不等于课程质量通过。
## TASK-2026-09-29-REMOTE-NODE-M0-E2E — 远程节点派发真机端到端验收

- 状态：`READY`；优先级：`P1`；类型：`verification`；Owner：待领取；来源：DEC-2026-09-29-REMOTE-NODE-DISPATCH（v2.30.0 代码已合，mock 全绿，真机链路未测）。
- 前置：v2.30.0 已进 origin/main；节点侧 `git pull origin main` 使副本版本门放行；节点 ssh 免密 + rsync + gh 可用。
- 目标：在真实节点跑通 checklist：probe ok 全字段 → 容量拒绝真机复现（临时调低 load_threshold → rc=4）→ 不可达 rc=65 → 基线门 rc=3（PM 未 push 时）→ receipt 生成/consume/重放拒/过期拒 → ssh 直调节点 spawn-worker.sh 无 receipt 仍 fail-closed → 完整 E2E（spawn-worker-remote spawn → 节点起真实 claude-code worker 读节点自己的 key、METADATA remote_dispatch.key_source_node 留痕、node- 前缀分支 push + PR、PM gh 可见、PR-fingerprint 验收合并、status 拿到 STATUS 演进、cleanup 后节点 lease/worktree/terminal 清干净）→ 降级演练（节点断开 → 65 → 回落本机路径人工走通）。
- 允许范围：本 Skill references/25 的验收记录、personal config（gitignored）节点参数微调、临时 receipt/probe 参数。禁止：为过门禁改弱 policy。
- 完成标准：checklist 逐项记录证据（命令 + 输出摘要）；不通过项登记为独立卡。
- 结案证据（2026-09-29 深夜，v2.30.4）：**派发管道全链真机验证通过**——probe 全门（ok/容量4/不可达65/基线3/版本门）；receipt 签发→Air 消费→重放拒绝；fail-closed 不变量；两次完整 spawn（Air 本机 lease acquire/finalize + ORCA worktree `~/orca/workspaces/legal-skills/` + `--trust-worktree` 预置生效 + worker 以借用 key 真实运行并修改 README）；PM 监督面（status 软账回写 + `orca terminal read --environment Air` 实读 + 双机 ORCA 终端列表同步）；失败恢复两轮全净（terminal close → lease release `--orca-cli` 显式 → worktree/branch/软账清零）。
- **未完成腿：worker 端到端交付 PR**。两次失败根因：①untrusted worktree（已由 v2.30.4 `--trust-worktree` 解决）；②worker 任务设计与 provider 稳定性——shell 白名单不含 `echo >>` 追加导致 worker 用多步 Edit 绕行，且 GLM（借用 key）当晚限流窗口直接终止会话（无 result 记录）。跟进要求：worker prompt 改用 Edit 工具而非 shell 追加；provider 稳定窗口重试。本腿转记到下方 AUTODISCOVER/调度 epic 前置，不单独阻塞 M0 结案。

## TASK-2026-09-29-REMOTE-NODE-PROMPT-DELIVERY — 远程 worker 任务投递与终端可见性

- 状态：`COMPLETE`（v2.30.5 交付）；优先级：`P1`；类型：`fix`；来源：用户 2026-09-29 观察"派发远程 worker 后对应终端没有真实推进"。
- 根因：v2.30.0-2.30.4 E2E 用 `claude -p` 内嵌任务——`-p` 模式缓冲全部输出到进程结束，终端只见 preamble；worker 实际在干活（transcript 有完整操作）但双机 Orca UI 均不可见；同时绕开 terminal-managed 的 checkpoint 契约（STATUS.json 无人写）。
- 交付：`spawn --prompt-file`（节点 METADATA 取 terminal_handle + `orca terminal send --environment` 跨机投递 + 失败重试 + 软账 prompt 段）；节点段新增可选 `orca_environment`；任务书规范（Edit 工具 + STATUS 契约）入 references/25。
- 真机验证：`NOT_VERIFIED`（等 provider 稳定窗口按新流程重跑完整 E2E 交付腿，与 SMART-SCHEDULING 开局一并做）。

## TASK-2026-09-29-REMOTE-NODE-AUTODISCOVER — ORCA 配对设备自动发现并登记 remote_nodes

- 状态：`READY`；优先级：`P2`；类型：`feature`；来源：用户 2026-09-29——用户说"派发远程 worker"时，检测本机 ORCA 是否配置了远程设备/服务器（`orca environment list` / `orca host list` 即现成清单），有则登记进 personal config `remote_nodes` 供后续直接复用。
- 目标：`spawn-worker-remote.sh discover [--write]`——列出 ORCA 已配对 environment（区分 local/ssh/environment 三类 host），对每个候选探测 ssh 可达性 + bash/git/python3 三道门 + 猜测 remote_root（该设备上本仓库 clone 的常见位置），打印登记建议；`--write` 时把确认项写入 gitignored personal config（占位字段留待用户补阈值），绝不覆盖已有条目。
- 允许范围：spawn-worker-remote.sh 新子命令、remote-node-probe.py 复用、example 文档；不自动 clone、不自动装依赖（那是 provision 的职责且需显式触发）。
- 验收：mock environment list 单测 + 真机对 Air 跑一次 discover 输出正确建议；已存在条目时幂等跳过。

## TASK-2026-09-29-SMART-SCHEDULING — 双账号×双机智能调度层

- 状态：`BLOCKED`（前置：REMOTE-NODE-M0-E2E）；优先级：`P1`；类型：`feature`；来源：用户 2026-09-29 定稿——两 GLM 账号（数据源=用户 fork 的 cat-xierluo/zcode-cli 项目，可读双账号额度 + 5h/周刷新卡；~/bin/zcode-quota 旧脚本已弃用）× 两机器（probe 容量）→ 动态分流：避开账号并发限制、避开单机终端过载、刷新卡临期优先消耗（token 效率最优）。用户已授权该 epic 开发期额度放心派发，且要求本 epic 本身用 worker 并发推进（M0 远程派发的首战）。
- 目标：在 spawn 决策前增加调度层——输入任务流，状态=账号侧（以 cat-xierluo/zcode-cli fork 的账号/额度/刷新卡读取为准，评估替换或扩展 quota_summary_zcode 生产方/references/21）× 机器侧（remote-node-probe + 本机 mem budget）× 在途（lease + remote-dispatches 软账），输出=backend×provider×机器 的派发建议；刷新卡临期（5h 窗口）优先吃、账号并发各自限流、机器终端数各自限流。
- 允许范围：route_suggest.py/quota_preflight.py 扩展、新调度脚本、personal config schema 演进、references 新页；不得绕过现有门禁。
- 验收：设计卡先行（数据源矩阵 + 调度判据 + 降级矩阵）；实现后 mock 调度单测 + 真机双账号双机实测各一轮。

## TASK-2026-09-29-DROP-CODEBUDDY-QODERWORK — 下线 CodeBuddy 与 QoderWork backend

- 状态：`READY`；优先级：`P2`；类型：`removal`；来源：用户 2026-09-29 指示「QoderWork 这部分不需要了，包括 CodeBuddy，直接通过 PR 删掉」。
- 目标：独立 PR 从 origin/main 删除两个 backend 全链：harness-backend-policy.json hosts 与候选签名策略位、spawn-worker.sh backend case、render-runtime-profile.sh 分支、qoderclicn-interactive-spawn.sh、config/codebuddy-auth-first-run.sh、references/07/08、example 配置段、SKILL.md 提及、相关测试同步、CHANGELOG。保持 receipt/远程派发等 v2.30.0 新能力不受影响。
- 注意：与 v2.30.0 同文件（policy/spawn），必须在 v2.30.0 PR 合并后基于新 main 开分支，避免冲突。

## TASK-2026-09-24-CLAUDE-AUTO-SHELL — 恢复 Claude Code 原生 auto 的普通命令权限

- 状态：`COMPLETE`；优先级：`P1`；类型：`security-policy/usability`；Owner：Codex `/root`；来源：用户反馈 Claude Code auto Worker 的定向 unittest 被编排层 `SHELL_COMMAND_NOT_ALLOWLISTED` 拦截。
- 候选合同：分支 `fix/claude-auto-worker-shell`；Worktree `mao-claude-auto-shell/legal-skills`；integration base `origin/main`；immutable start `f36f7c0cc28e0bbafac08e90f995b6391390d85d`。
- 目标：仅对显式 auto 且 hook 生效的 Claude Code Worker，让普通 Bash 由原生 auto/settings 决定；保留安装、Orca 协议、tracked 删除和受保护 Git 操作的编排边界。其他 backend 与非 auto 模式保持精确白名单。
- 允许范围：本 Skill 的 `dependency-install-guard.py`、spawn/metadata/provider 包装、定向测试、`SKILL.md`、worker prompt、运行时参考、`DECISIONS.md`、`CHANGELOG.md`、`TASKS.md`，以及根 README 对本 Skill 的版本索引。
- 验收：原报错命令在 Claude auto 策略下不再由 hook 拒绝；安装、强推、主干 push、`gh pr merge`、tracked 删除与其他 backend 拒绝仍有效；spawn snapshot/METADATA/receipt 策略一致；运行定向门禁与 Skill 审查。真实 Claude auto 分类器是否最终批准该命令须在线实测，未测标 `NOT_VERIFIED`。
- 交付记录：PR #192；review 发现并修复无关文案与受保护命令解析缺口；GitHub `harness-regression` 和 `runtime-settlement` 检查均通过。
- 本地证据（2026-09-24）：`test-dependency-install-guard.sh` 190/190；`test-spawn-worker-metadata.sh` 31/31；`test_worker_delivery_prompt.py` 9/9；provider 路由回归 29/29；Python 编译与 Bash 语法通过；`git diff --check` 通过；skill-lint Harness Failure Audit 0 finding，Security Scan 0 critical / 0 high（其他命中主要为既有测试 fixture 与受控脚本能力）。真实 Claude Code auto 分类器对该命令的最终决策、真实 Orca/provider 生命周期为 `NOT_VERIFIED`。审查时移除无关的 subagent 通道选择文案，并修复 auto 门禁对重定向、赋值前缀和复合语法的误放行。候选分支独立于原工作树；原工作树其他 Skill 的既存修改未纳入本候选。

独立维护池另有 `HERMES-BASH-VERSION-GATE` 可领取；它只增加入口版本诊断，不得顺带处理首次 trust/MCP 交互或 GitHub merge 恢复。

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

## TASK-2026-10-02-REFERENCE-CONTENT-AUDIT — 参考文档职责与膨胀治理

> 提交范围说明：本卡记录本机当前开发基线上的文档验收。此次独立提交只包含五份大文档、读取地图与本卡/决策/变更说明；其他后续功能和指南尚未随本次提交集成，不能把该检查点当作完整可发布版本。版本号与README发布动态留待功能基线一并提交。

- 状态：`IN_PROGRESS`（全量审计、首批归属修正及R1大文件整理完成；R2剩余/R3/R4继续按下列队列管理）；Owner：本聊天Codex PM。来源：真人指出reference膨胀、名称迁移规划应归TASKS，要求整体检查。
- 范围：本Skill references全部Markdown、SKILL读取地图、对应原TASK及文档变更记录；只做文档归属修正、逐项审计与后续任务登记，不改脚本/配置/派发权限，不实施名称迁移，不接管其他会话运行资源。
- 基线：审计起点38份、550754字节（首次读取，约538KiB）；备份时并行文档增加501字节至551255字节；08与10合计136606字节，占24.8%；06/08/09/10合计193295字节，占35.1%。最大08为858行、10为791行，06为796行。编号不是数量上限（存在00与两份24），不以重编号掩盖内容成本。
- 判定：references仅承载按场景读取的可复用操作、数据格式、接口合同与当前能力边界；任务计划/排期/待实现项/逐轮验收/测试数字/冻结SHA归原TASK；真实取舍归DECISIONS，发布变化归CHANGELOG，原始日志/现场快照归本地archive。实验接口已有脚本与消费方式时可留短指南，实验计划和历史结果不能混入。
- 清单：①全38份职责/尺寸/重叠审计；②36计划完整移回原迁移卡；③16/21待办与26/28验收历史移回原卡并留最小能力边界；④修正10旧backend声明；⑤链接/旧引用/迁移内容完整性/范围检查；⑥登记剩余合并与历史收敛单元。
- 并行保护：其他会话WORKER-RESOURCE-CLOSEOUT卡正在维护14/23及拟新增37；本轮不编辑14/23、不抢版本号或root README，新增文件需该owner自行遵守同一文档职责。38为开始快照，不宣称目录未来数量已冻结。
- 验收：明确每份文档保留/收敛/合并/移出的依据；36不存在于运行参考地图，原计划步骤/验收/回滚完整保留；当前必需指南和能力限制不丢、引用可达；不以纯文档检查声称backend功能、长期自治或整Skill稳定性通过。
- 本机证据：gitignored archive/20261002_reference_audit 保存修改前快照、全量尺寸/SHA、迁移清单与检查结果；其内容不加入公开包。

### 全量职责审计（38份起点快照）

| 文件 | 原行数 / KiB | 处理结论 |
|---|---:|---|
| `00-fast-dispatch-runbook.md` | 77 / 4.3 | 保留：标准派发短配方 |
| `01-model-selection-matrix.md` | 321 / 16.5 | 保留：任务与模式路由；与17重复画像后续收敛 |
| `02-runtime-dependencies.md` | 123 / 11.3 | 保留：依赖与验证命令合同 |
| `03-checkpoint-files.md` | 79 / 5.7 | 保留：checkpoint数据格式 |
| `04-sentinel-design.md` | 169 / 8.8 | 收敛：运行/排障留下，设计取舍归DECISIONS |
| `05-legal-domain-patterns.md` | 231 / 12.8 | 保留：法律场景按需示例，不作为默认加载 |
| `06-agent-cli-reference.md` | 796 / 36.2 | 收敛：多backend总册与08/09/26/27重复；仅留总览并路由专页 |
| `07-qoderwork-cli-worker.md` | 5 / 0.6 | 保留短兼容指路：已移除backend，不恢复支持 |
| `08-codebuddy-cli-worker.md` | 858 / 64.2 | 优先收敛：858行研究/事故/MCP/captcha混杂；提炼当前CodeBuddy配方，其余归原任务/证据 |
| `09-zcode-cli-worker.md` | 322 / 19.1 | 优先收敛：旧bundle/headless/无独立CLI研究与当前28/30冲突；历史归原任务，保留legacy adapter边界 |
| `10-parallel-lessons.md` | 791 / 69.2 | 优先收敛：791行项目事故与通用工具知识混杂；本轮纠正旧backend说明，后续只留适用排障索引 |
| `11-agent-teams-troubleshooting.md` | 78 / 3.9 | 保留：Agent Teams排障 |
| `12-issue-grouping.md` | 180 / 10.5 | 保留：Issue拆分判断；具名项目实测改为短匿名示例 |
| `13-orca-cli-worker.md` | 281 / 26.1 | 保留：Orca worker合同；与14保持worker/PM责任边界 |
| `14-pm-orchestrate.md` | 241 / 28.4 | 保留：PM操作；当前并行owner维护，本轮不写 |
| `15-wave-autopilot.md` | 135 / 17.6 | 收敛：保持波次推进SOP，与16/33用路由避免重复 |
| `16-autopilot-durability.md` | 295 / 18.5 | 已移出实施任务：留下持久控制器合同，Task063–068归TASKS |
| `17-model-capability-profile.md` | 66 / 7.9 | 合并候选：画像与01主题重叠；无来源/过期模型判断先剔除，不能机械保留为当前推荐 |
| `18-dispatch-acceptance-contracts.md` | 124 / 7.3 | 保留：派发/验收协议 |
| `19-maintainer-validation.md` | 115 / 11.5 | 保留：维护者验证矩阵，日常派发不读 |
| `20-orca-rate-limit-recovery.md` | 85 / 6.2 | 保留：限流恢复接口 |
| `21-zcode-quota-producer.md` | 75 / 4.9 | 已移出第二期待办：留下quota producer合同与能力限制 |
| `22-mem-budget-lane.md` | 90 / 8.4 | 保留：memory准入合同；资源工程仍在途，本轮不改 |
| `23-runtime-settlement.md` | 86 / 7.2 | 收敛候选：逐轮测试数字/SHA归原验收任务；并行closeout owner当前维护，本轮不写 |
| `24-sub2api-quota-producer.md` | 95 / 8.0 | 保留：sub2api quota producer与数据合同 |
| `24-zcode-driver-safety.md` | 143 / 7.9 | 保留：legacy driver安全合同；不能冒充原生CLI默认方案 |
| `25-remote-node-dispatch.md` | 118 / 11.1 | 收敛候选：M1/M2分期归原TASK，保留当前SSH/receipt接口 |
| `26-optional-cli-backends.md` | 77 / 10.6 | 已移出两段验收历史：保留按需backend选择/启动与实际能力边界 |
| `27-qwenwork-cli-worker.md` | 30 / 2.6 | 合并候选：30行QwenWork说明可归26对应节，先核所有调用方 |
| `28-zcode-cli-bigmodel-coding-plan.md` | 104 / 10.9 | 已移出探针/tmux/原生增量历史：保留模型/认证操作与当前接口 |
| `29-local-account-routing-skill.md` | 35 / 3.5 | 保留：公私账号Skill调用边界，不能复制私人路由规则 |
| `30-zcode-native-orca.md` | 86 / 8.7 | 保留：原生ZCode/Orca启动；历史验收细节进一步回原卡 |
| `31-borrowed-existing-worktree.md` | 51 / 5.8 | 保留：借用worktree合同 |
| `32-dispatch-profiles.md` | 57 / 5.3 | 保留：真实dispatch profile入口与回执 |
| `33-pm-continuation-readiness.md` | 59 / 5.7 | 保留：continuous准备门；15/16指向此处，不重复机制 |
| `34-zcode-desktop-remote.md` | 125 / 16.0 | 收敛：GUI人工/浏览器操作合同保留，dated验收与研究移回GUI原卡 |
| `35-zcode-browser-automation.md` | 117 / 13.4 | 收敛：GUI脚本消费合同保留，待实现Orca方案与逐轮结果归原卡 |
| `36-skill-name-migration-plan.md` | 183 / 21.5 | 已完整移入原迁移TASK，删除运行参考与读取地图项 |

### 剩余收敛单元（沿本卡推进，不新增reference）

- R1 `COMPLETE`（2026-10-02，06/08/09/24/10已接回，证据见本卡实施验收）：08/09/10先做逐段现行/历史分类，核当前renderer/policy/adapter实际合同；保留正反例与历史来源，将项目事故原件归本地archive、结论写原TASK/DECISIONS，运行页只留当前调用与排障。主入口不得再用06—11范围暗示都可派发；验收是当前无QoderWork/OpenCode许可、无headless替代原生长程ZCode，不以机械行数上限删合同。
- R2 `PARTIAL`（06单一权威与路由已完成；01/17、26/27及07退役保持待办）：06与26/27、01与17分别确定单一权威；合并前枚举仓内/安装侧调用与锚点，更新路由并核删除对象无在途读者。07兼容说明只在无旧调用证据后退役，重复24编号不为形式整齐重命名。
- R3 `READY`：04的设计理由、25分期、30/34/35历史验收与待实现计划转原任务/决策；保留已有实验脚本的合法消费步骤和未验限制。14/23由资源收口原owner完成后再接，37新操作合同需另核，不把文件数量增长直接判为违规。
- R4 `READY`：15/16/33统一波次执行、持久控制面与continuous准备检查的读取路由；只在调用/格式/行为确实重复时合并，不将独立安全合同合为一份大百科。
- 后续单元只允许具名文件域与原文备份后修改；参考页新增条件为“现有页无法承载的独立可复用接口/操作”，必须给读取时机与权威归属。任务进展、调研下一步、测试数字和一次性计划默认写原TASK；refs数量/大小与重复内容随每次维护检查，不以新编号代表工作完成。
- 审查级别：文档职责/静态语义审计；未运行动态Harness/新上下文Agent/模型任务，整Skill运行行为与稳定性均NOT_VERIFIED。

- 本轮实测收口：完整移出36；七段迁移正文逐段SHA验证、归属原Task父标题校验通过，ref16原实施任务正文与快照一致；新增断链0、单换行与scoped git diff --check通过。旧38份集合净减少34263字节（约33.5KiB），同时另一owner新增37资源回收操作合同，因此当前实际仍38份/526409字节；不能把并行新增算作本轮删除未生效。运行脚本/配置与名称/安装链接未改，未运行模型或整维护矩阵。

### 大文件拆分方案（设计基线；下方实施验收已完成）

真人追加要求看大文件如何拆；本轮细化原R1/R2，不新建reference或另一套任务源。以现有页面合并与精简为主，接口和权限权威不随拆文档变化。下列行数是编辑目标区间，不是删合同的硬上限；行号为本次2.36.5源码快照定位，实施时按标题与文件SHA复核。

| 原文件 | 当前规模 | 收敛后职责/目标 | 新增文件 |
|---|---:|---|---|
| `06-agent-cli-reference.md` | 796行 / 36.2KiB | Claude/Codex常用参数与renderer消费、其他受支持入口的短路由；约160–220行 | 0 |
| `08-codebuddy-cli-worker.md` | 858行 / 64.2KiB | CodeBuddy唯一操作页：检测/启动/模型/权限/会话/排障；约140–220行 | 0 |
| `09-zcode-cli-worker.md` | 322行 / 19.1KiB | legacy入口的短兼容指路，实质driver合同并入现有24；约15–30行，旧调用退役后可移除 | 0 |
| `10-parallel-lessons.md` | 791行 / 69.2KiB | 症状→最小观测→合法动作→当前权威页的排障索引；约80–140行 | 0 |

四文件目前2767行/约188.8KiB，期望收敛为约395–610行的索引及运行资料，加上现有目标页确需保留的独有合同；不能只报源页缩短而隐瞒目标页变大。目标是总有效内容减重、重复定义归零，不追求机械文件数或行数。无需为Claude/Codex/每次事故各添一个文件。

#### 06：从全CLI百科改成主力速查与backend索引

- §0（11–31行）去掉个人本机安装/版本/默认model快照，只保留当前policy允许的worker入口及读取路由；机械hosts与日常/explicit-only选择仍由policy和SKILL管，不在06维护另一份白名单。Hermes是现有PM host，不据本页推断可派Hermes worker。
- §1 Claude（32–129）与§2 Codex（130–230）只留本Skill实际消费的模型、权限、cwd、resume、输出与renderer参数；一份renderer配方配完整参数说明，Orca/spawn门与生命周期分别链接13/14/32，不复写tmux/worktree创建模板。历史Spark版本、个人launcher实测和额度池记录归原TASK；当前launcher重复flag边界可留一句并指脚本/原卡。
- §5A CodeBuddy（477–554）改成指向08，不再维护第二模型表、命令表或权限默认值；§7 QoderWork（629–694）去可执行配方，仅保留已移除和独立Qoder/QwenWork不得混认的路由，指26/27与短兼容07。
- §3 OpenCode、§4 Hermes worker、§5 Kimi、§6 Gemini、§8 Rudder仅为历史CLI研究，不是当前可派worker；原文归gitignored档案，确有未完成接入任务时才把输入/结论写该原TASK。其PM能力或其他Skill用途不在本次被删除或禁用，只不放进本Skill的worker操作手册。
- §9跨CLI矩阵与模板、§10选用建议同01/26/SKILL重复；留下backend→指南路由，移除重复命令和失效推荐。不会因文档曾列某CLI而扩policy。

#### 08：CodeBuddy操作和历史研究分离，但不新增大册

- 合并§1/§2/§3/§7/§9中当前必需内容为六段：入口检测→renderer/spawn→模型/provider→任务权限/scope→精确会话接续→异常排查。版本号不冒充当前值；读本机help/已配置入口而非静态个人表。
- §4模型/环境变量与§5MCP只留下本Skill实际消费字段、显式MCP opt-in与身份隔离边界；文生图、HTTP serve/daemon、整套CLI选项和产品介绍移出本Skill运行知识。模型能力推荐归01的单一来源，不在08另写成本/免费判断。
- §2.3–2.6、§10、§11浓缩成“未找到bin/权限等待/未消费输入/跨目录/未commit”五类排障，需核实际身份、原请求和新鲜screen，不保留固定按2、盲补Enter、重发原prompt或重spawn的通用处方。全局删hooks的旧修复只留历史原件，不当默认操作；当前处理不自动修改用户共享配置。
- §12仅保留当前scope/install机制、真实支持边界及安全配置的必要字段；历史PR与原始越界事故归原卡/档案，待实现段落写任务。不能把“作者旧实测”或fork推断当作当前版本hook优先级证明。
- §13 captcha/gov-info-query是项目专项案例，原文归档；必要的“复用项目已有领域工具”原则已在通用任务授权里，删除强制依赖私人sibling skill的普适声明。具体项目材料/实验成本不进入通用backend页。
- 已核静态冲突：页首称batch/-p已移除，§7.1却标推荐，当前renderer的CodeBuddy分支仍生成batch命令；§10.1称renderer不支持bypassPermissions，但当前分支接收PERMISSION_MODE。先原卡明确当前产品意图、受影响测试与未验范围，再写新的唯一配方。拆分不擅自启用/删除batch，也不把静态支持当live任务验收。

#### 09：区分legacy app-server与独立原生CLI

- `zcode` legacy backend仍在当前policy/renderer中；不能因为独立CLI已验就将旧adapter接口或安全限制删除。§3参数、§4 session/setModel、§6 driver启动、§8/§9支持/权限边界中确有独有内容的，合并到现有[driver安全合同](references/24-zcode-driver-safety.md)，标清仅legacy适用；重复readiness/配置隔离/关闭/脱敏规则只留24权威定义。
- 独立CLI的认证/provider/模型选择统一留[28](references/28-zcode-cli-bigmodel-coding-plan.md)，原生Orca派发与接续留[30](references/30-zcode-native-orca.md)，backend×mode选路留[32](references/32-dispatch-profiles.md)。09不再写一份native配方或“官方无独立CLI”总断言，不使用headless替代真人要求的长程交互路径。
- §1/§2旧本机路径与凭证同步实验、§5旧TUI缺件、§10旧事故、§11未合并上游PR/社区客户端研究、版本流水归相应原TASK与档案；共享凭证复制不是默认操作。已被当前driver实际依赖的前置条件须从代码复核后保留，不因历史日期一律删。
- 09暂留短指路是兼容需要：`check-dependencies.sh`的两条诊断仍指09§2，`zcode-worker-driver.py`与renderer注释也指09，24仍指09上游背景。更新这些指路/锚点需纳入具名写域与相应检查；旧launch/完整references目录digest在途时保留原冻结版本，不手改旧回执或强迁原任务。

#### 10：从事故年鉴改成排障导航

- A1–A3官方Teams/inbox/context归[11](references/11-agent-teams-troubleshooting.md)；T1/T2输入未消费可保留两条症状入口；T3权限归各backend，T4历史速度比较归原任务，T5/T6及G9环境/MCP归06/08或现有依赖合同，不复制启动命令。
- G1/G4/G17/G19/G20属于Git、任务编号、测试工具、文档写入规范：引用当前项目规则或已有相应Skill，10不维护通用Git/Node教材，更不以旧lesson授权直接merge feature分支。
- G2/G7/G10/G11/G12/G16/G25/G30/G32/G33/G35/G36/G38/G39/G40保留适用症状与失效信号；实际处理分别指03、13、14、18、20、31、32以及现有恢复脚本。STATUS/idle/accepted不能替代真实消费或settlement；直接重派、改旧身份、盲键盘注入等历史处方不得迁为通用当前规则。
- G3/G6/G13/G14/G18/G21/G22/G23/G41属于拆解、纠偏、模型选择、独审及证据预算；稳定且仍成立的独有一句规则归SKILL/01/12/18，已有则不重复；并发数量以现场预算/policy，不把旧3–4经验写成全平台上限。G24旧“GUI不能做PM”判断需按当前host policy和GUI合同校正，不能只搬标题。
- G5 Warp专例、G8 OpenCode、G15 FaroPDF、G26–G29及两组具名Wave复盘、G31/G34等项目依赖事故：原文归档，项目-specific事实沿原项目/原任务，不填进未来worker必读参考。通用worktree依赖/验证边界只留链接到02/14，避免复制整个案例。
- 保留必要旧锚点兼容索引：`claude-provider-env.sh`和spawn注释仍指T6，`spawn-worker-deps.sh`仍指G28/G31；盘点文档/脚本注释/日志诊断中的全部调用，再决定短锚点跳转或同步更新。不能靠删除文件让关键词搜索归零。

#### 实施顺序与验收

1. 原R1接续冻结四文件、目标页、当前renderer/policy/依赖脚本及全部入链；逐段标记KEEP_CURRENT/MERGE_EXISTING/TASK_RECORD/ARCHIVE_ONLY/CONFLICT，不把整篇事故日志再复制进TASKS。
2. 先收敛06/08的重复与冲突，再迁09到24并修兼容指路，最后收敛10及关联短入口；同一文件域串行，先避开14/23/37当前owner，保留别人未提交改动。每个单元记录真实正文总大小与索引变化。
3. 文档改动检查链接、锚点、标题、当前参数与源代码一致、history/任务归属和敏感字段；若确需改脚本帮助/注释，只纳入该单元的明确范围。发现行为冲突先记录原任务与验证计划，不能以文档整理顺带更改执行策略。
4. 通过五个场景验证读取路由：Claude/Codex正常派发、CodeBuddy权限等待、独立ZCode指定BigModel模型、legacy driver就绪失败、Orca输入accepted但未消费。每例只需命中明确权威页，不能命中旧batch推荐/失效backend/复制认证/重派原任务的历史配方。实际前向执行与功能测试未做则NOT_VERIFIED，不将静态场景推演签为Agent行为实测。
5. 旧内容原文与哈希留本地归档；备份不得命名为嵌套`SKILL.md`导致第二Skill发现。上轮本聊天备份已实际改名为`SKILL.md.snapshot`，原字节保留；不能将忽略Git等同于宿主不扫描。

设计阶段当时仅完成上述静态调用事实核查，未重写正文；其后真人授权顺序实施，结果见下方验收。

- 真人顺序实施授权：本轮沿R1/R2执行06→08→09/24→10，状态`IN_PROGRESS`（文档收敛）。唯一writer为本聊天PM；范围为上述5个reference、SKILL读取地图及本Skill任务/决策/变更记录、README版本动态。先隔离候选后逐文件CAS接回；脚本/配置/权限/backend和业务worker行为不改，不做名称迁移。所有历史原文与SHA保存在archive/20261002_reference_cleanup，备份后缀.snapshot避免独立Skill发现。校验重点是独有当前合同、旧诊断指路、五场景路由与无模型请求的renderer参数消费；不以缩短行数代替功能保留。


### 大文件整理实施验收（2026-10-02，v2.36.6）

- 顺序清单：06常用参数与backend路由 → 08 CodeBuddy操作 → 09兼容入口/24 driver接口 → 10症状排障索引 → 读取地图、引用与参数核验，均完成；脚本/配置/权限/backend/名称与安装链接未修改。已安装Codex入口解析到当前源目录，无需再复制一套。
- 规模：06为796→114行、08为858→87行、09为322→25行、10为791→73行；24为143→168行。合计2910→467行、201560→34811字节，净减166749字节（82.7%），包含24合入增量，references数量本轮增量0。
- 内容去向：06仅维护Claude/Codex当前参数，其余backend路由08/26–30/34–35；08保留检测、两模式、权限/MCP/范围、观察及收口；09独有的create/setModel/read、stdin控制与参数合入24，09保留旧诊断§2/§6；10保留症状入口与T6/G28/G31旧指路，恢复/结算权威仍在13/14/18/20/23/33/37。旧价格/型号表、产品百科、具名项目事故和过时处方归原文快照，不扩写成新的运行参考或另一任务队列。
- 纠正事实：CodeBuddy renderer仍有batch与显式bypassPermissions；legacy默认命令未补settings先报64，官方0.16.5显式settings拒绝才走68；独立ZCode仍走原生CLI/Orca。仅改说明，不借文档整理改执行策略；实际源码中尚存的旧诊断通过09兼容页承接。
- 验证：现有test-render-runtime-profile.sh输出SUMMARY pass=86 fail=0；9项无模型参数/帮助检查通过；77个本地Markdown链接可达；仓内活跃文档未检出这五文件的精确#锚点入链。五场景（Claude/Codex、CodeBuddy权限、BigModel选择、legacy失败、accepted未消费）静态路由通过。Codex首轮测试断言误要求重复权限flag，已按既有launcher去重合同纠正并新增显式窄权限反例，首轮原件保留；没有改实现迎合测试。
- 证据：archive/20261002_reference_cleanup下before/*.snapshot、baseline.json、candidate/、renderer-suite.log、parameter-checks-first.json、parameter-checks.json、validation.json；五源文件CAS核对后接回。SKILL备份只用.snapshot，不产生重复Skill入口；原文SHA与逐文件尺寸在validation.json。脚本/配置与冻结基线SHA全部一致。
- skill-lint限定结论：局部文档结构、渐进读取、单一权威与源代码一致性审查通过；新上下文Agent前向执行、完整模型请求、全部backend长期运行均`NOT_VERIFIED`，不以文档精简签全Skill功能验收。未重新派发业务worker，未触碰14/23/37另一owner文件域。
- 剩余：R2的01/17及26/27、R3历史归属、R4持久控制面路由仍待其具名范围核对后推进；本轮五份大文件优化完成，不追认整个治理队列完成。
