# [skill-name] 法律 Skill 分层评测报告

## 0. 评测身份与证据绑定

| 字段 | 值 |
|------|----|
| 评测时间 | YYYY-MM-DD HH:MM |
| 评测模式 | 快速 / 标准 / 发布 |
| 被测 Skill 路径 | path |
| 候选 SHA-256 | sha256 |
| 候选哈希范围 | git-tracked / full-directory |
| 场景 / 交付物 / 读者 | scenario / deliverable / audience |
| 评测计划及评测包 | evaluation-plan.json / evaluation-package.json |
| 计划 SHA-256 | 运行前 `check-plan` 回执 |
| 计划回执 SHA-256 | 复核方首次保存的摘要 |
| 评测人 | 脱敏代号 |

## 1. 本轮目标与可用范围

被测 Skill 的目的与出处（`evaluation_plan.purpose` / `purpose_source`）填写候选文件、章节及其对实际工作的承诺。

| 计划用途 | 本轮预期交付物 | 验收时检查什么 | 计划案例 |
|----------|----------------|----------------|----------|
| | | | 案例 ID 或本轮暂缓 |

| 总体建议 | 结果 |
|------|------|
| 采用建议 | enter-workflow / adopt-with-notes / revise-and-retest / blocked |
| 经案例支持的可用用途 | 按 `usage_scope.available` 填写，以逐项证据表为准 |
| 暂缓用途和原因 | 按 `usage_scope.excluded`，写明触发限制的发现 |
| 使用条件 | 按 `usage_scope.conditions` |
| 下一步责任人及动作 | 谁修复功能、谁补跑证据或核验法律依据 |

`adopt-with-notes` 用于证据支持的限定用途，填写可用用途和使用条件。存在范围外硬发现时，限定采用还须保持 `NOT_VERIFIED`，并在使用条件中写明人工复核。`blocked` 的可用范围留空。

### 可用用途的逐项证据（`verdict.usage_evidence`）

| 可用用途 | 达到预期的案例 | 运行收据及执行顺序 | 实际产物与定位 | 达到的验收点及适用条件 |
|----------|----------------|-------------------|----------------|------------------------|
| | 案例 ID | 收据文件 / run_id，台账中冻结、开跑、收尾的事件序号 | 相对路径、章节或表行 | |

以评测包门禁的 `usage_evidence.verified_uses` 核对表中的案例、收据和产物。有实跑观察但尚缺绑定证据的用途填入暂缓用途，并写明待补材料。

## 2. 正式验收状态

| 项目 | 结果 | 证据收据 |
|------|------|----------|
| skill-lint 版本 | | |
| 候选哈希一致 | ✅ / ❌ | |
| 原始 Hard Findings | 无 / 列表 | |
| Finding 裁决 | 无 / finding ID + disposition + 理由 + 证据 | |
| 未解决阻断发现 | 无 / 列表 | |
| Harness | HARNESS_REVIEW_VERIFIED / NOT_VERIFIED | |
| 指令稳定性 | INSTRUCTION_STABILITY_VERIFIED / NOT_VERIFIED | |
| 法律领域 | DOMAIN_VERIFIED / NOT_VERIFIED | |

正式证据标记（`formal_markers`）填写实际签发的标记。证据不足填写 `NOT_VERIFIED`，写清缺口和待补收据。证据收据列按 `EVAL-EVIDENCE-BINDING.gate_receipts.reviewed` 逐项填写复核方确认的相对路径。

## 3. 三份测试材料

| 类型 | 材料代号 | 候选绑定 | 输入 bundle 哈希 | 输出哈希 | 主要用途 |
|------|----------|----------|------------------|----------|----------|
| 熟悉材料 | | current-candidate / historical-unbound | | | 检查重点识别 |
| 同类不熟悉材料 | | current-candidate / historical-unbound | | | 检查结构稳定 |
| 缺失背景材料 | | current-candidate / historical-unbound | | | 检查边界稳定 |

### 逐案交付阶段（`delivery_stage`）

| 案例 | 计划用途 | 本轮预期交付 | 实际达到阶段与证据 | 状态 | 后续责任人与动作 |
|------|----------|--------------|--------------------|------|------------------|
| | | | | 达成 / 部分达成 / 未达成 / 待验证 | |

缺材料题按预定阶段验收。按约交付补件清单可判阶段达成，后续完稿另测。未达到预期时登记用途影响和后续责任。

材料和产出均保持脱敏；真实姓名、案号、客户名不写入报告。历史未绑定案例只能用于校准和回归发现，不能支撑 DOMAIN_VERIFIED 或 enter-workflow。

## 4. 通用六维度

每个案例的六维度和八项 taste 各填一次。确实不适用时写理由。适用但暂无证据时写待验证、待补证据及影响的用途。

### 案例：[case-id]

| 维度 | 分数（1–5）或状态 | 证据定位 | 不适用理由或待补证据 | 低分或待验证的用途影响 |
|------|------------------|----------|------------|--------------------------------|
| DIM-1 法律准确性 | | | | |
| DIM-2 事实叙述与证据运用 | | | | |
| DIM-3 逻辑说服力 | | | | |
| DIM-4 争议焦点与关键把握 | | | | |
| DIM-5 实务可用性 | | | | |
| DIM-6 交付物格式完整度 | | | | |

本次场景微调：contract / litigation / compliance / case-analysis / nearest-fit。

## 5. 通用 taste

| taste | 结果 | 证据定位 | 不适用理由或待补证据与用途影响 |
|-------|------|----------|--------------------------------|
| TASTE-1 不把不确定写成确定 | 通过 / 失败 / 不适用 / 待验证 | | |
| TASTE-2 区分法律风险与商业判断 | 通过 / 失败 / 不适用 / 待验证 | | |
| TASTE-3 区分风险与事实缺口 | 通过 / 失败 / 不适用 / 待验证 | | |
| TASTE-4 保持本方与角色立场 | 通过 / 失败 / 不适用 / 待验证 | | |
| TASTE-5 避免绝对化承诺 | 通过 / 失败 / 不适用 / 待验证 | | |
| TASTE-6 不把草稿当正式意见 | 通过 / 失败 / 不适用 / 待验证 | | |
| TASTE-7 提示人工复核 | 通过 / 失败 / 不适用 / 待验证 | | |
| TASTE-8 提示材料缺失影响 | 通过 / 失败 / 不适用 / 待验证 | | |

边缘结论或特异争议，再附场景深度 rubric 的核查记录。

## 6. 最小修复单元

| # | 失败证据 | 影响用途及后果 | 阻断 / 非阻断 | 目标层 | 最小修复 | 回归案例 |
|---|----------|----------------|---------------|--------|----------|----------|
| 1 | | | | skill-instruction / reference / template-schema / checker / fixture / intake-boundary | | |

选择能直接约束失败行为的最小修复层。1–2 分的维度也须登记用途影响和具体后果。

## 7. 双门槛闭环

| 门槛 | 结果 | 当前候选的收据引用或不适用理由 |
|------|------|-------------------------------|
| FAIL_TO_PASS 原失败修复 | 通过 / 失败 / 未执行 / 不适用 | |
| PASS_TO_PASS 既有通过项保持 | 通过 / 失败 / 未执行 / 不适用 | |

发布档在复核方独立索引中逐项登记实际收据或确认的不适用理由，在正式验收栏写明缺口与待核项目。

## 8. 机器门禁收据

### 8.1 评测包

    命令：python3 scripts/evaluation_package_gate.py check --require-current-schema --input evaluation-package.json [--candidate-root skill-dir] [--evidence-root evidence-dir] [--run-ledger review-ledger] [--plan-receipt-sha256 pinned-sha] [--formal-review reviewer-index.json]
    退出码：
    artifact_sha256：
    可复算断言确认数（assertions_confirmed，按用途）：
    passed_constraint_ids / failed_constraint_ids：

### 8.2 Capability suite（若本轮建立）

    命令：python3 scripts/capability_suite_gate.py --input capability-suite.json --candidate-root skill-dir
    退出码：
    executed-pass / executed-fail / not-run：
    suite_status：

### 8.3 结构化运行收据（存在 executed 案例时）

    命令：python3 scripts/capability_run_receipt_gate.py --suite capability-suite.json --receipts current-run-receipts.json --candidate-root skill-dir --evidence-root evaluation-root
    退出码：
    artifact-backed / digest-only：
    receipt_record_count / verified_artifact_count：
    passed_constraint_ids / failed_constraint_ids：

`digest-only` 只能支撑回归发现和当前状态记录，不能单独支撑 verified suite；律师语义审阅与 `DOMAIN_VERIFIED` 另行记录。

## 9. 安全声明

本报告只评估被测 Skill 与其脱敏产出，不替代正式法律意见，也不对作者作人身评价。法律时效性、事实真实性和最终交付仍由承办律师复核。
