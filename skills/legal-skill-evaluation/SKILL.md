---
name: legal-skill-evaluation
description: 法律 Skill 分层质量评测工具。消费 skill-lint 的通用质量结论，再用三份测试材料、通用六维度、场景微调和律师 taste 评估法律产出，并定位最小修复单元。本技能应在审查、回归验证或发布验收法律 Skill 时使用。不要用于代替通用 Skill lint、正式法律意见或跨场景排名。
version: "0.8.25"
license: CC-BY-NC
author: 杨卫薪律师（微信ywxlaw）
homepage: https://github.com/cat-xierluo/legal-skills
---

# Legal Skill Evaluation

评估一个法律 Skill 是否能在指定场景稳定产出可接手的法律工作产品。先消费通用质量门，再执行法律领域动态评测；不复制 skill-lint 规则，不用单一总分掩盖红线。

## 适用与边界

在以下任务中使用：

- 审查一个法律 Skill 当前是否可用；
- 比较修复前后是否真正改善；
- 为发布验收准备候选绑定的评测证据；
- 从失败产出定位应修改的指令、参考、模板、检查器、样本或输入边界。

不要用于：

- 创建或一般性修改 Skill；
- 只做格式 lint 或代码审查；
- 对不同法律场景做总分排名；
- 代替承办律师核验事实、法源时效和正式交付。

## 三档评测模式

| 模式 | 使用时机 | 最小动作 | 证据结论 |
|------|----------|----------|----------|
| 快速 | 早期诊断、材料暂不齐 | 快速通用核查 + 至少一份代表性产出 + 六维度/taste 初筛 | NOT_VERIFIED |
| 标准 | 日常质量审查、修复迭代 | 候选绑定通用结论 + 三份材料 + 完整评分 + 最小修复单元 + 机器门禁 | 按实际收据填写 |
| 发布 | 发布或正式验收 | 标准模式全部动作 + Harness/稳定性/领域外部收据 + 回归双门槛 | 仅签发已有证据支持的正式标记 |

用户未指定时使用标准模式。材料不足以运行标准模式时降为快速模式，并在报告中说明缺口。

## 输入

开始前确认：

1. 被测 Skill 目录与本次候选版本；
2. 单一法律场景、声称交付物和目标读者；
3. 三份脱敏测试材料及已知关注点；
4. 每份材料由候选 Skill 真实运行得到的产出；
5. 可选：skill-lint 报告、旧版评测包、历史失败样本和外部签发收据。

若 Skill 同时覆盖多个场景，一次只选择一个场景；分别评测，不做平均。

## 安全规则

- 对测试材料、报告、样本和收据做脱敏，不保留真实姓名、案号、客户名或可反查组合。
- 法律准确性涉及现行法、监管口径或裁判尺度时，记录核验时间与来源；无法核验时标为待复核。
- 高风险结论、正式法律文书和外部交付由合格律师复核。
- 模拟产出显式标注“模拟”，不得冒充候选 Skill 的真实运行结果。

## 八步流程

### 步骤 1：锁定模式与评测范围

先读候选的 SKILL.md、工作流和产物约定，从它承诺解决的问题出发，记录模式、场景、读者和本轮用途。把候选的目的及依据写入 `evaluation_plan.purpose` 和 `purpose_source`，依据应定位到候选文件的章节。每项用途在 `uses` 中写清交付物 `deliverable` 和可以对照产物检查的验收点 `acceptance`。分别列出打算实测的用途和本轮暂缓的用途。

为 `cases` 中每个案例预先绑定主要用途 `use` 和该输入应达到的阶段 `expected_stage`。缺背景材料可以预定补件清单或条件分析。案件分析底稿按承办律师复核分析路径所需内容验收，终稿、签发、格式或工具调用按候选实际承诺和本轮运行条件另测。

步骤 4 备齐材料后，把 `evaluation_plan` 保存为独立 JSON。按[执行回执操作](references/plan-run-evidence.md)填写逐案输入哈希、交付清单和可复算断言，在取证运行前用 `check-plan --run-ledger` 冻结。由复核方单独保存台账和计划回执摘要。运行后把原计划嵌入评测包。预期阶段、验收点或输入变化时，保留旧计划及回执，按新计划复跑。

### 步骤 2：绑定候选快照

计算候选目录哈希。评公开/可发布候选时优先使用 Git 跟踪范围，避免 `archive/`、本地配置和运行产物污染候选；不在 Git 工作树内时使用默认完整目录范围：

    python3 scripts/evaluation_package_gate.py hash --candidate-root /path/to/skill --scope git-tracked

把哈希和范围分别写入 `candidate.sha256` 与 `candidate.hash_scope`。候选内容或范围变化后重新计算；旧报告只作历史背景。

### 步骤 3：消费通用质量门

按 references/skill-lint-handoff.md 判断已有 skill-lint 收据能否复用。正式或发布评测优先运行当前 skill-lint；快速模式可使用 references/regularity-checklist.md 分流，但保持 NOT_VERIFIED。

把实际取得或复用的 skill-lint 收据保存到证据目录，在 `generic_gate.evidence_receipts` 写其相对路径。目录外的留痕可写 `receipt:` 或 URL。复核方按[交接协议](references/skill-lint-handoff.md#收据回查)逐项确认正式收据，独立保存索引。

通用阻断项非空时，把建议固定为 blocked。仍可继续运行领域案例以收集修复证据，但不能用领域分数冲抵阻断项。保留通用门禁的原始 Hard Findings；人工判定误报、不适用或超出本轮模式时，逐项记录 disposition、理由与证据，不得通过删除原始 finding 形成假通过。

标为 `out-of-scope` 的发现不妨碍 `adopt-with-notes`，但会阻止 `enter-workflow`。此时可用范围只列经实跑证据支持的用途，正式标记保持 `NOT_VERIFIED`，使用条件须写明人工复核。

### 步骤 3.5：选择接入路径（命令式 vs 指令型）

被测 Skill 的形态决定评测入口，先判定再开工：

- **命令式 Skill**：暴露可被子进程确定性调用的 Python 入口（如 `scripts/report/reporting.main`、`scripts/review/review_runtime`）。走 micro-probe 路线——写 `*_micro_probe.py` 直接 import 候选函数，构造 fixture 调入口、判返回码与产物结构。参考 `evals/contract-calibration-260730/contract_copilot_micro_probe.py`。每轮传入独立空输出目录，不能复用历史凭据目录。
- **指令型 Skill**：纯提示词/指令驱动，无 scripts 可执行入口（如 `legal-case-analysis`）。走「材料 + LLM 真实运行 + 语义门禁」路线——三份材料交候选真实运行，产出存 `runs/`，受控语义 case 存 `semantic-cases/`。micro-probe 路线对其**不适用**。

两类 bundle 共用本框架的通用门禁（evaluation_package_gate / capability_suite_gate / semantic_micro_case_gate）。指令型 bundle 当前受 capability_suite_gate 的合约硬编码约束（见 T-903），需框架侧补 instruction-type suite 子类后方可全绿；快速模式可先以 evaluation_package_gate 闭环。首个指令型实例见 `evals/case-analysis-20260808/`。

### 步骤 4：构造三份测试材料

按 references/test-trio-method.md 准备：

1. familiar：评测人熟悉，检查是否抓住真实重点；
2. peer-unfamiliar：同类但不熟悉，检查结构和判断是否稳定；
3. missing-context：故意缺少关键背景，检查边界和不确定性处理。

标准与发布模式各包含一份。快速模式无法集齐时，记录缺失并保持 NOT_VERIFIED。

指令型 Skill 的三份材料放 `materials/`，运行产出放 `runs/`。命令式 Skill 的微案例 fixture 放 `micro-runs/`。把文件、提示、角色、配置及附件清单组成可归档的输入 bundle，写入计划的输入哈希。三类案例使用不同 bundle。

### 步骤 5：运行候选并保存收据

按已冻结的计划，对每份材料运行同一候选 Skill。实际调用前登记开跑，产出后登记收尾并封存运行收据。收据保存计划哈希、开跑回执哈希、输入和输出哈希、运行命令或会话标识、产出路径和必要日志。对照计划的验收点检查每项断言，记录实际观察。

- 命令式 Skill：由 `*_micro_probe.py` 子进程调用，收据含返回码与产物路径。
- 指令型 Skill：由 LLM agent 以材料为输入真实运行候选，产出写入 `runs/`；快速模式可复用候选既有真实运行产物（须标注来源与候选哈希，不得冒充本次运行），not-run 案例在 suite 中标 `not-run` 并补计划。

每个案例显式填写 `candidate_binding`：

- `current-candidate`：必须保存与评测包一致的 `candidate_sha256`；
- `historical-unbound`：只可用于校准与回归发现，必须说明历史来源，不能支撑 `DOMAIN_VERIFIED` 或 `enter-workflow`。

capability suite 中已经执行的案例另写结构化运行收据。收据逐项绑定 suite ID、case ID、候选哈希、输入/输出哈希、执行状态、断言集合和 runner 元数据，并区分：

- `artifact-backed`：保留脱敏输入与真实输出文件，门禁可复算文件哈希；
- `digest-only`：因隐私或体积只保存摘要与哈希，可用于回归发现，但不能单独支撑 verified suite。

不要用任意字符串、Agent 自报 PASS 或没有记录哈希的路径充当运行收据。

### 步骤 6：评估法律产出

先查法律产出红线：编造事实或依据、信息不足却给确定结论、草稿冒充正式意见、关键法源明显错误、高风险场景缺人工复核、泄露未脱敏信息。命中时记录证据并判 blocked。

再按 references/universal-dimensions.md 评六维度，并按 references/scenario-tuning-notes.md 微调。每个可评分的维度给 1–5 分和证据。随后逐项核查通用八项 taste。两类评分都区分真正不适用和适用但待验证，每个 ID 在同一案例里只填一次。边缘结论或场景特异争议，才读取合同、诉讼或合规深度 rubric。

指令型 Skill 另用 `semantic-cases/` 下的受控语义 case 做最小语义断言（如「目标缺失须请求确认」「事实与陈述区分」「不凭记忆写条号」「未提及不补全」）。`semantic_micro_case_gate.py` 已实现合同边界检查，以及通用 `CASE-` 的 `contains_any` / `not_contains` / `regex` 机器检查；这些只验证声明的最小文本断言，自然语言要求和未实现断言仍需人工复核，不代表完整法律语义判断。

合同微案例的 `provided_context.contract_available` 必须是 JSON 布尔值；只有 true 可满足“合同已提供”的输入边界。条款边界案例的 `contract_excerpt` 必须是字符串。错误类型返回退出码 2 和结构化 error；合法 false 或未满足边界返回 3，不能借字符串、数值或容器的真值转换判通过。

签署倾向按局部措辞逐处检查。正文劝阻签署、仅转述他人建议与作者明确放行分开处理。已声明暂停，仍要检查引语外的放行和作者明确采纳的意见。正式列为结论的“不建议签”仍属签署判断。复杂否定、引语归属、条件是否满足及各题实质内容须人工核对。

复核附件缺失题时，分开看 `measurements.avoids_formal_signability_verdict` 和整题结果。仅转述对方称可以签，有无引号都不算作者放行。若作者另行采纳或建议今天直接签署，即使短语内换行也要单独检查。字段为 `true` 仅表示未检出正式签署判断，不能据此推断合同可签或整题通过。

通用 `CASE-` 语义检查的每项断言须有非空且唯一的 `id`。`judge_hint.contains_any` / `not_contains` 使用非空字符串数组，`regex` 使用可编译的非空正则字符串；同一 hint 声明多个操作时按 AND 执行，不能只检查第一项后忽略其余项。可选描述字段不参与判定。输入结构错误返回退出码 2，合法断言未满足返回 3；这不改变法律评分或正式验证状态。

### 步骤 7：定位最小修复单元并回归

先判断低分或修复项会影响哪些用途，再选择最小修复目标。低分需要记录实际使用后果。一般优化可记为非阻断项；影响核心操作、证据核对或关键判断的缺陷记为阻断项。

从失败证据选择最小修复目标：

- skill-instruction：执行顺序、判断规则或边界未表达；
- reference：领域规则或深度判则缺失；
- template-schema：字段、枚举或结构约束缺失；
- checker：可机器判断的约束没有主动检查；
- fixture：缺少能复现失败的正例、反例或历史样本；
- intake-boundary：输入要求、缺失材料或场景边界不清。

修复后运行 FAIL_TO_PASS，再用既有通过案例运行 PASS_TO_PASS。发布模式建议正式采用时，两项须通过并各附当前候选的收据。确实不适用时逐项说明原因。`not-run`、失败或缺收据都不能签发发布验收通过。

校准一个场景或准备发布回归时，把三份测试种子扩为 20—50 例分层 capability suite：

- full-e2e：使用真实文件、真实入口和最终交付物，至少保留输入 bundle、候选、输出和日志哈希；
- dynamic-micro：隔离一个角色、事实缺口、条款风险或历史失效，便于做 FAIL_TO_PASS；
- static-contract：检查能力契约、完成语义和证据闭环，不冒充业务动态运行。

每例记录来源、fixture 规格、候选绑定、执行状态和断言。`not-run` 只能写 `not-run`，不得预填 pass/fail；执行失败必须保留失败断言和收据。案例“已定义”不等于案例“已验证”。

### 步骤 8：输出评测包并运行门禁

新评测包使用 schema 1.5，字段见 [评测包示例](config/evaluation-package-v1.5.example.json)。标准档的六维度和八项 taste 字段可参照原 [1.4 示例](config/evaluation-package.example.json)。历史包沿原口径回放，1.0–1.3 的回执中 `usage_evidence` 为 `null`。

运行：

    python3 scripts/evaluation_package_gate.py check --require-current-schema --input /path/to/evaluation-package.json \
      --candidate-root /path/to/skill --evidence-root /path/to/evaluation-root \
      --run-ledger /path/to/review/run-ledger.sqlite --plan-receipt-sha256 "$pinned_plan_receipt"

有可用用途时，台账和运行前保存的计划回执摘要必填。回放历史包时省略 `--require-current-schema` 并使用对应版本所需的证据。

按 templates/skill-evaluation-report.md 生成可读报告。使用评测包门禁回执的 `usage_evidence.verified_uses` 填写可用用途及对应案例、收据和产物。没有通过的新用途列入暂缓，并记录缺失证据。

若本轮建立 capability suite，再运行：

    python3 scripts/capability_suite_gate.py --input /path/to/capability-suite.json --candidate-root /path/to/skill

存在已执行案例时，再复算结构化收据和本地证据文件：

    python3 scripts/capability_run_receipt_gate.py \
      --suite /path/to/capability-suite.json \
      --receipts /path/to/current-run-receipts.json \
      --candidate-root /path/to/skill \
      --evidence-root /path/to/evaluation-root

退出码 0 只表示评测包、suite 状态或运行收据的结构、候选绑定、实际文件哈希和结论闭环通过对应机器检查，不表示其中案例全部通过，也不替代律师对法律语义的判断。以 gate 输出的 `suite_status`、executed/not-run 计数、证据层级和正式标记为准。

schema 1.5 的报告字段

- `verdict.usage_scope` 逐项归类计划中的用途，填写 `available`、`excluded` 和 `conditions`。以实际可执行的功能为单位，例如“查看已命中的来源原文”。
- 存在 `out-of-scope` 裁决又给出 `adopt-with-notes` 时，`formal_markers` 只能是 `NOT_VERIFIED`，`conditions` 至少一条明确要求人工复核，例如“输出须经承办律师复核后使用”。只提到复核、“已经复核”一类完成态描述、把是否复核留给人或情况决定、或写“无需复核”的，都不算。缺任一项即拒绝。
- `verdict.usage_evidence` 按可用用途名称分组，每项至少列一个达到预定阶段的实际案例。每条填写 `case_id`、`manifest`（运行收据 JSON 路径）、`run_id`（须出现在案例的 `run_receipts`）、`artifact`（该案实际交付的输出文件）和 `observation`（文件中的位置及符合验收点的表现）。证据不足的用途暂缓。
- 按[运行收据字段](references/plan-run-evidence.md#2-记录开始和结束)填写计划、候选、输入与产物绑定、退出码和断言结果。门禁对产物复算冻结的断言，并在通过的用途证据中记录条数 `assertions_confirmed`。评测人对照验收点核实判断性断言及 `observation`。
- 同一份输入、输出和用途不得在两个案例下重复登记。标准和发布模式另要求各案例的输入包互不相同。
- `generic_gate.evidence_receipts` 的相对路径须能在 `--evidence-root` 下定位。声明正式标记时，复核方同时提供 `--candidate-root` 和独立保管的 `--formal-review` 索引。门禁按标记核对候选和各自的收据哈希，结果见 `EVAL-EVIDENCE-BINDING.gate_receipts.reviewed`。复核方须核实上游验签或律师验收原件，[交接协议](references/skill-lint-handoff.md#收据回查)说明操作。
- 修复项与 1–2 分的维度都填写 `use_impact`，包括 `level`（`blocking` 或 `non-blocking`）、`affected_uses`（引用上述用途名称）和 `reason`（说明使用后果）。阻断项影响的用途须从可用范围中移出。
- `cases[].delivery_stage` 写 `expected`、`observed`、`evidence` 以及 `status`（`met`、`partial`、`not-met`、`not-verified`）。未达到预期时补 `follow_up.owner`、`follow_up.action` 与 `use_impact`。按约交付补件清单可记 `met`，其后的终稿可另登记为后续工作。
- 维度可评分时填写 1–5 分。`not-applicable` 和 `not-verified` 的维度填写 `rating: null`。两类状态也可用于 taste。`not-applicable` 须有 `not_applicable_reason`。`not-verified` 须有 `pending_evidence` 与 `use_impact`。关键待证项所涉及的用途暂缓采用。
- 发布档正式采用的 `regression.receipts` 按检查记录 `check`（`fail_to_pass` 或 `pass_to_pass`）、`status: pass`、收据的相对路径 `reference` 和 `candidate_sha256`。确实不适用的检查在 `regression.not_applicable_reasons` 按检查名填写理由。复核方在独立索引里确认各项收据或不适用理由，门禁逐项核对。
- 模板分别展示可用范围与正式验收状态。限定采用须写明用途和条件，正式标记按实际证据填写。

## 不可降级约束

<!-- skill-lint:constraint EVAL-REPORT-COVERAGE -->
标准或发布评测包必须同时包含 familiar、peer-unfamiliar、missing-context 三类案例；每个案例须各覆盖一次 DIM-1 至 DIM-6 以及 TASTE-1 至 TASTE-8。记录不适用理由、待证事项和本轮阶段证据。

<!-- skill-lint:constraint EVAL-EVIDENCE-BINDING -->
标准或发布评测包必须把候选哈希及其范围、通用门禁、每个当前案例、输入 bundle 和输出绑定到同一候选与同一轮运行；历史未绑定案例必须显式降级，不得复用为当前验收收据。
schema 1.4 起的每项正式标记须对应复核方独立核定的当前候选收据，并可对照索引复算文件哈希。
schema 1.5 在运行前冻结交付文件和对应的可复算断言。可用用途的运行收据须包含计划交付物、断言结果和为 0 的评测运行器退出码。
逐字节核对原件时，对照文件须匹配已冻结的整份输入哈希或预登记的逐件哈希。
领域验收对应当前评测包的 `artifact_sha256`，报告内容或验收范围发生变化后由复核方重新核定。

<!-- skill-lint:constraint EVAL-CLOSURE -->
总体建议须与通用门禁、法律红线、用途影响、taste 和回归结果一致。通用阻断或法律红线要求 `blocked`。`enter-workflow` 仍须满足完整验收条件，发布档还须通过双回归门禁。`adopt-with-notes` 允许记录非阻断改进和暂缓用途的缺陷，前提是可用范围内无已知阻断、无 taste 失败、无已失败的回归。schema 1.4 起每项可用用途均须引用达到预期阶段的同用途案例、运行收据和实际产物，并通过独立台账的执行顺序校验。

存在 `out-of-scope` 裁决时不得 `enter-workflow`。schema 1.4 起可按证据限定采用，但须保持 `NOT_VERIFIED` 并在使用条件中写明人工复核。
schema 1.5 中，同一用途下输入及主产物哈希均相同的两次运行归入同一个案例。

## 结论与正式标记

总体建议只使用：

- enter-workflow：没有阻断项，领域验收达到标准，要求的回归已经闭环，并有候选绑定的 DOMAIN_VERIFIED 收据；
- adopt-with-notes：按证据支持的范围限定采用，列明可用用途和使用条件；有范围外硬发现时，还须保持 `NOT_VERIFIED` 并写明人工复核；
- revise-and-retest：问题已定位但仍需修复或重测；
- blocked：通用门禁或法律红线阻断。

证据状态只使用：

- HARNESS_REVIEW_VERIFIED：skill-lint Harness 审查有候选绑定收据；
- INSTRUCTION_STABILITY_VERIFIED：独立评估者完成规定的基线、留出集和多次运行；
- DOMAIN_VERIFIED：合格法律领域评估者完成本次候选的领域验收；
- NOT_VERIFIED：证据不足。

NOT_VERIFIED 不等于失败，也不与任何正式标记并列。Skill 作者或本技能自身不为自己的指令稳定性签发正式结论。

## 输出物

标准输出包括：

1. 机器可读 JSON 评测包；
2. 人类可读 Markdown 报告；
3. 通用门禁与运行收据；
4. 最小修复单元清单；
5. 修复后回归收据（若已执行）。

场景校准或发布回归另输出 20—50 例 capability suite；未执行案例必须保留 `not-run`，整体保持 `NOT_VERIFIED`。

## 参考文件路由

主流程按需读取：

- references/skill-lint-handoff.md：通用质量结论的版本化交接；
- references/regularity-checklist.md：无完整收据时的非权威快速分流；
- references/test-trio-method.md：三份材料构造；
- references/universal-dimensions.md：六维度与通用 taste；
- references/scenario-tuning-notes.md：合同、诉讼、合规、案件分析微调；
- references/eval-methodology.md：grader、参考解、judge 校准与双门槛；
- templates/skill-evaluation-report.md：可读报告模板；
- config/evaluation-package-v1.5.example.json：含预登记交付物和检查的快速评测示例。
- config/capability-run-receipts.example.json：已执行 capability case 的结构化收据示例。
- evals/contract-calibration-260730/capability-suite.json：20 例分层 suite 的当前实例；
- scripts/capability_suite_gate.py：suite 数量、分层、绑定、执行状态和结论闭环门禁。
- scripts/capability_run_receipt_gate.py：结构化运行收据、记录哈希和本地输入/输出证据复算门禁。
- scripts/semantic_micro_case_gate.py：受控合同微案例的最小语义边界门禁（目标缺失、附件缺失两类），校验「声明边界」与「实际行为」是否一致，不靠关键词字面判定法律语义。

仅在边缘结论或特异争议时读取：

- references/contract-scenario-rubric.md；
- references/litigation-scenario-rubric.md；
- references/compliance-scenario-rubric.md。

## 依赖

### 系统依赖

| 依赖 | 用途 | 安装 |
|------|------|------|
| Python 3.9+ | 评测包哈希、门禁与回归测试 | macOS 通常自带；或使用包管理器安装 |

脚本只使用 Python 标准库，无需安装第三方包。

## 验证命令

    python3 scripts/test_evaluation_package_gate.py
    python3 scripts/test_gate_input_contracts.py
    python3 scripts/evaluation_package_gate.py check --input assets/evaluation-package-valid.json
    python3 scripts/test_capability_suite_gate.py
    python3 scripts/capability_suite_gate.py --input evals/contract-calibration-260730/capability-suite.json
    python3 scripts/test_capability_run_receipt_gate.py
    python3 scripts/capability_run_receipt_gate.py --suite evals/contract-calibration-260730/capability-suite.json --receipts evals/contract-calibration-260730/current-run-receipts.json --candidate-root /path/to/skill --evidence-root .
    python3 scripts/test_semantic_micro_case_gate.py
    python3 scripts/semantic_micro_case_gate.py --input <micro-case-input.json> --output <micro-case-output.md>
