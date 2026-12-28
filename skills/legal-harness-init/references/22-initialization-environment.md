# 22 - 初始化环境元数据：为什么记、怎么记、记什么

## 一句话结论

`legal-harness-init` 每完成一次项目初始化或增量更新，都应在被初始化的项目里 append 一行"用了哪个 harness / 哪个 model / 哪个 init skill 版本 / 什么操作"——沉淀到 AGENTS.md 的受管区块 `init-environment`。将来出问题时可以快速判断"是 harness 层面的问题还是 model 层面的问题"。

## 为什么记

法律人用 AI 协作时，最难诊断的一类问题是"输出和预想不一致"。可能根因有：

1. **harness 升级**导致指令解释变化（CC 升级把 `@include` 改语义）
2. **model 切换**导致行为风格漂移（GLM-MiniMax-M3 切到 claude-fable-5 后回答详尽度变化）
3. **init skill 升级**改了受管区块结构（v0.3.0 加 init-environment 后老 agent 还在用旧版块名）
4. **隐私模式/操作类型**改了 AGENTS.md 的实际写入内容（quick vs team）

如果项目里**没有**一条"这次 init 用的什么环境"的留痕，事后翻 git 还要靠 commit message 猜——而 commit message 常常漏写。

`init-environment` 受管区块让"环境元数据"和"项目代码"在同一文件、同一时间线，方便审计。

## 记录什么

每行一个 init 事件，字段：

| 字段 | 含义 | 兜底 |
|---|---|---|
| 时间 | 何时执行 | `unknown-time`（`date` 命令不可用时） |
| Harness | 平台 key（claude-code / codex / openclaw / myagents / qoderwork / qwenwork / workbuddy / orca） | `unknown` |
| Harness Version | 该 harness 的版本 | 探测失败写 `unknown`；非 claude/codex 写 `n/a` |
| Model | 当前会话用的 model 名 | 非空 `--model` 优先，未取得可靠值时拒绝追加 |
| Init Skill | 固定 `legal-harness-init` | — |
| Init Skill Version | 本 skill 的 `metadata.version` | `unknown` |
| 操作 | `init` / `update` / `append` | 默认 `init` |

可选 `--note "..."` 字段会附在 `操作` 后（用 ` · ` 分隔），例如 `update · M6 项目级`。

## v0.5.3：安全写入与会话归属

- `--note` 必须是单行，并通过与正文候选相同的 `strict` 隐私校验；模型、版本等标识符只允许有限 ASCII 字符，防止第二个写入入口绕过正文保护。
- 环境记录写入前校验全部受管 marker 的顺序与 ID；真实写入前保留原始备份和本次快照，dry-run 不改内容、权限或备份。
- `write.sh` 的 `after_sha256` 在环境记录追加完成后计算；记录失败时输出 `*_record_incomplete` + `init_env_status=failed`，并以非零退出提示补记。
- 会话探测用 Python JSON 解析器读取候选会话文件，仅提取和输出 `cwd` / session ID / `model` 等元数据，不输出或留存消息正文；Codex 按 `cwd` 匹配，并发或身份不明时要求 `--session-file` 或 `--model`，更新的跨项目会话不会被当作当前项目。

## 怎么自动采集

`scripts/record-init-env.sh` 半自动采集，**3 个数据源 + 1 个兜底**：

1. **harness name**：优先 `--harness` 显式覆盖；否则 source `detect.sh`，取 `current_runtime` 字段（schema v3 已有）
2. **harness version**：探测 `claude --version` / `codex --version` 等命令，2s 超时，失败 `unknown`；非 claude/codex 直接 `n/a`
3. **model**：先用非空的 `--model`。省略或传入空串时，按以下顺序取首个非空值，同一行从左到右。全部为空时，仅在显式启用下节的可选探测后再尝试获取。仍无结果就拒绝追加，补齐 `--model` 后重试。
   - `ANTHROPIC_MODEL`（Claude 系）
   - `OPENAI_MODEL`（OpenAI 系）
   - `CLAUDE_MODEL`（部分 CC fork）
   - `GLM_MODEL`（智谱系）
   - `CODEX_MODEL` / `OPENAI_MODEL_GLM`（部分 Codex 包装层）
   - `MYAGENTS_MODEL` / `QWEN_MODEL`（MyAgents / QwenWork 等）
   - `MY_MODEL`（用户兜底 export，agent 自检自填）
4. **init skill version**：从 `$(skill_root)/SKILL.md` frontmatter 读 `version: "X.Y.Z"`

> **关于 model env 信号的局限**：CC / Codex 等多数 harness 当前**不**把 model 名 export 到 env，必须靠用户在调用时显式传 `--model` 或自行 export 自己的 env 变量。脚本的兜底是拒绝 append、要求 `--model`——不臆造 model 名。

## v0.5.0+：session jsonl 事后回填（`--probe-from-session`）

env 白名单全空时，`record-init-env.sh` 传 `--probe-from-session` 可自动调 `scripts/probe-session-model.sh`，从当前 harness 的 session jsonl 反查 model：

```bash
bash scripts/record-init-env.sh --target /path/to/AGENTS.md --action init --probe-from-session
```

probe-session-model.sh 的探测路径：

**CC 克隆 jsonl 格式**（`role=assistant` 记录的 `message.model`）：
- **claude-code**（v0.5.0）：`~/.claude/projects/<encoded-cwd>/*.jsonl`
- **qwenwork**（v0.5.2）：`~/.qwenworkcn/projects/<encoded-cwd>/*.jsonl`（model 是平台别名如 `qwork-advanced`）
- **qoderwork**（v0.5.2）：`~/.qoderworkcn/projects/<encoded-cwd>/*.jsonl`（model 是别名如 `auto`）
- **myagents**：`~/.myagents/sessions/*.jsonl`（flat 不分 cwd，须传 `--session-file` 绑定会话）

**其他格式**：
- **codex**：`~/.codex/sessions/<年>/<月>/<日>/rollout-*.jsonl`，筛选 `turn_context.payload.cwd` 等于请求目录后取 `payload.model`；多会话并发时传 `--session-file`
- **workbuddy**：`~/.workbuddy/traces/<pid>/trace_*.json`，读取 generation span 内 `chat.completion.model`；因 trace 目录不唯一绑定项目，需传 `--session-file`

**暂不支持**：
- **openclaw**：本机 logs/ 仅补全/审计无会话 jsonl，CC fork 会话路径待研究
- **orca**：worktree 编排型，session 在各 worktree 的 `.claude/projects`，`~/.orca` 无统一 session，不可自动反查

**为什么默认关闭 `--probe-from-session`**：probe 读 jsonl 是"重"操作（要枚举并解析最近 10 分钟会话文件），不适合每次 init 都跑。只在 env 全空、又不想手填 `--model` 时显式开启。

**harness=unknown 不猜测**：detect.sh 没识别出当前 harness 时不把 unknown 冒充 claude-code；返回 not_found，由调用方传 `--harness`、`--session-file` 或 `--model`。

**隐私边界**：probe 会读取候选会话文件的原始 JSON 文本，仅提取和输出 `cwd` / session ID / `model` 与路径元数据；不会输出或另行保存 `message.content`、thinking 或 tool_use 正文。

## 自助补 model：env 探测失败的两条简单路径

当 env 白名单全部未命中、且未开 `--probe-from-session` 或 probe 也 not_found 时，脚本**不臆造**，但给出明确的两条自助路径让 agent 立即补全：

**路径 1：`export MY_MODEL` 后重跑（推荐；agent 自检自填）**

agent 在自己的 system prompt 或上下文里通常知道自己用的是什么 model。在调 `record-init-env.sh` 之前：

```bash
export MY_MODEL="claude-fable-5"   # 或当前实际 model 名
bash scripts/record-init-env.sh --target /path/to/AGENTS.md --action init
```

`MY_MODEL` 是用户兜底 env，**不**对应任何特定 harness——纯粹是给 agent "知道自己是谁"后一个最稳定的出口。

**路径 2：`--model` 一次性兜底**

不想 export（不想污染 shell 状态）就直接传参数：

```bash
bash scripts/record-init-env.sh --target /path/to/AGENTS.md --action init \
  --model "claude-fable-5"
```

**为什么不臆造**：即使我们能猜到"99% 是 claude 系"，剩下的 1% 错猜会让 init-environment 元数据失真。`unknown` 优于 `claude-something-wrong`。两条自助路径门槛都很低（一个 export 或一个参数），不臆造换来的可信度值得这点人工。

**为什么选 `MY_MODEL` 而不是 `LEGAL_MODEL` / `LHI_MODEL`**：这是行业通用约定，**不**绑定特定 skill——任何 agent 在任何上下文都能 export 它，下次被 `record-init-env.sh` 拾起。

## 受管区块结构

`init-environment` 用与其他 M1—M8 相同的 marker 格式：

```
<!-- legal-harness-init:init-environment:start -->

| 时间 | Harness | Harness Version | Model | Init Skill | Init Skill Version | 操作 |
|---|---|---|---|---|---|---|
| 2026-08-13 14:30 | claude-code | 1.0.0 | MiniMax-M3 | legal-harness-init | 0.4.0 | init |

<!-- legal-harness-init:init-environment:end -->
```

行为：

- **create**：区块不存在时，整块创建（含表头）
- **append**：区块已存在时，在 end marker 前插入新行
- **残缺拒绝**：start/end 只出现一个时拒绝 append，提示人工修复
- **unchanged**：candidate 与 target 字节级一致时退出 0，不创建快照
- **dry-run**：`--dry-run` 显示 diff 不落盘
- **>50 行软提示**：超过 50 行提示归档（不阻断）

## 隐私边界

- harness / model / version 是**协作元数据**，**不**是案件事实
- 三档隐私模式 `strict` / `local` / `team` 均允许记录
- **不**进 `.legal-context.local.md`（那是个案事实载体，不放工具元数据）
- **不**被 `validate-content.sh` 拒绝（不与案号/手机/邮箱冲突）
- `--note` 字段由用户自负责，避免写入案件信息

## 回填策略

- **v0.4.0+ 起强制**：每次 init / update / append 都应自动调用 record-init-env.sh
- **v0.1.0~v0.3.0 不回填**：当天迭代环境都不可追溯，手动补意义不大；标 `unknown / NOT_VERIFIED` 即可
- **手动补记**：先确认目标缺记，再执行 `bash scripts/record-init-env.sh --target <原目标文件> --action <原操作> --model <已核实的模型名>`。如选择重试原写入，按[补记结果](../SKILL.md#第六步半记录初始化环境)核对，避免重复追加。

## append-only 增长与归档

表格随项目生命周期增长。**>50 行软提示**只是 stderr 警告，不阻断。归档建议：

1. 复制当前完整表格到 `docs/init-environment-history.md`（按年/月分段）
2. 留表头 + 最后 5 行作为衔接指针
3. 写一条 `docs/DECISIONS.md` 决策说明"为何归档"（这是 M5 回溯契约的标准动作）

注：record-init-env.sh 的 archive 自动化**不在 v0.4.0 范围**，避免一次引入太多新机制。

## 与现有模块的关系

| 模块 | 写在哪 | 写什么 | 何时写 |
|---|---|---|---|
| M5 回溯契约 | `docs/DECISIONS.md` / `CHANGELOG.md` / `TASKS.md` | 法律业务事件（案号/对方/关键时点/对外交付） | 用户告知变化时 |
| `init-environment` 受管区块 | AGENTS.md 末尾 | 协作工具事件（harness/model/init skill） | 每次 init / update / append |

两者**并存、互不替代**。M5 关注"业务上发生了什么"，init-environment 关注"工具环境是什么"。

## 失败关闭

`record-init-env.sh` 在以下情况拒绝 append：

- 缺 `--target` 或 `--target` 不存在
- target 是符号链接，或 basename 不是 `AGENTS.md` / `CLAUDE.md`
- `--action` 不是 `init` / `update` / `append` 之一
- `--note` 不是单行，或未通过 strict 隐私校验
- 未给非空 `--model` 且白名单无非空值，可选探测也未开启或未取得可靠结果
- target 文件的 init-environment 区块残缺（只 start 或只 end）
- candidate marker 校验失败或整体结构异常
- 原始备份、备份元数据或本次快照创建/校验失败
- atomic mv 失败

任何失败都退出码 1 + stderr 提示，不留半成品。

## 接下来读什么

- 受管区块模板 → [templates/modules/init-environment.md](../templates/modules/init-environment.md)
- 主流程第六步新增"记录初始化环境" → [SKILL.md](../SKILL.md)
- 历史设计决策保留在本地私有 `DECISIONS.md`；公开包不携带该文件。
- 与 M5 的关系 → [references/11-module-audit-trail.md](11-module-audit-trail.md)
