# 运行前计划与执行回执

评测人在运行前冻结计划，按实际事件记录开始和结束。复核方单独保管台账及首次计划回执摘要，并使用这两项作为最终校验的输入。台账放在提交证据目录之外，待评测方交付的包只包含计划、案例收据和产物。

## 1. 冻结计划

将归档输入包的哈希写入 `evaluation_plan.cases` 中对应案例。新计划的 `schema_version` 填 `"1.5"`。冻结前登记逐案 `outputs` 和 `checks`，路径使用证据目录下的相对路径。每个交付物至少对应一项检查。无需文件交付的诊断案例可填 `outputs: []` 和 `checks: {}`，结论保留在案例分析栏。

```json
{
  "outputs": ["result/checklist.md"],
  "checks": {
    "missing-attachment": {
      "kind": "text",
      "path": "result/checklist.md",
      "contains_all": ["附件二"],
      "contains_none": ["已经补齐"]
    }
  }
}
```

| `kind` | `path` 对应文件 | 检查字段 |
| --- | --- | --- |
| `text` | UTF-8 文本 | `contains_all` 和 `contains_none` 至少一项，使用非空字符串数组 |
| `json` | UTF-8 JSON 对象 | `equals` 为非空对象，列出必须存在且值匹配的顶层字段 |
| `same_bytes` | 任意文件 | `same_as` 为本运行另一登记文件的相对路径 |
| `zip` | ZIP 容器，如 XLSX | `members_all` 列出必须存在的成员，`member_contains_all` 按成员名列出必需文本。至少一项，XML 成员按解析后的文本比较 |

`same_bytes` 的对照文件若为整份案例输入，可直接使用已冻结的 `input_sha256`。若对照的是输入包中的单件原件或独立金样，冻结前在该案例的 `reference_sha256` 对象中按 `same_as` 的相对路径登记该件文件的 SHA-256。计划内两个交付物也可相互比较，此时断言只证明这两个交付物的字节一致。旧的 schema 1.5 计划若只登记了包内单件路径，需补齐逐件哈希后重新冻结并运行。

门禁解析的文本或单个 ZIP 成员上限为 16 MiB。JSON 字段名须唯一，数字须在支持的范围和精度内。ZIP 成员文本支持不压缩或 Deflate，XML 文本须为 UTF-8 且无 `DOCTYPE`。业务解释和律师判断另记观察与人工复核。

用下列命令检查并冻结计划：

    python3 scripts/evaluation_package_gate.py check-plan --input evaluation-plan.json \
      --run-ledger /path/to/review/run-ledger.sqlite

复核方保存回执中的 `plan_receipt_sha256`。命令在新台账登记计划冻结，已有台账禁止重新初始化。若计划或验收点发生变化，用新台账按新计划重新运行对应案例。

## 2. 记录开始和结束

在真实调用 Skill 或提交指令型任务前，为本次运行选择唯一的 `run-id`，登记实际候选和输入：

    python3 scripts/evaluation_package_gate.py start-run --run-ledger /path/to/review/run-ledger.sqlite \
      --case-id case-id --run-id run-id --input input-bundle.zip \
      --candidate-root /path/to/skill --scope git-tracked

`--scope` 与评测包的候选哈希范围一致。保存返回的 `receipt_sha256`，放入该条 `runs[]` 的 `start_receipt_sha256`。支持可用用途的收据还记录 `id`、`case_id`、`plan_sha256`、`candidate_sha256`、`input_sha256`、主产物 `output_sha256` 和 `execution_status: executed-pass`。

- `runner` 登记 `id`、`command` 和实际整数 `exit_code: 0`。预期拒绝的案例由评测运行器读取候选命令的退出码，核对预期后保存可供检查的日志。
- `assertions[]` 登记每项检查的 `id`、`observed: pass` 和观察位置 `evidence`。可另记人工判断的断言 ID。复算规则由冻结计划提供。
- `artifacts[]` 每项写 `path`、`sha256` 和 `role`。登记绑定的输入 `input`、计划的全部交付物 `output` 以及所用支持文件 `supporting`。各文件只登记一次，主产物须属于计划交付物。

运行结束后提交收尾记录：

    python3 scripts/evaluation_package_gate.py finish-run --run-ledger /path/to/review/run-ledger.sqlite \
      --manifest current-run-receipts.json --run-id run-id

收尾记录固定这条运行收据的哈希。多案例可以共用同一个收据文件，逐条登记。失败或中断的重试用新的运行 ID。

## 3. 核对可用用途

    python3 scripts/evaluation_package_gate.py check --require-current-schema --input evaluation-package.json \
      --candidate-root /path/to/skill --evidence-root /path/to/evaluation-root \
      --run-ledger /path/to/review/run-ledger.sqlite --plan-receipt-sha256 "$pinned_plan_receipt"

`pinned_plan_receipt` 取自复核方在首次运行前独立保管的回执摘要。门禁校验冻结、开始和结束的顺序，复算实际文件哈希与冻结的断言。核对通过时，每条可用用途证据带 `run_order`、`artifacts_verified` 和 `assertions_confirmed`。

这里的执行顺序以复核方按事件实际发生时登记并保存的台账为依据。评测人仍需对照具体产物检查验收点。缺少此前独立保管的回执或台账时，报告可保留产物观察和待补证据，相关用途暂缓采用。
