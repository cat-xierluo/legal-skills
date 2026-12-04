# 运行前计划与执行回执

评测人在运行前冻结计划，按实际事件记录开始和结束。复核方单独保管台账及首次计划回执摘要，并使用这两项作为最终校验的输入。台账放在提交证据目录之外，待评测方交付的包只包含计划、案例收据和产物。

## 1. 冻结计划

`check-plan` 检查计划和逐案输入哈希。准备归档后的输入 bundle，再运行：

    python3 scripts/evaluation_package_gate.py check-plan --input evaluation-plan.json \
      --run-ledger /path/to/review/run-ledger.sqlite

复核方保存回执中的 `plan_receipt_sha256`。命令在新台账登记计划冻结，已有台账禁止重新初始化。若计划或验收点发生变化，用新台账按新计划重新运行对应案例。

## 2. 记录开始和结束

在真实调用 Skill 或提交指令型任务前，为本次运行选择唯一的 `run-id`，登记实际候选和输入：

    python3 scripts/evaluation_package_gate.py start-run --run-ledger /path/to/review/run-ledger.sqlite \
      --case-id case-id --run-id run-id --input input-bundle.zip \
      --candidate-root /path/to/skill --scope git-tracked

`--scope` 必须与评测包的候选哈希范围一致。保存返回的 `receipt_sha256`。运行结束后，把它写入该条 `runs[]` 的 `start_receipt_sha256`，再提交收尾记录：

    python3 scripts/evaluation_package_gate.py finish-run --run-ledger /path/to/review/run-ledger.sqlite \
      --manifest current-run-receipts.json --run-id run-id

收尾记录固定这条运行收据的哈希。多案例可以共用同一个收据文件，逐条登记。失败或中断的重试用新的运行 ID。

## 3. 核对可用用途

    python3 scripts/evaluation_package_gate.py check --input evaluation-package.json \
      --candidate-root /path/to/skill --evidence-root /path/to/evaluation-root \
      --run-ledger /path/to/review/run-ledger.sqlite --plan-receipt-sha256 "$pinned_plan_receipt"

`pinned_plan_receipt` 取自复核方在首次运行前独立保管的回执摘要。门禁逐案校验回执指纹、冻结 → 开始 → 结束的顺序，以及封存的运行收据与实际输入和产物。核对通过时，每条可用用途证据带 `run_order` 及三个事件的序号。

这里的执行顺序以复核方按事件实际发生时登记并保存的台账为依据。评测人仍需对照具体产物检查验收点。缺少此前独立保管的回执或台账时，报告可保留产物观察和待补证据，相关用途暂缓采用。
