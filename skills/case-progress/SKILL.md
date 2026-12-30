---
name: case-progress
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "0.11.5"
license: CC-BY-NC
description: 案件进度与状态台账管理。案件 case.yaml 的唯一写入引擎（新增任务、推进任务、登记期限、更新案件阶段、校验、存量迁移），Agent 会话的进度加载与写回契约，以及案件进度监控对账。当用户或 Agent 需要"更新案件进度/推进任务/登记期限/更新案件阶段/同步案件状态/校验或迁移案件数据/查看案件结构化状态"时使用。不要用于：看板展示与周研判（用 case-dashboard）、案件建档初始化（用 new-case）。
---

# case-progress - 案件进度与状态管理（办案进度台账）

> **v0.11.5，旧台账日期空串占位符只读容忍并可审计迁为 null，新写入一律拒绝空串**。设计真值见消费项目 SuitAgent `docs/case-dashboard与数据真值方案.md`（v1.5，决策 #045/#046）。


宿主可在用户确认一条材料待办后调用 `case_store.py import-material-task --root <案库>`。接口从标准输入读取 JSON，核对案卷、台账版本和原件摘要后在同一台账写入，并回读任务 ID。重试沿用相同导入键和内容。[材料任务字段](references/schema.md)

宿主可在用户确认一条待办完成后调用 `case_store.py complete-task --root <案库>`。接口从标准输入读取窄请求，在台账版本匹配时把原 `todo` 或 `in_progress` 行改为 `done`；已完成的同修订请求无写回读。错误回执与旧修订处置见[任务完成接口](references/schema.md)。

宿主可在用户对照原件确认后调用 `case_store.py change-hearing --root <案库>` 为一场庭期改期、另排一场或取消本场。请求带台账修订、幂等键、现有行键和可选的依据原件；写入只改所选庭期并在该行追加变更历史，待办、期限与时间线不动。重试、冲突和旧行键处置见[庭期变更接口](references/schema.md)。

宿主可在用户逐项确认后调用 `case_store.py review-hearing-task --root <案库>`，针对最新改期或取消记录追加待办复核；复核不更改待办本身。字段、指纹和重试规则见[庭期待办复核接口](references/schema.md)。

宿主可在用户确认后调用 `case_store.py update-task-details --root <案库>`，调整单条待办截止日期或负责人并追加历史，不完成任务；字段、复核关系及重试规则见[数据契约](references/schema.md)。

宿主可在用户确认后调用 `case_store.py save-excerpt --root <案库>` 保存一条摘录：引句连同原件相对路径、SHA-256、页码和可核位置写入 `摘录笔记`，没有来源的手工主张以 `来源=null` 保存并由消费方标明来源待补；`note-excerpt --root <案库>` 给已保存的摘录追加笔记。两者只动本节，待办、期限、庭期与时间线不变；同一来源位置的同一引句只保留一条。字段与重试规则见[数据契约](references/schema.md)。

宿主可在用户确认后调用 `case_store.py save-fact --root <案库>` 保存一条从摘录归纳的事实主张并关联已存在的摘录，`link-fact --root <案库>` 给既有主张追加一条摘录关联，`add-excerpt-task --root <案库>` 从摘录登记一条待办（`关联文件` 与 `导入来源` 指向摘录原件，手工主张无来源时为空）。三者只动各自的小节，摘录本身不变；字段与重试规则见[数据契约](references/schema.md)。

## 职责

| 功能 | 形式 |
| --- | --- |
| 状态写入 | `scripts/case_store.py` CLI：show / list / add-task / set-status / **complete-task / change-hearing / review-hearing-task / update-task-details / save-excerpt / note-excerpt / save-fact / link-fact / add-excerpt-task / add-deadline / add-mailing / set-mailing** / set-stage / set-fields / validate / migrate / **migrate-null-dates** / render（audit / report 留 M6） |
| 视图渲染 | `render <短码>`：生成 `案件视图.md` + `案件视图.html`（00 目录，一页纸派生视图，勿手改）；**每次写入自动刷新已存在的视图文件**——无需 hooks 即保持新鲜 |
| 会话契约 | `references/contract.md`：Agent 会话开始 `show` 加载状态 + 按 context 指针读叙事文档；结束经 CLI 写回，**禁止手改 yaml** |
| **读取范围（show）** | `show` 返回任务、开庭与听证、审级记录的完整列表。法定期限只返回展示字段，活动期限的截止日未核实（缺具体日或无法按日历解析）时 `日期待核=true`、`告警=null`，不得理解为正常或无期限；`list` 单列 `待核期限`。案件时间线、证据索引和更新历史不返回。缺少某个键不代表该表为空。 |
| **列表写入（set-fields）** | 可写列表按整表替换。新增任务优先用 `add-task`，修改状态用 `set-status`。无法取得完整原表时不要替换。替换时保留所有应留记录，写后复核条数和关键 ID。遗漏的 AI 记录仍可能丢失。 |
| **更新历史** | `ai` 和 `user` 都须从 `set-fields` 补丁中省略顶层 `更新历史`，即使传空表或原样回传也会整笔拒绝。写入成功后，引擎在旧历史末尾追加一条操作记录。 |
| **人工记录与锁定状态** | AI 提交的任务、庭期、期限、时间线、证据索引和审级记录列表必须逐条保留原有 `source=user` 行，包括重复行。不得改动锁定阶段、解锁或更改结案标记。任一项不符会整笔拒绝。被拒后核对原始记录与用户授权，不得自行切换到 `--actor user`。 |
| 项目管理 | `/progress` 命令：自然语言驱动任务/期限/阶段操作，明确操作直路由本 CLI，语义复杂转入下方"工作流收尾状态同步"流程 |
| 数据契约 | `references/schema.md`：case.yaml v4.0 字段字典——**唯一权威版本**，其他 skill 只引用不复制 |
| 监控对账 | M6（远期）：audit 子命令 + hooks 挂点（PostToolUse 记账 / Stop·SubagentStop 结账 / SessionStart 预警） |

## 开发红线

1. **路径解算禁止 `__file__.resolve()`**（符号链接安装会穿透回本仓库）：项目根用 cwd 向上发现（找到含 6 位数字开头案件目录的祖先）或 `--root` / `SUITAGENT_ROOT` 指定。
2. **单一写入实现**。对 case.yaml 的写入统一经本引擎执行。通用更新在锁内核对人工记录、阶段及结案状态，通过校验后使用临时文件和 `os.replace` 写入。
3. **schema 唯一权威**：字段字典只在本 skill 维护；case-dashboard 等消费方引用版本号，不复制内容。
4. **运行时数据绝不入 skill 目录**（本仓库公开）：case.yaml、`.audit.jsonl` 等全部落消费项目案件目录。
5. **被调方式**：其他 skill（如 case-dashboard 的 server）经 **subprocess 调用本 CLI**，禁止跨 skill Python import。
6. **按顶层键统计列表条数**。多个列表都有日期字段，跨表统计会误判记录增减。用 `case_store.py show <短码>` 时只统计实际返回的列表，未返回的列表不能按零条处理。写入前 `cp case.yaml /tmp/case.yaml.bak` 留底，可一键回滚。

## 目录结构

```
scripts/      case_store.py（CLI + 库 + audit）—— M2 实现
references/   schema.md（v4.0 字段字典）、contract.md（会话契约）—— M3a 起充实
```

## 工作流收尾状态同步（主 Agent 直执行，skill 间协作，不派 subagent）

消费项目复合工作流（被告应诉、证据质证等七场景）在 Reporter 之后、或用户说"同步案件进度/根据新文书更新案件"时，**主 Agent 按以下流程直接执行**：

1. **加载状态**：`show <案件短码>`
2. **盘点产出**：列出本次工作流涉及的 02–11 目录新文件；读关键文件（判决书/传票/新文书）提取事件要素
3. **映射判断**：产出 → 语义变更（新任务 / 任务完成 / 新期限 / 阶段推进 / 时间线事件）
4. **CLI 写回**：add-task / set-status / add-deadline / set-stage（AI 身份，不带 --actor user）
5. **工时记录（必做）**：`log-work <短码> <时长|auto|?> <本次工作摘要> [--task] [--file 产出文书] [--type]`——**AI 协作完成的每项工作（文书起草/研究/分析/整理）都边完成边记录**：内容与关联文书/任务自动携带。**时长三态**：用户明示实际值（如"花了一下午"→4h）优先；未明示传 `auto`——**按工作类型取参考默认（出庭 2h 为底线）**（参考默认：文书·研究 1h，核查·沟通·整理 0.5h，出庭 2h 为实务底线；类型可从内容推断——AI 生成快但律师核查/修改的真实成本计入，可按实际上下调整）；`?` 仅在用户明确不想估时使用
6. **校验与汇报**：`validate` 通过后输出变更清单与待确认项

**执行纪律**：永不手改 yaml；期限需含起算日与法律依据，不确定列入待确认项不臆造；人工覆盖保护（source=user 行只提示不改写、已结案永不设置、锁定阶段不改写）；输出简短 Markdown 变更清单，不产出文件。

## 与周边的关系（案件生命周期接力）

- **new-case**：创建案件目录与初始 case.yaml（v4.0 模板），本 skill 的数据生产上游
- **case-dashboard**：视图层，经本 CLI 读写，只消费不另写
- **主 Agent（skill 间协作）**：工作流收尾的状态同步由主 Agent 按上述流程直接执行，**不依赖 subagent**（架构决策：skill 协作为主，消费项目后续可能整体淘汰 subagent 派发）
- **DataRules.md**（消费项目 `.claude/rules/`）：会话契约的规则层，指向本 skill

## 路线图

M2 写入引擎 → M3a v4.0 数据模型 → M3b 轻量写回入口 → M4 存量迁移 → M6 hooks 监控（远期）。详见 TASKS.md 与消费项目方案。

## 办案看板日期一致性

`add-task` 的 `--deadline` 非必填；传入时必须是实际存在的 `YYYY-MM-DD`。通用写入及校验仅允许任务、案件时间线中的合法月级或日级日期，庭期必须为合法日级日期；任务旧空串占位符仍可读取。既有无效日期须回查原件、修正后再写入，不能猜测日期。运行 `python3 -B scripts/test_case_store_dashboard_date_contract.py` 验证合成台账，避免写入看板不能解析的日期。

## 法定期限日期回归

`add-deadline` 新登记截止日、可选起算日必须为有效 `YYYY-MM-DD`。已有月级日期保留并警告待核，不猜具体日；无效日历日期的 `validate` 不通过。上述校验只核对日期形态与日历合法性，不计算法定期限，不替代依据与起算事实人工核验。运行 `python3 -B scripts/test_case_store_deadline_dates.py` 使用合成案件验证写入和回读。

## 旧空串占位符与空值迁移

旧台账把日期占位符写成空串（`起算日期: ""`）。空串是待补占位符，不是日期：只读时容忍并告警，`validate` 通过、`set-fields` 只改备注等写入照常可用；写入路径一律拒绝新空串（占位符写 `null`）。非法日历日期（如 `2027-02-29`）仍按非法拒绝，不因容忍旧空串而放宽。

`migrate-null-dates <案件短码>` 默认 dry-run，`--apply` 才落盘：把法定期限 `起算日期` 的旧空串迁为 `null`，只改占位符、不动其他值，并在 `更新历史` 留一条 `动作=空值迁移` 的审计记录。`截止日期` 是必填字段，空串不自动迁移，命令会列出待人工补录的行。迁移后仍有校验错误则不写盘。

## 邮寄接口回归

使用 `python3 scripts/test_case_store_mailing.py` 运行合成案件 CLI 回归；需要 PyYAML（`python3 -m pip install PyYAML`）。覆盖登记、查询、回写、来源保护及失败不写盘，不访问真实案件或承运商网站。

## 人确认完成回归

使用 `python3 scripts/test_case_store_complete_task.py` 运行合成案件 CLI 回归；需要 PyYAML（`python3 -m pip install PyYAML`）。覆盖旧任务 ID、保留行、版本 CAS、重复与不可操作状态、闭案、并发和失败不写盘。

## 通用写入回归

在技能目录下运行 `python3 -B scripts/test_case_store_set_fields.py`。测试使用 PyYAML 和合成案件，覆盖整笔拒绝、更新历史只追加、人工记录保留、锁定阶段、结案状态、普通字段和专用命令。
