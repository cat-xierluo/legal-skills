# 决策记录

## DEC-2026-09-24-EXACT-SHELL-FIRST-DENIAL-STOP — 首拒即停止，质量由 PM 独立审计

- 日期：2026-09-24
- 状态：已采纳；2026-09-24 单次 live MiniMax 首拒 smoke 已验证 Claude hook 停机，Orca 原子失败结算仍为独立未完成项
- 背景：course-generator Round 36 r13 的 hook 拦截六次未授权 Shell，但 Claude Worker 继续生成课程并自报零拒绝。单次 `permissionDecision:deny` 只拒绝工具，不能保证会话停机。
- 决策：仅对 Claude Code `exact_only` 增加首拒不可覆盖回执与 PreToolUse 顶层 `continue:false`；全工具 matcher 防止拒绝后改用其他工具续跑。回执绑定 PM authority/completion 哈希与 Run/Task/Dispatch/terminal，命令仅记 SHA-256。PM 从哈希绑定的原始 transcript 独立计算拒绝次数，任何一拒都取消该运行的质量样本资格。
- 边界：hook 终止 Claude 不等于 Orca Dispatch 已自动失败结算；PM 仍负责 Delivery、terminal 与 retained 资源对账。P011 所要求的 supervisor 原子 fenced/failed 状态以及唯一失败终态上报仍需单独实现和验证，不得用本候选宣称全部关闭。
- 重新评估条件：真实 Orca/Claude 拒绝 canary 不能证明首拒后不再调用业务工具，或回执无法在 supervisor 重启后复验时，回退到 INVALID_RUN 并重做状态机方案，不放宽 allowlist。

## DEC-2026-09-23-WILDCARD-FREE-SUPERVISED-PROBE — 协议自带精确命令必须可无通配编码

- 日期：2026-09-23
- 状态：已采纳
- 背景：Round 36 r7 的 MAO dry-run 在创建 Worker/Dispatch 前失败。v2.27.9 按设计拒绝把含 `*` 的命令编译为 Claude `Bash(...)` rule，但监督协议自身的 Session Context 探针含 jq 正则 `[^/]*` 与 Bash `%/*`，使协议必需命令与权限桥安全约束再次冲突。
- 决策：保持所有 PM/任务提供的含 `*` 命令失败关闭，不引入转义猜测或 wildcard rule；仅将 MAO 自己生成的规范探针改写为无 `*` 的等价单行命令。用 jq 的 `split` 计算授权文件父目录，把已校验的唯一 Session Context 保存为局部 shell 值后检查目录。Task 前缀、authorization snapshot 与 Claude exact rule 继续消费同一字符串。
- 理由：任务命令中的 `*` 可能真的是 glob，也可能只是字面语法，权限桥无法仅凭字符串安全区分；协议自有命令则由 MAO 控制，可以从源头消除 pattern 字符而不扩权。
- 重新评估条件：只有 Claude 提供可证明的字面 glob 转义与版本化匹配语义时，才评估让任务命令携带字面 `*`；此前保持失败关闭。

## DEC-2026-09-23-CLAUDE-EXACT-SHELL-PERMISSION-BRIDGE — 上游权限只镜像冻结的逐字命令

- 日期：2026-09-23
- 状态：已采纳
- 背景：Round 36 r6 已证明 PreToolUse hook 与监督协议核验命令对齐，但 Claude Code `--permission-mode auto` 会先于 hook 审批 Bash；它把已在 authorization snapshot 中逐字允许的 Python 胶囊判为“外部不可验证代码”并拒绝，导致合法命令根本无法到达最终门禁。切换 `bypassPermissions` 会同时绕开不相关工具权限，不能接受。
- 决策：仅在 hook-enabled Claude Code + `exact_only` 下，从同一冻结 snapshot 的 `allowed_shell_commands` 和精确安装授权生成项目本地 `Bash(<exact command>)` allow rules。括号与反斜杠按 Claude rule 语法转义，既有 settings/rules/hooks 原样保留并去重；含 `*` 的候选因会变成 pattern 权限而失败关闭。PreToolUse hook、PM receipt 与进程内 snapshot 继续是最终裁决，权限桥不生成前缀通配、不授予其他工具、不改变其他 backend 或默认策略。
- 理由：宿主上游许可与本 Skill 的最终权限需要一致，但一致不等于移除第二道门禁。由同一快照派生 exact rule 可以消除双源漂移，同时保留 hook 对相似前缀、参数改写、复合包装和高风险能力的独立拒绝。
- 重新评估条件：若 Claude Code 提供可直接导入签名快照、且能证明逐字 Bash 与 hook 顺序的原生 capability，可替换 settings bridge；替换前必须保留 wildcard 失败关闭、既有 settings 合并和双层裁决证据。

## DEC-2026-09-22-SUPERVISED-PROTOCOL-COMMAND-AUTHORITY — 协议强制命令必须与执行授权同源

- 日期：2026-09-22
- 状态：已采纳
- 背景：Round 36 r5 的 `exact_only` 实测中，监督协议要求 Worker 核验 Session Context，但 authorization snapshot 没有同一条命令。门禁正确拒绝了 Worker 的简写和复合改写，却也使协议要求在当前权限下不可完成；继续派发只会产生无效样本。
- 决策：把 Session Context 核验收敛为一条单行规范命令，由 `orca-supervised-protocol.sh` 的同一函数同时生成 Task 前缀文本和监督式精确 Shell 授权。自动授权只覆盖监督式或绑定预建 Task 的 `exact_only` Worker；默认策略与普通非监督式精确模式不扩张。任何简写、拆分、前缀包装或参数改写仍按未授权命令拒绝。
- 理由：协议义务必须在冻结权限内可执行，但修复不能退化为放宽通用 compound Shell。单一来源同时消除文档/授权漂移，并降低弱模型复制多行命令时的变形概率。
- 重新评估条件：若宿主提供不经普通 Shell 的可信 Session Context 查询能力，可用专门 capability 替代该命令；替换前必须保留任务文本与执行授权的同源性及可审计拒绝证据。

## DEC-2026-09-22-EXACT-SHELL-POLICY — 高控制任务显式关闭通用安全 Shell 类

- 日期：2026-09-22
- 状态：已采纳
- 背景：默认 Worker 需要读取、验证与 Git 交付，v2.22.0 因此允许经过分段校验的安全命令。但 Eval Harness 的弱模型回归需要证明 Worker 只能执行冻结胶囊命令；仅在提示词写“不要运行其他 Shell”无法阻止模型在大文件截断后自行调用 `python3 -c`，而默认安全类也会允许 `cat`、读取管道和常规 Git 生命周期命令。
- 决策：保留默认 `safe_lifecycle_plus_exact` 兼容既有任务，新增 PM 显式选择的 `exact_only`。精确模式关闭普通安全类，只放行 authorization snapshot 中逐字匹配的普通 Shell；策略随 snapshot 进入 PM receipt 与 METADATA 并受摘要绑定。Orca 完成协议和 receipt 绑定的 tracked 删除继续是独立能力通道。无法安装 PreToolUse hook 的 prompt-only backend 不得启用精确模式。
- 理由：生产型 Worker 与可重复实验的权限需求不同；用显式策略收紧而不是全局撤销安全类，既避免破坏现有交付，又让实验的命令边界可由执行器证明。把 Git 收尾命令逐条列入实验授权，也比依赖隐含“生命周期安全”更便于审计。
- 重新评估条件：若宿主提供原生、签名绑定且可导出拒绝日志的 per-tool capability，可把 hook 实现替换为原生能力；迁移前必须保留默认兼容、精确字符串语义和 receipt/metadata 证据链。

## DEC-2026-09-20-TRACK-MAINTAINER-CONTEXT — 任务与决策上下文随 Skill 源码维护

- 日期：2026-09-20
- 状态：已采纳
- 背景：`TASKS.md`、`DECISIONS.md` 曾被仓库级 `.gitignore` 排除，导致 PR 已合并、分支已失效后，任务状态仍只停留在某个本地会话；其他 Agent 无法从远端取得同一份依赖、边界和验收上下文。
- 决策：仅为 `skills/multi-agent-orchestration/` 增加跟踪例外。`TASKS.md` 维护当前可执行队列、依赖、验收和接手字段；`DECISIONS.md` 维护仍影响实现的重要取舍。运行期 Session Context、绝对路径、terminal/Dispatch 临时身份和个人配置继续忽略。
- 理由：任务是否可领取属于跨 Worktree 的维护事实，应与代码候选一起 review；运行期状态则短暂且可能含本机或权限信息，不应进入公开仓库。
- 重新评估条件：若仓库明确采用可导出、可版本绑定的外部任务系统作为唯一权威源，可把本文件降为只读索引，但迁移前必须保留任务 ID、依赖和完成证据映射。

## DEC-2026-09-13-ORCA-NATIVE-CORRELATION-THREAD — 原生 thread 承载 correlation，业务 thread 留在 payload

- 日期：2026-09-13
- 状态：已采纳并交付，PR #153 / merge `49f55385b30ade730fc0b3590df4f9b9092436d5`
- 背景：Orca 1.4.200 的原生 `reply` 只继承顶层 Run、from、to、thread、subject 和 body，不复制原消息的 Task/Dispatch payload、correlation 或 reply marker。若原生 thread 只承载业务分组，PM 无法把无 payload reply 精确关联到单次请求。
- 决策：合同 `send` 的原生 `--thread-id` 使用 correlation；业务 thread 继续作为 payload 字段。只读 `inbox` 对结构化消息逐值校验顶层及 payload 的 lifecycle/sender/recipient/type/thread/correlation/ID 别名；只有同时提供业务 thread 与 correlation 时，才允许无 payload 消息通过精确 Run、worker sender、coordinator recipient 和原生 correlation thread 的受限 bridge。
- 理由：复用 Orca 原生持久消息与 reply 继承行为，不建第二套聊天层；correlation 对单次请求唯一，业务 thread 仍可用于逻辑分组。所有出现别名必须一致，避免一个正确字段遮蔽冲突身份。
- 证据边界：bridge receipt 标记 `native_thread_correlation`，消息级业务 thread 为 `null`，且继续声明不证明 `replied`、已消费、已执行或业务完成。无双过滤或身份/recipient/alias 任一冲突时失败关闭。
- 重新评估条件：若 Orca 后续原生 reply 稳定保留 payload/correlation/reply-to 并提供版本化 schema，可改用原生显式字段；迁移前必须保留旧行兼容与重放测试。

## DEC-2026-09-13-ORCA-SETUP-PREGUARD — Repo Setup 不复用 Worker 安装授权

- 日期：2026-09-13
- 状态：已采纳并交付，PR #151 / merge `b368d62d56fd5ee378cdfbd46a932935ce5602e7`
- 背景：Orca `worktree create` 的 repo Setup 早于 Multi-Agent Orchestration 写入 Session Context、安装门禁和 scope hook。旧入口使用 `--setup inherit`，曾在没有本轮安装授权时执行 `pnpm install`。
- 决策：Orca worktree 创建固定使用 `--setup skip`。`--orca-setup-mode inherit|run` 即使与 `--allow-install-command` 同时出现，也必须在任何 worktree、provider、terminal、Run、Task 或 Dispatch mutation 前失败关闭；后者只授权门禁已就位后的 Worker 阶段。
- 理由：现有授权无法绑定或约束 pre-guard Setup 的精确命令、目录与执行结果；复用该授权会把后置权限静默扩大到未受保护阶段。
- 重新评估条件：只有新增候选绑定的 prelaunch 授权合同，能在创建 worktree 前证明精确 Setup 命令、工作目录、允许路径、执行器和回执，并有独立故障注入验证，才可考虑支持 `inherit/run`。
- 影响：默认 Orca 派发不再自动执行仓库 Setup；需要依赖变更时，在 Worker 门禁已就位后走精确 `--allow-install-command`，或由具备单独授权的外部流程处理。
