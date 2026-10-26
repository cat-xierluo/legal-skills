# 子 Agent 指名覆盖与统一默认（2026-10-22 至 10-25 观测）

## 结论

在当次 Codex 宿主与配置中，`spawn_agent(model=...)` 的模型参数不能当作可靠的逐 worker
模型指定机制。对能被网关承接的普通 spawn 请求，`subagent.to` 几乎总是统一默认组；
例外主要是 ChatGPT backend 封印路径：`subagent.kept` 说明任务只能由 ChatGPT 账号打开，
此时请求沿主会话的 Codex 出口执行。

`~/.codex/agents/<name>.toml` 仍是值得优先尝试的持久指定入口，但本页没有对它做运行时
复测；不要把「agent TOML 可指定」和「spawn 参数可靠」混为同一层结论。

## 统计口径

不能用裸的 `req == served` 证明「指名被改写」。它至少混合三类请求：

1. `req` 是 `group/*`：这是组展开，服务成员与组名不同是正常结果，不是 override。
2. `req` 是具体模型且服务模型不同：才是本页关注的指名不一致。
3. `req` 与 `served` 的字符串形态不同但最后一段模型名相同：只是 provider 前缀/别名差异，
   不能计为失败。

因此，本页只统计「具体模型指名」中「归一化后模型名仍不一致」的行：
`req.split('/')[-1].lower() != str(served).lower()`。`usage.jsonl` 是追加中的活文件，
计数必须绑定读取截止时间。`served=None` 的错误响应也按「未按指名获得服务」计入；如需服务成功率，应另行剔除并按状态码分层。

## 证据

### 2026-10-22 窗口

读取截止约 `2026-10-25 12:59 CST`：

- `kind=collab_spawn` 共 6340 行。
- 其中 `req=group/*` 3308 行，属于组展开，不计入指名覆盖。
- 具体模型指名 3032 行；归一化后模型名一致 174 行；不一致 2858 行，约 94.3%。
- 裸 `req == served` 只剩 134 行，且全部在网关自有 Codex 出口类 provider。其余所谓
  「不一致」里包含 40 行 MiniMax 具体模型因 provider 前缀/字符串形态不同而被低估的
  实际一致样本，这正是不能使用裸指标的原因。

原始排障称当时读取过 10-21/10-22 routing 日志的 `subagent.asked` 与 `subagent.to`。
2026-10-25 复核时这些 routing 文件已滚动删除，不能逐条重算；该历史交叉核对保留为
原始记录，不再作为本页主证据。

### 2026-10-23 至 10-25 复核窗口

`usage.jsonl` 读取截止 `2026-10-25T12:59:02+08:00`：

- `kind=collab_spawn` 共 28,917 行；`req=group/*` 17,317 行。
- 具体模型指名 11,600 行；归一化后一致 3683 行；不一致 7917 行，约 68.2%。
- 该比例低于 10-22，主要随统一默认、目录和可用出口变化；不能把 94.3% 当作当前预测值。

仍保留的 routing 日志（10-23 至 10-25，读取截止 `2026-10-25T12:59:30+08:00`）能直接看
机制：有 `subagent` 字段的 17,574 行中，17,403 行 `to=group/subagent-exec`，171 行
`to=group/smart-split`；`to` 都是组名，不是被 spawn 参数指名的具体模型。2153 行带
ChatGPT backend 封印说明（`kept`），其中 1987 行仍记录统一默认组、166 行记录主入口；
这些行的实际 served 集中在 Codex 自有模型。15421 行无封印说明，几乎全部被写到统一默认组。

这推翻了早期「目录解析不到出口才改写」的判别式：可解析的具体模型名和可解析的组名都曾
被 `to=统一默认组` 改写。更准确的边界是：

> **普通 spawn 请求以 `[agents] default_subagent_model` 为目标；ChatGPT backend 封印
> 是例外路径，由 `subagent.kept` 标记，实际沿 Codex 自家账号/出口打开任务。**

不要把这个边界扩大成永久合同；升级宿主后应重新核对 `subagent.to`、`subagent.kept`
与实际 served。

## 配置与落点核对

Codex 的实际请求侧配置在 `~/.codex/config.toml` 的
`[agents] default_subagent_model`；Magpie 的 `settings.codexSubagentModel` 与
`applied.json` 是应用侧保存/应用记录。2026-10-25 只读复核时三处一致，但一致状态只是
当日快照。历史排障曾记录两处不一致；由于没有原始文件快照，该历史不一致标为
`NOT_VERIFIED`，只作为「要同时读取三处」的原因。

诊断时同时核对：

1. Codex 配置的统一默认与 effort。
2. Magpie settings/applied 的保存值。
3. 当日 routing log 的 `subagent.asked`、`subagent.to`、`subagent.kept`。
4. usage 的 `req`、`provider`、`served` 与状态。

不以 UI 显示值、任务卡里的「模型 = X」或 worker 自报代替上述回执。

## 意图分流

子代理不会因为主会话使用某个意图入口而自动获得同一规则。若统一默认指向普通顺序组，
spawn 请求就按该组的成员与回退执行；若要子代理走意图入口，必须把
`default_subagent_model` 直接指向该入口，并验证 `collab_spawn` 请求是否携带可分类文本、
是否命中 `rule`，不能用「主入口是 smart-split」推断子代理也会分层。

## 归因与限流边界

- 429/503 首先按 provider 与错误体聚类；`providerAccount`/`host` 为空时，只能归因到
  provider 出口，不能归因到具体账号。
- 成员可用性必须当日复核；不要沿用前一天的额度、并发或账号状态。
- 对具体模型敏感的任务，派发卡不得只写「模型 = X」。应要求 agent TOML/全局默认与
  实际 served 回执同时可核对；若无法核对，明确标 `NOT_VERIFIED`。
- 遇 429/503 不要无限重试：停止继续派发、保留错误窗口并回报，由配置 owner 决定降级、
  错峰或修复。
