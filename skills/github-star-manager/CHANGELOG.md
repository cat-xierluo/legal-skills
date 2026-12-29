# 变更日志 (CHANGELOG.md)

本文档记录 github-star-manager 技能的所有变更。

---

## [0.18.2] - 2026-12-29

### 修复

- 项目 AI 摘要默认改用 gpt-6-luna，支持模型环境变量覆盖；空响应与调用失败均回退基础摘要，错误不泄露异常正文。
- 对截断、内容过滤及拒绝回答的结果回退基础摘要；非法编码的模型配置不会中断摘要生成。
- 模型取值与已配置凭据相等时拒绝发送：含空白、引号、大小写等价格式，覆盖 `OPENAI_API_KEY`、`GITHUB_PAT` 及环境变量名带密钥语义的其他变量；格式非法的模型配置同样零请求。日志不回显凭据，该情形连短哈希也不输出。
- 默认模型与参数组合（`gpt-6-luna` + `reasoning_effort=none` + `max_completion_tokens=1024`）标记为 NOT_VERIFIED：仅用模拟客户端覆盖成功与降级分支，未访问目标服务，模型可用性与参数兼容性未取得实证。


## [0.18.1] - 2026-12-26

### 修复

- 收藏看板按项目价值筛选，和搜索、分类、标签及时间条件同时生效。默认显示全部，未评级项目不会混入高、中、低价值结果。

## [0.18.0] - 2026-11-16

### 新增

- 截图来源工作流 [`references/screenshot-workflow.md`](references/screenshot-workflow.md)：以 Mac 照片库截图（mac-photos OCR 索引）为内容来源的批量处理编排——范围对齐与自检、摄取与补读、内容指纹核实分级、查重回读、源图清理（标记/干跑/真删）与索引状态同步。SKILL.md 对话模块的截图入口与新增「清理源截图」步骤均指向该参考。
- 实战教训入库（2026-11-15 全天：近 30 天 114 张截图、26 个 star、30 张源图删除、多轮误配甄别）：uuid 必须从索引按内容取（手抄错位会删错/删不到，当日两次翻车）；删除失败先核实资产是否已被用户在手机/相册手动删除，再把悬挂 `to_delete` 同步为「已删·档案」；系统确认框张数须与干跑一致；prune 前披露混入的用户自标待删项；同名仓库以 README/SKILL.md 内容指纹判真伪（实测：同名 motion-design-prompt-generator 指纹不符，判为不同项目）。
- 报告口径：截图来源任务固定栏目「新增 star / 已 star 跳过 / 待确认 / 未找到 / 截图清理」；此前轮次误记（0⭐、已 star 未标、归类错误）须主动修正并说明。

### 修复

2026-11-17 独立审查（PR #375）发现 3 项 P1、2 项 P2 后返修；版本仍为未发布的 0.18.0，上面「新增」条目保留原始新增目标与原始经验记录，下列为本次返修的实际变更：

- **P1 授权分层**：截图来源流程拆成「只发现 / 已授权 star / 已授权删除」三层。star 授权不再隐含删除授权，用户点系统确认框也不视为对具体源图的业务授权；未获删除授权时整节跳过删除流程，只交结果与候选清单。SKILL.md 的触发方式与「清理源截图」步骤同步改写，不再以「用户通常要求删除」作为流程依据。
- **P1 保留标记保护**：`keep` 默认排除、不进待删集合；`mark --delete` 会无条件覆盖原状态（只排除已 `deleted` 的记录），覆盖后会被 prune 选中，因此标记前须逐项核对原状态。用户明确要删某张 `keep` 图时单独披露并取该项授权，不连带处理同批其他 `keep` 项。
- **P1 集合一致**：标记前冻结完整 uuid 与原状态；干跑与执行前都按完整 uuid 集合与授权集合逐项对账并重读比对，不以张数一致替代集合一致（原写法只要求张数一致，而 `prune` 每次调用重读全部 `to_delete`、干跑只显示前 20 条且不含 uuid）。
- **P1 删除单位**：mac-photos 的 prune（CLI 与 serve 页面）都以整个待删队列为单位，没有按 uuid 精确删除的入口。队列混入非本次授权的待删项时不执行 prune、不改写他人标记状态，改为产出待审删除清单交回 mac-photos 原工具或用户；文档不再声称本流程具备精确删除能力。
- **P2 执行环境**：跨 Skill 命令补上真实执行位置——先读 mac-photos 现行 SKILL.md，从其实际安装目录调用 `scripts/photos_read.py`（本 Skill 目录无此脚本），单张补读给出带 `--library` 与 `--preview-if-missing` 的完整可复核步骤。
- **P2 preview-only**：补索引默认 `scan --preview-only`，只用本地预览图、不触发 iCloud 原片下载；`scan` 默认补齐原片（需「照片」权限）的事实写明。
- **P2 索引同步**：`osxphotos query --uuid` 一次空结果不再等同已删除（可能源于图库选错、权限不足、查询失败或未同步）；结算为「已删」只认可验证删除回执或核对图库身份、权限与完整 uuid 后的独立证据。mac-photos 无受支持的按 uuid 同步入口时保留差异并如实报告，不手工改共享索引。
- **同名仓库判定三分**：内容指纹判定拆为「确认不符 / 取不到指纹 / 一致」；截图未展示对应文件、仓库未取证或取证失败时记「待确认」，不把缺少可比内容当作确认不符。

- **P1 并发窗口补正**：执行前的完整 uuid 集合一致仍不能保证执行期间稳定。当前 mac-photos 没有已核验的精确范围或原子绑定能力，本流程无论队列是否恰好相等均停在待审清单，不调用 prune；待原工具提供并验证执行集合保证后再沿其合同接续。单张导出示例补上 osxphotos 可执行路径的默认值。

- **P2 OCR 原生入口**：单张补读示例移除错误的 Python 解释器前缀，直接调用编译的 `ocr-vision`；要求检查逐条 JSON 的错误与识别内容，不以进程退出码 0 或空文本代替成功。

### 验证边界

- 本次仅为文档与流程沉淀（SKILL.md、CHANGELOG、reference），未改脚本、无自动测试；流程本身来自一次真实端到端执行。
- 返修依据为对本机已安装 mac-photos 1.4.3 的 `SKILL.md` 与 `scripts/photos_read.py`、`scripts/photos_delete.swift` 的只读核对（mark 覆盖行为、prune 重读全队列与前 20 条预览、删除回执字段、scan 默认下载与 `--preview-only` 分支、无按 uuid 同步入口），未运行任何涉及真实照片库、GitHub star 或索引写入的命令；其他 mac-photos 版本是否一致未验证。

## [0.17.1] - 2026-10-27

### 修复

- 机会卡的 gap、decision.status 与 scope 在枚举查找前校验字符串类型，畸形列表/对象返回校验错误，不再令复用报告反馈重验抛出 TypeError 并中断整轮索引；沿用既有 invalid_reuse_files 标记，不吞掉待重评状态。
- 回归覆盖三枚举及 target.scope 回退、合法旧卡兄弟保留；不改变报告证据要求、联网行为或采用权限。

### 验证边界

- 云端对固定源码的函数提取隔离验证已复现修复前错误及修复后行为；此证据不等同完整模块导入或 CLI 验收。完整 unittest 因环境缺少 requests 在导入阶段受阻，未运行通过。新增集成回归需在具备既有依赖的环境执行。

## [0.17.0] - 2026-10-26

### 新增

- 离线动态复用审查 `reuse_assessment.py prepare/evaluate`：直接消费每日候选键与动态 Skill 路径，保存目标入口原文、上游已携带文本与 SHA/三修订。Agent 填语义检查，脚本校验来源摘录及提案义务；缺据保留待取证，能力包/后端/方法候选仅提议实验。
- 方法提案显式机制、转移边界与本地缺口；强提案核双方交付契约、权威事实源、单元、依赖与分层许可。不按渲染框架名否决，独立能力可分别记录。
- 机会卡可选引用报告路径和 SHA，重算规则并校验组件/仓库/能力/修订、类别与状态，拒绝丢失报告和跨候选嫁接。旧卡及真实 tested/adopted 证据要求继续兼容。

### 修复

- record 将已校验报告转换为规范绝对路径并回读保存卡；反馈索引对新报告卡持续重验，报告失效明确告警且不抑制重评，无其他有效反馈覆盖的 judged 恢复待研判。报告在摘要前受大小预算约束，并以同一份有界字节做哈希与解析。
- Release 廉价探测保留缓存但用 cache_available 与本轮 observed 分离；未观察的 HEAD/README 变化与组件快照比较保持未知。后续深探测仍能用保留基线比较。
- 同能力方向的多来源锚点归并保留，三种选择档均只占一个名额；shown_count 每轮每 key 仅递增一次。

### 验证边界

- 隔离 CLI 与反例回归覆盖动态输入、unknown、引用/摘要、许可转移、独立方法、报告篡改和卡绑定。脚本只校验证据结构与原文摘录，Agent 语义正确性、上游真实性与真实业务实验不由此证明。

## [0.16.0] - 2026-10-26

### 修复

**每日候选队列的积压饥饿**：`select_candidates` 把"本轮已取证"作为全局第一排序维度后，只要本轮存在取证高分候选，12 条候选可以全部被它占满。真实观察：2026-10-25 09:17 宿主自动轮 12/12 候选 `evidence_status=complete` 且 `this_run`。这不证明历史积压从未获得进展；独立模拟确认的缺陷是：持续高分证据存在时，旧 pending 没有可计算的展示保证。现在 `select_candidates` 分两个准入通道共享同一 `--limit`：**证据通道**（`evidence_rank > 0`，包含本轮取证、回退缓存和既有缓存，证据分档仍在通道内保持先后）与**积压通道**（在队列里存活过至少一轮、仍未研判的候选，严格按等待时间最久优先——从未展示的从 `first_seen_at` 起算，展示过未研判的从 `last_shown_at` 起算）。每轮为积压通道保留固定名额（`--backlog-reserve`，默认 2，`0` 关闭并完整恢复旧行为）；保留名额没有可服务的积压时回落给证据通道，不浪费容量。`--per-project/--per-repo` 上限对两个通道同等生效，一个仓库或项目仍不能占满整轮。一条反馈卡把候选判为 judged 后，它退出积压通道，下一条最久 pending 递补——队列真实向前推进而不是每轮重复同一条。

### 新增

- **来源披露**：`coverage.review_queue.quota` 给出本轮候选的准入账本——`backlog_reserve` 配置、`backlog_reserved_slots` 实际占用、`evidence_slots`、`sources_by_count`（`backlog` / `evidence` / `other`）与逐候选 `sources`；每个候选同时带 `admission_source` 字段，`with_evidence` 单独统计入选候选中同时属于证据池的数量，避免把积压保留误读成本轮取证。回执新增 `queue_quota` 字段携带同一份数据，闭环核来源不必重读运行包。
- **覆盖周期**：`coverage.review_queue.coverage_cycle` 按**真实运行包历史**（不是假设每日一轮）测得 `observed_rounds_per_day`，结合 `backlog_slots_per_round` 与 `never_shown_pending` 估算 `estimated_rounds_to_cover` 与 `estimated_days_to_cover`；`scope` 与 `note` 明确"只针对本状态目录已知的 pending 队列；未覆盖的仓库与未取证的仓库都不等于没有机会"。回执新增 `coverage_cycle` 字段。
- **CLI**：`auto-discover --backlog-reserve <N>` 覆盖保留名额（默认 2，`0` 关闭）。
- **异常数据隔离**：非对象 `coverage.review_queue` 走无效准备包路径并生成 failed 回执；历史频率统计跳过非对象 JSON 和异常时间戳，旧坏包不会阻断新准备。历史速率包含人工和测试轮次，估算不代表未来调度频率。

### 验证边界

- 跨轮、来源披露与异常历史回归新增 11 个用例：持续存在本轮取证高分候选时最久 pending 仍进入候选（连续 6 轮真实 `--write` 运行）、保留名额严格服务等待最久的候选、`--backlog-reserve 0` 恢复旧的证据优先排序、空积压时保留名额回落证据通道、per-project/per-repo 上限对积压通道不被突破、一条反馈卡抑制当前候选并推进下一条、quota/coverage_cycle 披露完整且回执可读。
- 在真实状态目录的隔离副本上做只读模拟：保留名额宽度 2 时得到 `sources_by_count={"backlog":2,"evidence":10}`，其中 2 条按最久等待进入；`with_evidence=11` 与准入来源分开统计，避免把积压保留误报成 11 条证据通道。覆盖周期由运行时的 `never_shown_pending`、实际保留名额和真实历史轮次计算，并在 `coverage_cycle` 明示；队列规模与运行频率变化后数值会变化，不在文档冻结绝对天数。宿主侧合并采用后仍需跑一次真实轮次，核 `queue_quota.sources_by_count` 出现 `backlog` 来源。
## [0.15.2] - 2026-10-26

### 修复

- **有效 JSON 不等于有效准备证据**：回执此前把 `{}` 或 `items: null` 默认为零候选并记为无警告 `silent`，非对象 `coverage/watch_coverage` 会触发未捕获异常。现在校验候选列表及读取到的容器、显式状态和错误列表，格式异常走既有无效运行包降级，不作为零候选的正向证据。
- **准备错误不再丢失**：有效运行包的非空 `errors` 进入回执失败事实，不能被 `silent` 或显式 `judged` 掩盖。只有警告的合法 `partial` 运行包不因此一律失败。兼容只有 `items` 的旧包以及时间戳缺失、不可解析时的 mtime 回退。

### 验证边界

- 新增 10 个离线测试方法，包含 malformed 容器、准备错误、显式 silent、兼容正例，以及 CLI 实际写出 failed 回执且不吐 traceback。当前基线加新测试的 71 个 daily-loop 方法产生 14 个子测试失败及 5 个错误；修复后三组共 185 个测试通过（daily-loop 71、auto-discover 79、repository-profile 35）。
- 测试仅使用隔离合成状态；不证明真实宿主每日调度、机会卡质量或安装采用。既有在途探测语义修复不在本版本范围。

## [0.15.1] - 2026-10-25

### 修复

- **回退分支的证据排序反转**：`evidence_rank` 过去只在 `source == "this_run"` 时才给分。本轮取证失败或被预算跳过、因而回退到既有完整缓存的候选，`source` 变成 `cache`，`status` 又不是 `cached`，于是落到 0 分——低于一个本轮根本没碰过的普通缓存命中（1 分）。实测 `select_candidates` 在 `limit=1` 时会选中从未尝试过的缓存命中，丢掉本轮实际尝试过并失败的候选，与"本轮已取证是第一优先级维度"的意图相反。现在排序维度按 `status` 而不是 `source` 判定：本轮部分失败（含回退缓存）为 2 分，缓存命中为 1 分，无证据为 0 分。
- **排序分档仍然单调**：本轮深探测（4）> 本轮廉价探测（3）> 本轮部分失败（2）> 缓存命中（1）> 无证据（0）保持不变；同档内新增 `evidence_detail_rank`，次序为本轮残缺（4）> 回退失败（3）> 回退跳过（2）> stale 缓存（2）> 新鲜缓存（1）；回退跳过与 stale 缓存同分但分属不同档，实际先后由档位决定。`stale`（缓存命中但仓库元数据已变）与 `cached` 同为缓存档 1 分，不低于普通缓存命中，但同档内排在前面——它的证据可能已经不对。

### 变更

- **回退分支有了自己的状态名**：本轮取证失败回退缓存记 `cached_partial`，本轮因预算跳过回退缓存记 `cached_skipped`。两者的 `evidence_source` 是 `cache`，摘要带自己的 `fetched_at` 与 `fallback_note`，所以 Agent 一定分得清这批证据是本轮新取的还是旧的。`not_fetched` 恢复其本义：本轮与缓存都没有该仓库的任何证据。
- **范围冲突三值补齐**：`references/repository-profiles.md` 原来只写了 `conflicts_with_stated_scope`，没有 `no_stated_scope_conflict` 与 `stated_scope_unparsed`，也没写"需人工确认"的处置。现在补齐三值语义与处置，与 `SKILL.md`、`references/daily-opportunities.md` 一致。

### 验证边界

- 离线回归新增 11 个用例：回退失败与预算跳过的 rank 高于从未尝试过的缓存命中；`stale` 不低于普通缓存命中；五档单调且完整排序键无歧义；`limit=1` 时本轮尝试过但失败的候选不会被从未尝试过的缓存命中挤掉；有缓存但本轮跳过时摘要带 `cache` 来源、旧 `fetched_at` 与 `fallback_note`；`not_fetched` 只在本轮与缓存都无证据时出现。
- 真实每日运行中"回退分支在真实队列里的占比"仍需宿主侧实际调度一次才能确认；本版本只修排序语义，不宣称连续多日效果已验证。

## [0.15.0] - 2026-10-25

### 修复

- **候选携带本轮证据**：每日运行的候选过去对所有条目恒写 `evidence_status: not_fetched`，Agent 拿到的 12 条候选没有一条带证据，只能自己再联网补读。现在状态取真实值（`complete` / `partial` / `cached` / `stale` / `not_fetched`），`evidence_source` 区分本轮取证与缓存命中，`evidence_summary` 给出受长度上限约束的 README、最新 Release 与最近提交摘要，`evidence_fetched_at` 标明取证时间。
- **取证与队列一致**：本轮已取证的仓库现在必定进入候选并排在未取证候选之前；这个优先级不会再被队列内部的字母序重排覆盖。`--limit/--per-project/--per-repo` 上限和轮转公平性不变，已取证优先不等于一个仓库或项目可以占满名额。
- **本轮新证据参与召回**：本轮新取的 README 与 Release 正文在生成候选之前就已接入召回，"新 Release 带来新能力 → 匹配到新组件"这条链路真正成立，召回仍然有界。
- **覆盖披露**：`coverage.watch_coverage.evidence_candidates` 区分"已取证并进入候选""已取证但因队列上限未进入候选"和"候选中携带证据的条数"，没进候选不再等于没变化。
- **范围冲突按真实排除句判定**：旧实现按排除标记切分文本并保留其后全部内容，切片吞进组件自己的正向词汇，让一个 React UI 库也被判成与发布 Skill 冲突。现在只依据组件真实声明的排除短句判定；组件没有可读取的排除短句时给出 `stated_scope_unparsed` 并附"需人工确认"，不再静默当作无冲突。

### 新增

- **组件可显式声明排除句**：组件目录下的 `scope.json`（`{"exclusions": [...]}`）或 `TASKS.md` 的 `declared_exclusions:` 段优先于自动抽取；默认行为仍然完全离线可跑，不需要模型参与。
- **判定依据可见**：候选与画像输出新增 `exclusion_clauses`、`exclusion_source`、`scope_note`，Agent 能看到范围判定所依据的原文。

### 验证边界

- 离线回归覆盖本轮取证仓库进入候选、候选携带 README/Release/提交摘要、未取证候选标记与排序、上限仍然生效、本轮新 Release 产生新召回、覆盖披露四组数字，以及 React UI 不再误报冲突、真实排除句仍然触发冲突、无排除句组件的未解析状态与显式声明机制。
- 真实每日运行的覆盖效果需要在宿主侧实际调度一次才能确认；本版本只提供计数与披露，不宣称连续多日效果已验证。

## [0.14.2] - 2026-10-25

### 修复

- **运行包不可读时不再静默成功**：准备阶段运行包损坏（JSON 解析失败）或格式异常（顶层不是 JSON 对象）时，此前会提前返回、**跳过新鲜度判定**，于是 `stale_run` 恒为 `False`、`run_age_hours` 恒为 `None`，候选数按 0 计又让结局落进 `silent` 分支——"长时间停机 + 运行包损坏"变成零警告的静默成功。现在：
  - 新鲜度判定**移到可读性检查之前**，用文件 mtime 判定（内容损坏时 `generated_at` 不可得），因此损坏的运行包同样会被判过期；
  - 不可读/格式异常的运行包按"没有有效运行包"处理（与过期、缺失同口径）：显式警告、候选数按 0 计、**不得走 silent 分支**、无研判证据时判 failed；
  - "本轮边界"回退到文件 mtime，使本轮之后新出现的未研判条目仍被计入统计，而不是因为 `run_at=None` 被排除在统计之外；连 mtime 都不可读时显式披露边界失效（`facts.run_boundary_known=false`）。
- **CHANGELOG 的 run_id 表述与实现对齐**：原文写"过期租约被接管时分配新 run_id"，实际行为是**同 owner** 接管自己已过期的租约且未传 `--run-id` 时同样保留原 run_id；只有**其他 owner** 接管过期租约时才分配新 run_id。SKILL.md 同步对齐该口径。

### 验证边界

- 离线回归覆盖：损坏运行包、格式异常运行包、损坏运行包 + 本轮新增未研判条目、显式 `silent` 被拒、边界不可判定时的显式披露；并回归"有效新鲜运行包仍可静默""有效过期运行包仍 failed""无运行包仍 failed""`--max-run-age-hours` 仍可覆盖"。真实宿主每日调度仍未在本仓库启用：没有宿主侧连续多日的真实回执就不宣称"每天已运行"。

## [0.14.1] - 2026-10-25

### 修复

- **`--outcome auto` 不再被参数解析拒绝**：`receipt` 的 `--outcome` 增加 `auto` 取值，与不传该参数等价（按本轮事实自动判定）。此前文档给出的 `--outcome auto` 会触发 argparse invalid choice 并以退出码 2 结束，直接打挂线上每日线程的执行指令。
- **显式 `--outcome judged` 也须过事实校验**：judged 结局必须由正向证据支撑（本轮写出反馈卡，或队列条目真实变为 judged），且不存在队列损坏等失败事实；否则降级为 failed 并在 `errors` 说明原因，不再生成与事实矛盾的 "本轮写出反馈卡并完成对账"。显式 `failed` 始终保留（Agent 主动报错是合法意图）；显式 `silent` 继续要求完整正向证据。
- **运行包新鲜度校验**：准备阶段运行包 `generated_at` 超过 `--max-run-age-hours`（默认 24 小时）时，本轮按"没有有效运行包"处理——候选数按 0 计、旧运行包之后的卡片不计入本轮 `cards_written`、该运行包不作为本轮边界，并给出显式警告与错误。长时间停机不再被记成零警告的静默成功。
- **租约隔离失败不再销毁原始损坏内容**：损坏租约的隔离改为改名保留，必要时先复制再删；两种隔离路径都失败时拒绝获取租约（`LeaseError`，CLI 退出码 1），损坏原文原样留在原位。此前注释声称"文件保持原样"，实际却用新租约覆盖了损坏内容。
- **同 owner 续租保留 run_id**：未显式传入 `--run-id` 的同 owner 续租保留现有 run_id（原 run_id 因此仍可用于 release）；显式传入新值时按新值更新并在 `notes` 说明运行 ID 切换。同 owner 接管自己已过期的租约同样保留原 run_id；只有**其他 owner** 接管过期租约时才分配新 run_id。

### 验证边界

- 离线回归覆盖 5 项缺陷的复现路径：`auto` 的 CLI 退出码、显式 judged 的两种复现（空目录、损坏队列）、旧运行包场景、隔离失败时原文保留、run_id 保持。真实宿主每日调度仍未在本仓库启用：没有宿主侧连续多日的真实回执就不宣称"每天已运行"。


## [0.14.0] - 2026-10-24

### 新增

- **每日闭环三件套**：`auto_discover.py reconcile` 离线重读 `feedback/` 与研判队列，把有反馈卡的条目标为 judged 并披露积压；`receipt` 写 `runs/<ts>.receipt.json` 区分 judged / silent / failed，silent 需要正向证据；`lease` 用 `auto-opportunities/lease.json` 保证同一状态目录只有一个执行者消费队列，过期租约可接管、释放只删自己持有的那一份。三个命令全程离线。

### 验证边界

- 离线回归覆盖写卡后立即对账、无卡不置 judged、租约互斥与过期接管、损坏租约与队列的显式降级，以及 silent/failed 判定。每日调度仍未在本仓库启用：没有宿主侧真实触发回执就不宣称“每天已运行”。

## [0.13.2] - 2026-10-24

### 新增

- **请求级预算**：`--request-budget` 为单轮 GitHub GET 硬上限，超出即拒绝并计入 denied 统计；`coverage.watch_coverage.request_budget` 披露已用次数、分类型用量与是否耗尽。
- **廉价探测档**：`--cheap-budget` 按一次 GET 只读最新 Release，为大收藏量提供背景轮巡覆盖；廉价探测不会覆盖已有的完整 README/提交证据，只更新 Release 字段并保留原证据。

### 验证边界

- 覆盖周期仍需按宿主实际请求预算换算：例如 799 仓若 30 天覆盖，需要每天约 27 次有效 GET（廉价档），本版本只提供计数与披露，不承诺覆盖周期。

## [0.13.1] - 2026-10-24

### 新增

- **实现摘要进入动态目标画像**：每个 Skill 有界读取最多三个入口脚本/参考文档摘录，把仅在实现中出现的真实能力（如 `transition_timeline`）纳入召回，并保留可回查路径；读取失败、截断和“无可识别能力”显式提示。
- **排除边界按概念生效**：description/TASKS 中的“不承担配音/口型”等排除条款会把同义概念整体从正向召回移除，但仍保留原文供范围预警；静帧角色 Skill 不再因 voice/lipsync 同词误召回。

### 验证边界

- 回归覆盖实现摘要新增能力、排除条款不反向扩召回；真实套件扫描耗时仍显著高于纯文档扫描，调度侧需在 Task-002 的预算中纳入该成本。

## [0.13.0] - 2026-10-24

### 新增

- **能力方向级机会**：候选身份拆为稳定 `candidate_key` 与可变 `snapshot_revision`；从带锚点的 Release/README 行提取能力线索，Release 新增能力可独立于旧 README/元数据召回新的本地组件方向。反馈升级为 `opportunity-card/1.1`，带 `capability_key` 时默认按 `(组件, repo_id, capability_key)` 抑制，也支持显式整仓/组件作用域；旧 1.0 卡不改写并按保守整仓口径兼容。
- **持久公平研判队列**：`--write` 保存 pending/shown/judged/stale、首次发现、展示次数与修订快照；未反馈不标完成，组件按轮转获得展示，仓库撤销 Star 保留 stale 审计记录。输出待研判规模、最老积压、预计周期和饥饿组件；损坏队列保留原件与备份，不以清空恢复。
- **时效与已用来源优先**：收藏元数据变化可在无证据缓存时进入变化优先；本地 `reference-library` 已固定引用的仓库进入 used 通道；focus 不再排在真实元数据变化之前。watch 状态记录 repo_id/repo_revision，便于改名对齐与覆盖披露。

### 修复

- 机会卡写入改为锁内原子替换，避免撕裂反馈文件；文件名包含 repo_id 与作用域，但反馈索引始终按内容读取，不依赖文件名。
- 候选排序使用队列冷却/展示年龄与组件轮转，替代每轮纯词面排序截断；同仓多组件不会让前几个组件长期占满队列。

### 验证边界

- 离线回归覆盖方向级召回、方向反馈不误压其他方向、旧整仓反馈、队列持久轮转/损坏恢复、Release 新能力与预算轮巡。30 天覆盖仍是容量规划口径，取决于宿主请求预算；本版本尚未实现 cheap/deep 两档 API 探测，也未启用每日调度。

## [0.12.0] - 2026-10-23

### 新增

- **收藏有界轮巡**：普通收藏无需登记，全部可进入 README/Release/HEAD 轮巡；至少一半预算给最久未检查项，其余优先新关注、focus 和相关更新。focus 是优先级，保留未匹配组件的检查汇总；逐轮披露已查、待轮巡、失败与缺失范围。
- **组件级机会与差异证据**：同一组件与仓库共用一个候选及反馈入口，focus 不创建聚合 `"*"` 决策；不同组件独立抑制和重评。区分上次观察→本次的增量和本地固定→本次的差距；按需抓固定 commit 间的有界文件 diff。已有参照库优先读取 manifest，保留其版本及维护归属。
- **组件范围预警**：读取本地 Skill 声明的排除条款，只比对该上游实际相关能力，用于提示进一步核查，不当作适用性判断。

### 修复

- 在任何取证前保存基线，避免刷新覆盖使真实变化消失；仅 HEAD 改变时计算已观察提交集合差，不把旧提交当新增。
- 已研判项目仍可轮巡，Release-only 更新可重开；具体组件反馈可抑制，目标修订改变独立重评。证据缺失/失败不冒充无变化，坏 focus 状态降级可见且保留普通发现。
- 画像补读最新 Release，与每日链统一内容修订格式；部分画像明确不可作完整证据比较。画像不自动生成反馈，须经机会卡显式记录判断。

### 验证边界

- 离线行为回归覆盖真实组件反馈、Release-only 跨轮重开、取证预算与轮换、基线保留、无关范围正例、坏状态降级、证据未知、manifest 快照、两种比较基线及 diff 截断。每日 Agent 继续负责语义研判与最小实验，不自动执行上游代码、移动组件固定版本或启用调度；连续多日价值与多轮语义稳定性不由本版本声明。

## [0.11.0] - 2026-10-23

### 新增

- **重点项目画像**：新增 `repository_profile.py profile`，用 GitHub API 有界读取元数据、递归树、README、Skill 单元和依赖声明，识别仓库形态、能力线索、媒体/代码比例、许可证风险，并按领域概念匹配本地 Skill。画像同时扫描本地套件的 `reference-library/sources/`，命中时报告既有快照路径、固定 commit 与上游差异，避免重复克隆。API 失败返回上一次完整画像并标 partial，树截断和取样边界显式可见。
- **重点仓库 focus**：支持 add/list/remove 少量重点仓库，记录关注原因；它是人工优先级清单，不改变每日召回或反馈抑制，也不把用户套件退回逐项目手工登记。
- **有界源码包**：显式 create/status/update 固定 commit 的 depth-1 blob-filtered non-cone sparse checkout。create 先按 Git tree 估算所选路径及仓库根文件，拒绝超预算或不存在路径；失败清理半成品目标目录，status 只读报告远端差异，update 拒绝脏现场并保留 previous_commit。不安装依赖、不执行上游 setup、不复制资产进公开仓库。API 刷新失败时返回上一次完整画像并明确 partial，不把旧数据伪装成本次新证据。

### 验证边界

- 真实 `lemomo-ai/lemo-opuscar` API 画像确认其为 Skill-backed runtime/repository：2 个 Skill 启动文档、1056 个代码/文档文件、402 个媒体资产、8 个依赖声明、97 个脚本；推断能力含 canvas 渲染、FFmpeg 合成、字幕、TTS/voice、音乐、混音与风格系统。本地优先匹配 legal-video、code-video、voice-craft、code-livephoto。
- 画像命中 `code-video` 参照库已有快照（固定 `b65efe6ea393fdc71212898ea4c57c754cfefa46`），因此不再建议重复克隆，并报告其与上游 head `3961ddb3d24d8876e0e2754f7790d66908acee51` 不一致。
- 直接生产采用仍是 `needs_review`：需要上游生产契约与本地等价物对照、有界样例和资产许可核查；画像本身不产生任何仓库专属结论。

## [0.10.1] - 2026-10-23

### 修复

- 恢复主目录在途经验，不覆盖 0.10.0 动态发现能力：GitHub 搜索端点单次报错不当作 0 命中，原样重试后再判定；owner 404 先 GET `users/<owner>` 分流整体错读与真实用户；穷尽搜索路线后报告已试范围和用户侧取证位置；Star PUT 后回读失败先等待重试；报告前逐输入核对处置覆盖，追加输入沿用同一映射账本。
- 视觉消歧手册补充整 token 错读、截图缩写、0 公开仓库、跨平台 ID、极小刷星壳警告与候选互证规则；OCR 名义完全命中但证据异常时不自动 Star，交给用户确认。

### 来源与验证边界

- 来源：legal-skills 主目录 261023 在途 dirty 材料，非本轮新发明；`auto_discover.py` 现有离线/行为回归保持不变，未验证 GitHub API 网络抖动场景。


## [0.10.0] - 2026-10-22

### 新增

- **动态项目发现**：`auto_discover.py projects` 读取同仓与已安装套件的直接 Skill 目录，真实路径去重，当前任务摘录与逐文件哈希绑定目标；Git 活跃度限定每个 Skill 路径。`research --project` 自动发现已安装目标，显式 profile 作为可选补充，失效引用继续拒绝。
- **每日准备入口**：`auto-discover --refresh --fetch-evidence --write` 使用现有 gh 认证读取完整收藏，有限抓取 README、Release 正文与提交摘要；保留前次完整证据、未知/过期/截断/部分失败与首次基线边界。默认离线，联网与本地写入均由显式参数触发，运行目录可用 `--data-dir` 指定。
- **Agent 研判交接**：新增每日机会流程和宿主提示模板，先核目标既有能力再产机会卡；允许无机会、拒绝与暂缓，无需额外模型 Key，不启动常驻线程，不自动执行上游代码或修改目标 Skill。

### 修复

- 首版候选将整仓 Git 活动计入每个 Skill、将“近30天有提交”当成无条件重开理由；改为路径限定历史及目标内容/实现、上游修订绑定的反馈抑制，支持真实 repo id 改名对账、最新决策与到期复查。Release/README/HEAD 的 `evidence_revision` 变化可在仓库元数据不变时重开有限取证；独立 Git Skill 的实现提交也计入目标修订。
- 中英概念用于候选召回，显式“不承担/不要用于”不再作为正向需求；当前任务之外的历史/DONE不冒充需求，采样前总量与截断独立记录。
- 修正 SKILL.md 的根 AGENTS 相对引用；查询/机会记录可共用指定私有状态目录。

### 验证边界

- 离线行为回归覆盖路径限定历史、套件链接去重、中英匹配、目标变化/重复反馈、Release 单独变化的跨轮重开、无日期暂缓次日复查、独立 Git Skill 实现提交、完整抓取失败保留、跨账户拒绝、真实写入口、CLI退出码。真实本地套件/收藏已跑准备与反馈重跑；不将一次执行或静态扫描扩大为连续多日效果与多轮语义稳定证明。

---

## [0.9.0] - 2026-10-16

### 新增（B 单权威写入口协议：R9 收敛后的架构收口，双仓同步 Hermes star-board 0.8.0）

- **`StarTracker.SNAPSHOT_WRITER_PROTOCOL = 2`**：声明 `save_latest` 可作为 `original_latest.json` 的**唯一写入口实现**——star-board 插件读到协议 ≥2 即把 sync/unstar/translate 的全部写入路由给 `save_latest`，flock + 锁内 timestamp CAS + 前向合并 + fail-closed 收敛到技能侧一处实现（此前两仓各持一套锁/复检/代际推进逻辑）。协议缺失/过旧的技能（≤0.8.7）插件自动走原 R9 直写回退，行为不变。**注意**：唯一写入口 ≠ 单一常驻写进程——技能 CLI 与多个插件进程仍并发调用它，flock/CAS/冲突/公平性边界不因此消失
- **协议 2 完整输入合同**（上游 UA:GSM-B-SINGLE-WRITER-261016 复审 B1/B3/B4 返修后冻结）：
  - a) **双形态规范化**：`owner`/`license` 接受 dict（GitHub 原始对象）或 str（v2 快照行）；`is_fork`/`is_archived` 接受原始键 `fork`/`archived` 或 v2 键——v2 规范化行往返不降级。上游 B1 反例：插件把 `_load_projects` 读出的快照行原样写回，旧实现把 str owner 当非 dict 置 null、无 `fork` 键置 false
  - b) **`normalized_rows=True` 直通**：输入已是 v2 行时，未列入已知映射的插件扩展字段（`category`/`value`/`avatar_url`/`has_new_release` 等）原样直通；raw 输入路径不受影响（仍剥离未知键）。`local_fetched_at` v2 行有则保留（插件写入不是重新抓取）
  - c) **`lock_timeout` 显式参数**：调用方传超时，不再临时改 `lockutil._DEFAULT_TIMEOUT` 全局（上游 B4：两次直接并行调用的 finally 还原会把全局泄漏成错值——"同值无竞态"断言撤回）
  - d) **zh/_lite 直通**：`description_zh`/`tags_zh` 输入有值则写入；**`_lite` 缺省/非 bool 写 None 而非 False**（上游 B3：False 是合法显式值，写死 False 让前向合并无法回填旧 `true`——技能 CLI 全量写会把用户已标 `_lite=true` 的行冲成 false）。显式 False 保留
- **跨仓 runner 模式判别**：`tests/r3_dual_process_check.py` 插件子进程经 `GITHUB_STAR_BOARD_DATA` 指向**被测技能**（此前加载机器上已安装技能，版本不受控），并按插件 `_save_authoritative` 实际调用计数回执写路径——被测技能协议 ≥2 时要求 `single-writer` 否则 FAIL。**判别力**：新技能+新插件 40/40 PASS；新技能+旧插件(ee3f9dd) 0/40 → `no-routing` FAIL；旧技能(e9445e14)+新插件 → `fallback` PASS（混配不降级）
- 测试：`test_batch_b.py` `[B]` 段 30 项（协议常量 / zh 直通 / B3 矩阵：新行缺省→None、旧 true+缺省→true、旧 true+显式 False→False、非法→回填 / B1 raw 形态不变+v2 往返保真+直通+二次往返幂等+无 flag 行为 / B4 lock_timeout 生效且不触碰全局）：136/136；`test_batch_a` 40/40。**突变红检**：回退双形态+直通 → 5 项+真实翻译消费者红；回退 `_lite` None→False → 2 项红

### 边界（NOT_VERIFIED / 诚实声明）

- 负控（R9 旧插件 + 新技能）交错下数据完整性同样成立——B 的价值是**消除第二套写者实现**（单锁/单 CAS/单规范化），不是修复一个已观察到的丢失
- B 路径在真实部署激活需两仓都采用：技能 ≥0.9.0 **且** 插件 ≥0.8.0；任一侧旧版即回退 R9 直写（兼容但非单写入口）。采用、Hermes serve 热重载分别核，不以 MERGED 代替
- 协议 2 未开放任意未知字段的无约束写入：直通只在调用方显式 `normalized_rows=True` 且输入来自权威快照行时发生

## [0.8.7] - 2026-10-16

### 修复（R9 = 上游 R5R8 复审返修，方案 C 有界收敛）

- **G1 接活 CAS**：`init_command`/`check_command` 传 `base_timestamp` 到 `save_latest`——上游反例「插件提交后技能旧读覆盖不被拦」现被 CAS 拒；配合 Hermes H1（插件 bump timestamp），跨仓写者代际检测真正生效（跨仓 runner 实测 conflict=1 → 旧读被拒、终态保留全部成功条目）
- **G3 flag 收窄**：`GSM_ALLOW_UNLOCKED_WRITE=1` 仅放行无 fcntl 平台——超时/打不开锁时无论 flag 与否一律 fail-closed（上游实测旧实现连活锁都能绕）
- **G4 证据绑定**：tested/adopted 产物须含运行结论结构（exit_code/verdict/tests passed/RESULT/STATUS 模式——会议议程不构成运行证据）；失败指标拒（exit_code≠0/verdict=failed 的回执不签完成）；code_evidence 行号界核验（path:line 不超文件实际行数——999999 虚构行拒）；列表内中文路径不豁免散文规则（合法文件旁夹带不存在中文路径拒）；profile 标量 source_sha256 绑定首个 source_ref 校验
- **G2 runner 完整性**：逐成功操作核终态（非仅最后一次）——上游变异测试「删掉较早成功的 plug/1 仍 PASS」现被检出（判别力验证：注入删除→FAIL）

## [0.8.6] - 2026-10-16

### 修复（R6：上游定向复审 J1 事务协议，gsm 侧）

- **J1a 旧读覆盖（P1）**：`save_latest` 新增 `base_timestamp` CAS 参数——锁内重读当前快照，基线被外部写者推进则抛 `SnapshotConflictError`（fail-closed，调用方重读重试）；并做**扩展字段前向合并**：`description_zh/tags_zh/_lite/reason/matched_keywords` 等插件产物在全量快照重写时保留（按 full_name 对齐，仅本方无值时从前值补）。技能 init/check 走全量远端快照语义（不传 base_timestamp），前向合并保证插件确认条目不丢；上游 `locked_stale_skill_write` 反例（插件确认被旧读覆盖）现被 CAS 拒
- **J1b 超时不得绕过互斥（P1）**：`lockutil.write_lock` 超时/无 fcntl/锁不可开一律抛 `LockUnavailable`（不再"降级为原子写"继续无锁提交）；`save_latest`/`generate_dashboard`/`quick_export` 三处 fail-closed，超时→拒绝写入、旧数据不变、显式抛错；确需无锁平台降级设 `GSM_ALLOW_UNLOCKED_WRITE=1`
- **J1c runner 假绿（P2）**：`tests/r3_dual_process_check.py` 重写为逐操作结构化回执（ok/conflict/error）——任何意外异常使 runner 退出码非零，覆盖新增/取消/翻译交错并核终态、断言插件 zh 保真与无 limit_truncated；**注入 RuntimeError 判别力验证：被正确报 error 并 FAIL（非零）**

## [0.8.5] - 2026-10-16

### 修复（R5：上游定向复审 UA:GSM-AUDIT-R1R4-REVIEW-261016 gsm 侧返修）

- **F08 证据校验重做（J2，P1）**：`_verify_evidence_paths` 全面重做堵住上游反例矩阵——裸文件名（`run.log`）、目录、布尔/数字、嵌套数组均按类型拒收（此前 `run_evidence: true` 跳过检查）；相对路径以**卡文件目录**为基准（不是 cwd）；符号链接解析到实际目标；URL/状态短词/中文散文不算完成证据，整块无可核验文件时**拒绝**（此前仅 warning）；新增 `_verify_code_evidence` 要求源码证据可回查（`path:line`/commit 哈希，且 `path:line` 的源文件须真实存在——上游反例 `missing/source.py:999 fabricated quote` 被拒）；`_verify_evidence_content` 拒占位/无关文本（上游反例 `unrelated nonempty text` 被拒）
- **F01 补全（J5，P1）**：`--limit` 截断的快照不再标记为完整——`get_starred_repos` 截断时 `complete=False`，`is_snapshot_submittable` 显式拒绝 `limit_truncated` 快照作基线，`check`/`init` 对截断子集放弃保存与取消判定（上游反例：`--check --limit 1` 曾把未抓到的旧条目误判为取消收藏）
- **失效项目引用（J2，P1）**：`star_query research` 新增 `_verify_profile_refs`——profile 声明的 `source_ref`/`paths` 本地路径须存在、`hashes` 须匹配（零/空哈希与不匹配均判失效），失效即拒绝出包（上游反例：引用 `/definitely/missing` 且哈希为零仍返回 `status=ok`）

## [0.8.4] - 2026-10-16

### 修复（R3：上游终审计 F07 写入协议）

- **跨进程写锁（双仓共同协议）**：新增 `scripts/lockutil.py`——`<output>/.gsm-write.lock` + `fcntl.flock(LOCK_EX)` 排他锁，`save_latest`/`generate_dashboard`/`quick_export` 读-改-写全程持锁，闭合 mtime 复检与提交之间的 TOCTOU 竞隙（上游终审：真实双进程反例中技能新增被插件旧读覆盖）；star-board 插件用同一锁文件与同名协议；锁超时（默认 10s）降级为原子写并告警；无 fcntl 平台降级为 no-op
- **真实双进程交错验收**：`tests/r3_dual_process_check.py`——技能写者与插件写者两真实进程、25 次读-改-写交错，验收最终态为双方并集；**判别力对照成立**（禁用锁时技能侧 0 条全丢 → FAIL；持锁时并集 → PASS）

## [0.8.3] - 2026-10-16

### 修复（R1：上游终审计 UA:GSM-AUDIT-ABCD-FINAL-261016 返修）

- **机会卡证据实质校验（F08 P1）**：tested/adopted 的 run_evidence/adoption_evidence 中凡形如本地路径的值必须真实存在且非空——虚构运行产物/验收回执不再仅凭字段存在过关（空文件同样拒收）；URL 形态离线不可核验降级为警告；无任何可核验路径时提示降级为 experiment_proposed
- **min_stars/ignore_repos 实际消费（§6 缺口）**：`common.assess_value` 接入两项配置——星数低于 min_stars 判 low；ignore_repos 名单命中（大小写不敏感）判 ignored（显式忽略不参与评级）
- **文档漂移三处（§6 缺口）**：`--days 7`→`--report-days 7`；`.env` 复制位置改为 `assets/.env`（与 main.py 实际加载路径一致）；Python 声明 3.8+→3.9+（与 `tuple[...]` 类型注解一致）

## [0.8.2] - 2026-10-16

### 修复

- **技能端写入原子化（批次 D 并发验收遗留卡）**：`save_latest`（original_latest.json）、`dashboard_generator.generate_dashboard`（data.js/dashboard.html）、`quick_export.generate_data_js`（data.js）三处非原子 write_text 改为 tmp+os.replace——并发读者（star-board 插件已切权威源读 original_latest）永不见半截文件，写失败旧文件原样保留且无 tmp 残留（D-7 验收抓到的技能端半截窗口根源闭合；插件读侧退避容错保留作双保险）

## [0.8.1] - 2026-10-15

### 新增

- **快照补 repo 数字主键 `id`（D-00 对账发现的缺口闭合）**：`original_latest.json` 的 repos 条目新增 `id` 字段（GitHub 数字主键，改名后保持稳定）。此前 id 只存在于 export 路径的 data.js，快照侧缺失——下游消费者（Hermes star-board 插件 sync 以 id 为主键）无法用快照锚定改名仓库，会把改名误判为新仓库。消费方应以 id 为主键、full_name 为展示名。附加字段向后兼容，schema_version 维持 2

## [0.8.0] - 2026-10-15

### 新增

- **Agent 查询接口（批次 B，审计 §3 落地）**：新增 `scripts/star_query.py`，五个只读命令——`recent`（按真实 starred_at 时间窗列新关注，未知/非法时间单独归 unknown_time_items 不冒充）、`interests`（可比窗口的主题计数与 delta，无分类数据明确返回 needs_analysis 不暗中调模型）、`match`（项目需求关键词召回，分数只是召回依据）、`evidence`（单仓库缓存证据包，缺缓存显式 missing）、`research`（组装供 Agent 分析的最小候选+证据包）。统一 JSON envelope（schema_version/account_id/snapshot_id/status/coverage/warnings/errors），stdout 只写 JSON、日志走 stderr、失败非零、partial 显式标注
- **显式联网取证 `evidence-fetch`（审计 §2「README 证据」回迁 / §3「取证与查询分离」）**：抓取仓库 meta/README/最新 Release 写入 `output/evidence/<owner>__<repo>/`——README 记录 blob sha 证据锚点、超限截断显式标记、原文权威不翻译；`evidence` 缓存导出升级为含 README 摘录/repo 元数据/Release/抓取时间/新鲜度（过期标 stale 并建议重取）
- **机会卡与采用反馈（批次 C 核心，审计 §4 落地）**：新增 `scripts/opportunity.py`——机会卡七字段必答校验（signal/target/evidence/gap/hypothesis/experiment/decision）、decision 状态机（tested 必须带 run_evidence、adopted 必须再有 adoption_evidence，无证据只允许 researched/experiment_proposed）、gap 六值枚举（含「已有等价能力」合法结论）、反馈持久化到 output/feedback/、拒绝抑制查询（同候选同方向默认跳过，新 repo revision 允许重新评估）
- **项目登记**：`output/projects/<id>.json`（project_id/capabilities/needs/constraints），match/research 对齐项目需求；未登记时 match 退化通用召回并警告

### 修复

- **envelope 合同违规**：interests 调 `_load_categories` 时其内部警告 print 会混入 stdout 污染 JSON（stdout 现重定向到 stderr）
- **interests 静默冒充**：分类文件不存在时此前回落内置默认分类继续计数（把「没有你自己的分类数据」伪装成分析结果）——现在明确返回 needs_analysis
- **同秒反馈覆盖丢数据**：opportunity record 的文件名时间戳精确到秒，同候选同秒两次反馈互相覆盖——改毫秒时间戳+冲突递增序号

### 改进

- **分类匹配算法收敛（审计「分类/导出分叉」收口）**：`common.match_categories` 成为唯一评分实现，quick_export 多标签导出与 star_tracker 在线单分类选择（=多标签首个）共用同一规则——同一仓库两条路径不再可能评出不同分类

### 技术优化

- 离线回归套件 `tests/test_batch_b.py`：65 用例覆盖五命令 envelope 合同、partial 警示、needs_analysis 拒绝、召回截断、证据缺失标记、未登记项目指路、机会卡全字段拒绝矩阵、tested/adopted 证据红线、拒绝抑制与 list 过滤、evidence-fetch 取证闭环（mock 网络：blob_sha/截断/404 分支/陈旧缓存）、算法收敛对齐（单分类=多标签首个）；批次 A 套件 33 用例无回归
- **真实 CLI 全链路验证（批次 A 验收标准「真实 CLI 正反例通过」）**：真实账户完整跑通 init（775 仓完整快照 complete=True）→ check（0 新增/33 更新/完整保存）→ recent（7 天窗 34 个）→ interests（30 天 142 vs 前 30 天 7，纯时间数据复算）→ match（5 命中+截断可见）→ evidence-fetch/evidence（blob_sha 锚点+新鲜度）→ research（code-video 需求召回 3 真实候选）→ opportunity validate/record/list/suppress 闭环

## [0.7.0] - 2026-10-15

### 修复

- **F01 快照完整性守卫（严重）**：`get_starred_repos` 分页失败不再静默返回子集——抓取状态记录在 `self.last_fetch_meta`（complete/failed_pages/账户/时间戳/limit 截断标志）并写入快照 `snapshot_meta` 字段；`--check`/`--init` 在抓取不完整且已有旧快照时**自动放弃保存**，部分数据不再被误判为「用户取消收藏」而覆盖基线；`--export` 允许部分数据展示但显式警告；无元数据的 v1 旧快照加载时标记「完整性未知」
- **F03 三断点（严重）**：① `generate_report` 里 `load_latest(username)` 多传参数的 TypeError（改为 `load_latest()`）；② 分类 schema 两口径不一致——`generate_categories.py` 写根对象 `{categories:[...]}` 而加载方按裸列表遍历（`_load_categories` 现两种格式兼容）；③ AI 摘要引用未定义的 `HAS_OPENAI`/`OpenAI`（模块顶部 try/except import + 可选依赖降级标志，未安装 openai 自动用基础摘要）
- **批量 Star/Unstar 计数器崩溃**：`batch_star`/`batch_unstar` 的 `failed` 初始化为列表却做 `+= 1`，任何一次失败即 TypeError（改为整数计数）
- **时区 naive/aware 相减崩溃**：`cleanup_stale_repos` 用 UTC aware 时间减 naive `datetime.now()` 直接 TypeError（统一 `datetime.now(timezone.utc)`；`get_recent_commits` 的弃用 `utcnow()` 同步替换）
- **版本对比名实不符**：`get_version_diff` 此前只取最近 20 条 commits 加 compare_url，未做真实版本比较（改用 GitHub compare API，返回 ahead/behind/status 与真实 commits）
- **CLI 交互断点**：`--version-diff` 旧实现把「旧版本」输入当 owner/repo 解析且与核心函数参数错位（重写为非交互式 `--repo` + `--old-version` + `--new-version` 三参数，缺参明确报错）；各子命令返回码规范化（失败返回 1）
- **import-config 只校验不应用**：配置导入此前打印后即弃（修复后持久化到 `output/user_settings.json`，`assess_value` 实际读取 value_keywords/阈值）
- **摘要文件头荒谬表达式**：`--init --summarize` 写 `tracker.get_readme.__self__` 当生成时间（改为真实时间戳）；摘要/报告输出路径锚定技能 `output/` 目录，不再随 cwd 漂移

### 改进

- **Dashboard「我的 Star 时间」统计口径（F02）**：`starred_at` 缺失时不再回退用 `updated_at`（仓库更新时间）冒充 Star 时间，也不再计入「3 年+」桶——新增独立「未知时间」桶（star/activity 两个面板都有 chip，可筛选）；未来日期与非法日期串同样归入未知
- **Dashboard innerHTML 注入面**：新增 `escapeHtml`，仓库自述文本（full_name/description/topics/owner 等）拼入 innerHTML 前统一转义
- **分类/导出分叉收敛**：新增 `scripts/common.py` 共享价值评估（在线导出与 quick_export 的关键词集/阈值此前不一致，同一仓库两条路径可能评出不同价值）
- **依赖防护**：requests 硬缺失时输出安装提示并退出（不再裸 ImportError）；pyyaml 缺失给出清晰提示与降级路径；`requirements.txt` 补上此前遗漏的 `pyyaml`；`_load_categories` 同时清掉 `get_categories_map` return 后不可达的死代码
- **文档-实现对齐**：SKILL.md 删除不存在的 `--weekly` 参数示例（改为 cron 指引）、修正「配置复制到 ~/.github-star-manager/」的错误描述（实际在技能 `output/`）、修复 SKILL-GUIDE.md 死链（指向 skill-lint 唯一维护源）、新增数据完整性保障章节与 version-diff 用法

### 技术优化

- 离线回归套件 `tests/test_batch_a.py`：13 项用例覆盖 F01 守卫（部分抓取不覆盖基线/无旧快照允许建基线/旧 v1 快照标记未知）、F03 三断点、批量计数器、时区、分类双格式加载、价值配置读取、version-diff 参数校验、Dashboard unknown 桶与 escapeHtml（node --check + 冒烟断言）

## [0.6.8] - 2026-10-13

### 新增

- **Owner/Repo 视觉消歧手册（截图/视频帧输入专用）**：新增 `references/owner-repo-disambiguation.md`，沉淀从 50+ 张抖音/小红书截图提取 GitHub 仓库时实测的 OCR 误读消歧经验：5 类高频失败模式（整 owner 完全错读、owner 前缀/中段缺失、字母形态相似漂移如 l/i、f/t、0/o、README 迁移公告致 archived 仓库返 404 而非 301、截图只露目录名）对应 7 条消歧规则、完整消歧流程（变体生成→repo 名精确搜→README 迁移公告→语义锚定→姊妹项目互引）与 3 条「不要做」清单
- SKILL.md §2 追加「截图/视频帧输入专用」入口规则：OCR 直读 owner/repo 404 时**不**判定「找不到」，先按手册做视觉消歧，再走同名候选消歧

## [0.6.7] - 2026-10-06

### 改进

- **对话模块消歧经验扩充（模糊线索推理子规则入 SKILL.md）**：原"仓库发现与智能匹配"步骤只覆盖了"内容里含 GitHub URL / 半截 URL / 完整项目名"三类有显式锚的发现路径，对**用户口述零散线索（项目主题词 + 创建时间窗口 + 用户名片段，无任何完整 owner/repo）**没有可操作判据——而实测中此类请求 GitHub 站内搜索常因关键词含 OCR 噪声、用户名被拼写截断、过长关键词串而 0 命中。新增三步推理协议：① 拆解口述线索为可枚举字段（主题关键词、创建时间窗口、用户名片段、其他外联候选）；② GitHub Search API 多条件缩范围（关键词 OR/AND 顺序：先粗后细，长串拼接必 0 命中），时间窗口比关键词更重要；③ 候选消歧走原有证据链（亲授全称 > 语义锚定 > 衍生排除 > 创建时间匹配 > Star 数量级仅参考），但本场景无亲授/截图，所以三条验收（`created_at` 落窗口内 ±3 天、`description` 含线索关键词、owner 名含用户片段前缀）同时满足才定为唯一，候选命中但创建时间偏离超 ±5 天与用户核对或放弃
- **口径统一**：本规则与"同名候选消歧"复用同一证据链（亲授全称 > 语义锚定 > 衍生排除 > 版本/创建时间 > 数量级），仅在"内容来源名"维度展开：本规则是**口述零散线索**而非**截图/帖子完整项目名**——前者需要先按字段拆解生成候选列表，后者直接进消歧

## [0.6.6] - 2026-09-24

### 修复

- **导出脚本网络重试加固（重要）**：`star_tracker.py` 全部 14 处裸 `requests.get/put/delete` 改走新增的 `_request_with_retry()` 封装——指数退避重试（2s 起步、60s 封顶、最多 8 次），覆盖网络异常（ProxyError/RemoteDisconnected/Timeout 等）与 429/5xx 状态码，429 尊重 `Retry-After` 头。事故背景：全量导出 673 仓（约 2000+ 次请求）在代理环境下连续两晚失败——首次 HTTP 503 隧道错误（处理到 multica-ai/multica 时）、次次 `RemoteDisconnected`，裸调用一次即崩，长窗口任务必折。修复后全量导出 681 仓一次通过、零失败
- **导出产物路径不再随 cwd 漂移**：`main.py` 导出 Dashboard 与 config 原写入相对路径 `output/`，从其他目录（如仓库根）启动时产物散落工作区、污染共享仓库（实测：`scripts/output/` 出现 data.js/dashboard.html 两个 untracked 脏文件）；现统一锚定技能自身 `output/` 目录（`StarTracker.CACHE_DIR`，已被 .gitignore 覆盖）。`dashboard_generator.py` 模板查找同步从相对路径改为锚定技能目录，否则非技能根目录启动时永远走简化模板

### 改进

- **对话模块消歧经验扩充（3 条实战模式入 SKILL.md）**：① owner 拼写修正——截图直读 owner 404 时先怀疑 OCR 误读，按 repo 名搜索锁定真身并用星数量级与截图侧栏数字互证（实测 webadderalorg→webadderallorg/Recordly）；② 社交账号名 ↔ GitHub owner 互证——博主昵称与 owner 名的派生关系作中优先级佐证（实测：耳朵→erduo1998-cell、姚老师→yaojingang、文森特→Vincentwei1021）；③ 改名仓库识别——旧名 404 时查 API 301 重定向，返回的 full_name 即新名，已在库则跳过（实测：erduo-hyperframes-broll→erduo-broll-loop-engineering）
- SKILL.md Dashboard 使用说明同步产物路径变化

---

## [0.6.5] - 2026-09-23

### 改进

- **消歧协议重排（重要）**：证据优先级明确为「来源亲授全称 > 语义比对 > 排除规则 > 版本轨迹」，Star 数量级从第 1 位降为第 5 位仅参考信号、永不单独定论。实测反例：taste-skill 同名的 Leonxlnx 版 8.9 万⭐ 比目标 senlindesign 版（366⭐）高两个数量级，若按旧协议"数量级快筛"会 star 错；实际靠语义比对 + 作者评论区亲授全称锁定

### 新增

- **评论区/回复作为提取源**：作者在评论区亲授的 owner/repo 全称是最高优先级证据，优先于一切启发式消歧
- **半截 URL 补全策略**：owner 确定而 name 截断（如 `mcncarl/jianyi…`）时，列该 owner 名下仓库按名称前缀 + description 语义匹配补全（实测：jianyi…→jianying-headless，yichen…→yichen-skills）
- **批量 star 执行模式**：一次内容提取出多个仓库时循环"查重→star→回读"，单仓失败不阻断，最后汇总成功/跳过/失败

### 背景

四连 star 实战（taste-skill、jianying-headless、yichen-skills、hypit）中，数量级启发式首次遇到同名高星反例，暴露 0.6.4 协议的优先级缺陷；同时半截 URL 补全、评论区提取、批量执行三种实战模式均未成文，本次一并固化。

## [0.6.4] - 2026-09-23

### 新增

- **同名候选消歧协议**：社交内容（截图/帖子）常只给项目名，同名候选多为 fork/搬运/衍生项目。对话模块新增四步锚定：Star 数量级判别（原仓库通常高 1–2 个数量级）、图片语义锚定（截图功能场景与候选 description 比对，而非只提取项目名文字）、衍生仓库排除（后缀/自述"基于上游"）、版本交叉核对（内容提到版本号时查 releases/tags）
- **消歧兜底**：候选无法唯一确定时不凭猜测 star，列出候选与判断依据请用户确认

### 背景

实测两起截图 star 案例（mono-color-skill 3250⭐ vs 0~3⭐ 搬运；native-subtitle-quote-image 795⭐ vs 5/7⭐ 衍生）均依赖上述锚定手法锁定原仓库，但原 SKILL.md 仅有一行"上下文相关性验证"，无可操作判据，本次将实战验证过的协议固化。

## [0.6.3] - 2026-09-23

### 修复

- **对话模块 star 命令在 gh 2.83.0 不可用**：SKILL.md 中 `gh repo star owner/repo` 实际报 `unknown command "star" for "gh repo"`（该子命令并非所有 gh 版本都有），改用 REST API `gh api -X PUT user/starred/owner/repo`，幂等且跨版本可用
- **star 结果验证语义**：补充检查是否已 star 的响应语义（HTTP 204 = 已 star，404 = 未 star），并要求 star 后以 GET 回读 204 为完成标准，不以 PUT 退出码为准
- **frontmatter 版本滞后**：SKILL.md version 停留在 0.6.1，与 CHANGELOG 已发布的 0.6.2 脱节，本次一并同步到 0.6.3

## [0.6.2] - 2026-05-10

### 修复

- **description 为 null 时自动重试**：增量同步和首次同步时，对 description 为 null 的项目自动调用 GitHub API 重新抓取最新元数据，同时刷新 language、topics、homepage 等字段（Closes #9）
- **star 变化触发元数据刷新**：检测到新增 star 时，同时刷新该项目的 description、language、topics 等元数据，确保存量项目改名后数据同步更新
- **数据质量日志**：新增 `log_null_descriptions()` 方法，记录哪些项目 description 为 null 并输出到 `output/data_quality.log`，方便排查数据质量问题

### 新增方法

| 方法 | 位置 | 功能 |
|------|------|------|
| `refresh_repo_metadata()` | `star_tracker.py` | 通过 GitHub API 刷新单个仓库的最新元数据 |
| `log_null_descriptions()` | `star_tracker.py` | 记录 description 为 null 的项目列表，写入数据质量日志 |
| `retry_null_descriptions()` | `star_tracker.py` | 批量重试 description 为 null 的项目，自动刷新元数据 |

---

## [0.6.1] - 2026-04-10

### 修复

- **文档路径修正**：环境配置示例统一改为当前目录结构
  - `cp .env.example .env` 修正为 `cp assets/.env.example .env`
  - `pip install -r requirements.txt` 修正为 `pip install -r assets/requirements.txt`
- **配置目录口径统一**：首次复制配置目录统一为 `~/.github-star-manager/`

### 文档完善

- `references/api-guide.md` 与 `references/dev-guide.md` 中的旧名称 `github-star-tracker` 已同步改为 `github-star-manager`
- 开发指南中的测试目录示例改为当前目录 `skills/github-star-manager`

---

## [0.6.0] - 2026-02-28

### 重构（Skill 整合）

| 变更 | 说明 |
|------|------|
| **Skill 整合** | 将 `github-auto-star` 整合到 `github-star-tracker`，统一为 `github-star-manager` |
| **目录重命名** | `github-star-tracker` → `github-star-manager` |
| **模块化设计** | 同一 Skill 包含两个模块：对话模块 + 脚本模块 |

### 新增（对话模块）

| 模块 | 触发方式 | 功能 |
|------|----------|------|
| **对话模块** | 对话触发 | 从内容提取项目并 Star |
| **脚本模块** | 命令行/定时任务 | 同步、Dashboard、追踪、批量管理 |

### 对话模块功能

- 从各种内容来源（URL/截图/文字）中自动提取 GitHub 仓库引用
- 智能匹配：直接匹配 + 按名称搜索 + 上下文相关性验证
- 自动检查是否已 Star，避免重复
- 使用 GitHub CLI (`gh`) 执行 Star 操作

### 删除

- 删除 `github-auto-star` 独立 Skill，功能已整合到 `github-star-manager`

---

## [0.5.1] - 2026-02-14

### 修复（Dashboard UI 问题修复）

| 变更 | 说明 |
|------|------|
| **刷新后默认不显示项目** | 修复默认筛选状态，加载后自动显示项目列表 |
| **标签云不显示** | 修复 `renderTagCloud()` 使用错误的字段，改用 `topics` |
| **Star 时间显示为零** | 修复统计函数未包含 twoyears/threeyears 选项 |
| **时间筛选器不工作** | 修复 `filterProjects()` 使用隐藏 select 而非变量的问题 |

### 增强（时间筛选扩展）

| 变更 | 说明 |
|------|------|
| **新增筛选选项** | 添加"2年"和"3年+"时间筛选选项 |
| **emoji 同步** | 活动标签和 Star 时间的 emoji 保持一致 |
| **默认显示调整** | 将"我的Star时间"设为默认显示标签（左侧） |

### 重构（项目命名）

|  变更  |  说明 |
|--------|--------|
| **项目重命名** | `github-star-tracker` → `github-stars-tracker`（复数形式符合 GitHub 官方命名）|
| **HTML 标题更新** | 页面标题和 H1 标题改为 `GitHub Stars Tracker` |
| **模板文件同步** | 更新 `dashboard.example.html`、`.env.example` 等模板 |

### 模板文件更新

- `assets/dashboard.example.html` - 同步 Dashboard 修复和默认显示
- `assets/.env.example` - 更新标题为 `GitHub Stars Tracker`

---

## [0.5.0] - 2026-02-14

### 新增（数据维度增强 + 双重活跃度筛选）

| 变更 | 说明 |
|------|------|
| **数据字段扩展** | 从 3 个字段扩展到 27 个字段，丰富 AI 分析维度 |
| **starred_at 获取** | 使用认证 API 获取用户 star 的具体时间 |
| **项目更新活跃度筛选** | 按项目更新时间筛选（1周/1月/3月/半年/1年/超1年） |
| **Star 时间筛选** | 按用户 star 的时间筛选，了解近期关注领域 |
| **双维度统计卡片** | 同时显示项目活跃度和 Star 时间分布 |

### 数据字段清单

**基本信息：**
- `full_name`, `name`, `owner`, `html_url`, `description`, `homepage`

**时间维度（关键）：**
- `starred_at` - 用户何时 star 的
- `created_at` - 仓库创建时间
- `updated_at` - 最后更新时间
- `pushed_at` - 最后推送时间
- `local_fetched_at` - 本地抓取时间

**统计数据：**
- `stargazers_count`, `forks_count`, `watchers_count`, `open_issues_count`

**分类信息：**
- `language`, `topics`, `license`, `visibility`

**项目特征：**
- `is_fork`, `is_archived`, `is_template`, `has_wiki`, `has_pages`, `has_discussions`

### 使用示例

```bash
# 重新初始化获取完整数据（27个字段）
python scripts/main.py --init --user cat-xierluo

# 查看 Dashboard（包含活跃度筛选）
open output/dashboard.html
```

### 技术改进

- `save_latest()` 方法重写，保存完整仓库信息
- `get_starred_repos()` 添加 `include_starred_at` 参数，使用 `application/vnd.github.star+json` 获取 starred_at
- Dashboard 添加活跃度统计卡片和筛选下拉框
- JavaScript 添加 `getActivityCategory()` 和 `updateActivityStats()` 函数

---

## [0.4.2] - 2026-02-12

### 新增（输出目录规范）

| 变更 | 说明 |
|------|------|
| **output/ 目录** | 创建专用目录存放运行时生成的文件 |
| **文件组织** | `dashboard.html` 和 `projects.json` 移至 `output/` |
| **gitignore 更新** | 忽略整个 `output/` 目录 |

### 使用说明

运行 `--export` 后，生成的文件位于 `output/` 目录：

- `output/projects.json` - 导出的项目数据
- `output/dashboard.html` - 可视化面板

打开 `output/dashboard.html` 即可查看数据可视化。

---

## [0.4.1] - 2026-02-12

### 修复（目录结构规范化）

- **配置文件散落在根目录** → 移至 `assets/` 目录符合 SKILL-GUIDE.md 规范
- **文档路径引用错误** → 更新 SKILL.md 和 CHANGELOG.md 中的路径

### 变更内容

- 移动 `dashboard.example.html` → `assets/dashboard.example.html`
- 移动 `projects.example.json` → `assets/projects.example.json`
- 移动 `categories.yaml` → `assets/categories.yaml`
- 移动 `tags.json` → `assets/tags.json`
- 更新 `scripts/main.py` 中的模板路径引用
- 更新 `SKILL.md` 配置文件说明

---

## [0.4.0] - 2026-02-12

### 新增（分类与标签系统）

| 功能 | 说明 |
|------|------|
| **分类配置** | `assets/categories.yaml` - 8种预设分类，可自定义 |
| **标签管理** | `assets/tags.json` - 添加、编辑、删除标签 |
| **智能分类** | 根据关键词自动匹配分类（语言/topics/description）|
| **标签云** | Dashboard 顶部显示所有标签，点击筛选 |
| **分类筛选** | 按预设分类（AI/Web/桌面/移动等）筛选项目 |
| **搜索增强** | 支持标签名和关键词搜索 |
| **统计增强** | 显示已分类项目数量 |

### 使用示例

```bash
# 导出数据（现在包含分类和标签）
python scripts/main.py --export

# 编辑分类配置
vim ~/.github-star-tracker/categories.yaml

# 添加新标签
python scripts/main.py --add-tag "游戏引擎" --color "#f472b6"

# 按分类查看
# 然后在 Dashboard 中点击对应分类标签
```

### 技术改进

- 新增 `assets/categories.yaml` 和 `assets/tags.json` 配置文件
- `StarTracker` 添加 `_load_categories()`, `_load_tags()`, `get_categories_map()` 方法
- `StarTracker` 添加 `_match_category()` 方法，根据关键词智能匹配分类
- `get_starred_repos()` 返回的每个仓库包含 `category` 和 `matched_keywords` 字段
- Dashboard 全面重构，支持标签云、分类筛选、搜索

---

## [0.3.1] - 2026-02-12

### 修复

| 问题 | 解决方案 |
|------|----------|
| 只能获取 100 个 Star | 移除 limit 限制，支持分页获取全部 Star |
| 用户名必须手动输入 | 添加 `get_authenticated_user()` 自动获取 Token 对应的用户名 |
| `language=None` 导致崩溃 | 修复空值检查 |
| 符号链接报错 | 修复 `save_snapshot()` 文件覆盖逻辑 |

### 改进

- 默认 limit 从 100 提升到 9999（获取全部）
- Dashboard 修复本地文件加载问题
- `--user` 参数改为可选，未提供时自动获取

---

## [0.3.0] - 2026-02-12

### 新增（Star 管理功能）

| 命令      | 说明                           |
|-----------|------------------------------|
| `--star owner/repo`    | 为单个仓库添加 Star            |
| `--unstar owner/repo`  | 取消单个仓库的 Star           |
| `--cleanup --days 90`   | 查找并清理长期未更新的仓库     |
| `--batch-unstar file.json` | 批量取消 Star（从 JSON 文件） |
| `--batch-star file.json`  | 批量添加 Star（从 JSON 文件）  |

### 使用示例

```bash
# 单个操作
python scripts/main.py --star owner/repo           # 添加 Star
python scripts/main.py --unstar owner/repo        # 取消 Star

# 清理陈旧项目
python scripts/main.py --cleanup --days 90         # 预览（默认）
python scripts/main.py --cleanup --days 90 --execute  # 实际执行

# 批量操作
python scripts/main.py --batch-unstar repos.json   # 批量取消
python scripts/main.py --batch-star repos.json    # 批量添加
```

### 技术改进

- `StarTracker` 类新增 `star_repo()`, `unstar_repo()`, `is_starred()` 等方法
- 添加 `--execute` 安全确认机制，避免误操作
- 所有破坏性操作（取消 Star）默认预览，需要 `--execute` 确认

---

## [0.2.0] - 2026-02-12

### 新增

- **HTML Dashboard**：实现信息密集型可视化面板，支持一屏浏览大量项目
- **数据导出功能**：新增 `--export` 命令，生成 projects.json 供 Dashboard 使用
- **状态筛选**：支持按活跃度（活跃/近期更新/长期未更）和价值（高/中）筛选
- **搜索功能**：支持按项目名、描述、标签进行关键词搜索
- **示例文件机制**：创建 dashboard.example.html 作为模板，首次运行自动复制

### 改进

- 从 knowledge-retention skill 重构，移除社交媒体截图转化功能
- 专注核心功能：更新追踪、版本检测、活跃度分析
- 卡片点击展开详情：显示创建时间、Forks、Issues 等信息

### 技术优化

- 使用 CSS 变量管理主题色值
- 响应式布局，支持移动端浏览
- 本地 JSON 数据缓存，减少 API 请求
