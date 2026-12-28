---
name: lawyer-ip-planner
description: 律师IP图文 Skill 套件的 Planner 节点。应在当前项目的 lawyer-ip-position 已提供定位快照后，把主题与素材放在同一轮判断中，生成 content_brief.md、素材边界和内容计划，并维护项目级 lawyer-ip/state/planning-board.yaml。不要用于读取其他套件状态、定位诊断、直接成稿、人工复核、渲染、发布或自动回流。
license: CC-BY-NC
metadata:
  version: "0.4.1"
  homepage: https://github.com/cat-xierluo/legal-skills
---

# Lawyer IP Content Planner

## 唯一职责

本 Skill 合并原来的 Topic 与 Material：不把“讲什么”和“凭什么讲、能讲到哪里”拆成两次交接。它读取当前项目 `<项目>/lawyer-ip/state/position.yaml` 的快照，维护 `<项目>/lawyer-ip/state/planning-board.yaml`，并生成图文链唯一的 `content_brief.md`（v2）。Skill 安装目录只保留 `planning-board.example.yaml`（参考）和 `planning-board.template.yaml`（空白初始化模板），不保存运行状态。

它不读取其他套件的 Planner、Position 或 handoff；其他套件只能作为方法论参考，不能成为本 Skill 的运行时前置条件。

## 项目状态目录

与 Position 共用当前项目的 `lawyer-ip/state/`。按 Position 的解析规则确定项目；没有项目状态目录时退回 Position 初始化，不回退 Skill 安装目录。

- `position.yaml` 只读；`planning-board.yaml` 由本 Skill 维护。
- 同一项目内 `content_job_id` 必须唯一；最终写入必须通过 `upsert-plan`，在同一把锁内校验编号、判重并原子追加。
- 不要手工读取 board 后再覆盖写；`assert-unique` 只是只读预检查，不能替代 `upsert-plan`。
- `planning-board.yaml.lock` 是并行互斥锁文件，可保留。
- 安装目录只读；不得读取其他项目状态或示例文件作为真实计划。

可用 `python3 scripts/lawyer_ip_state.py --project <项目> init-board` 初始化 board；先在 board 中填写 `project` 标识，再用 `python3 scripts/lawyer_ip_state.py --project <项目> upsert-plan --job-id <id> --plan-file <计划片段.yaml>` 追加计划。计划文件使用仅含一条计划的 YAML 列表，条目的 `content_job_id` 须与 `--job-id` 一致。

未就绪计划可只登记编号。只要携带 `position_snapshot`，就须填写本项目的 `source` 和 `project`。路径可用项目根相对路径 `lawyer-ip/state/position.yaml` 或对应绝对路径。脚本只读取当前项目的定位文件，核对项目归属和已填的版本、立场。写入时不接受通过符号链接转接的状态目录、看板、锁或定位文件。

## 输入

- 必需：当前项目的 Position 状态路径（`<项目>/lawyer-ip/state/position.yaml`）与 `position_snapshot`；以及主题、问题、材料或它们的组合。对外内容还须有律师已确认的项目级 `publisher_profile`。
- 可选：法规、案例、旧文、讲座转录、客户问题摘要、运营反馈。

只有链接或题目时，明确标为“原文未展开”或“待补支撑材料”；不能假装已核验原始内容。

## 工作流

1. **读取当前项目状态与发布身份**：从 `<项目>/lawyer-ip/state/` 读取 Position 与 `publisher_profile`，确认目标受众、内容主线、平台角色、主视角和公开边界。若定位仍待确认，暂停规划或把限制写入计划；身份未确认则退回 Position 首次使用闸门。没有项目状态目录时退回 Position 初始化，不回退 Skill 安装目录。
2. **建立内容计划**：生成 `content_job_id`，先检查当前项目 board 中是否重复；识别输入是主题驱动、材料驱动或混合输入，并判断单条、组稿或系列。
3. **同时筛选主题与素材**：每项素材登记来源、跟包强度、公开性、脱敏状态和时效；同时确定 `main_task`、`suggested_angle`、`platform` 和 `must_avoid`。
4. **处理缺口**：素材不足、来源不明或公开性不清时写入 `material_gaps`；下游 Draft 不得自行补写。
5. **落盘并交接**。追加就绪计划时，用 `status: planning_ready` 和简报的完整快照执行 `upsert-plan`。按[快照核对规则](references/content-brief-contract.md#七项目状态路径)核对来源、项目、版本、受众和立场。缺项或编号冲突时停止交接，核对原记录，不覆盖。交接前复核简报与看板快照一致，将已确认的 `publisher_profile` 原样带入 v2 `content_brief.md`。看板写入成功不代表律师复核或发布批准。

## 硬约束

- 每个 brief 必须同时有传播任务和 `source_materials`；任一缺失时只能是未就绪计划。
- `must_avoid` 必须非空，或明确写“无（律师已确认）”。
- 客户/案件材料只登记可追溯的脱敏摘要、来源和公开边界；不把客户正文全文放进素材包。
- `review`、`blocked` 或 `pending` 材料不能被标作可公开事实。
- `position_snapshot.source` 必须指向当前项目的 `<项目>/lawyer-ip/state/position.yaml`；不得指向 Skill 安装目录、其他项目或示例文件。brief 同时记录 `project` 标识。
- 同一项目内 `content_job_id` 必须唯一；并行任务不得覆盖其他任务的计划或审计记录。
- 运行状态只能写入当前项目的 `lawyer-ip/state/`；安装目录只读。没有项目状态目录时退回 Position 初始化或询问律师，不静默回退安装目录。
- `publisher_profile` 只能来自律师确认的项目级身份源；不得从素材、作者简介、旧卡片或文件名补写，且不把身份源写回 Skill 安装目录。

## 所需权限与安全说明

- 读写规划看板需要 Python 3 和 PyYAML 6.0 或更高版本。
- `scripts/lawyer_ip_state.py` 只访问当前项目的 `lawyer-ip/state/`，用于初始化 planning board、在锁内判重并原子追加计划。
- 不访问网络、不读取凭证；`os.unlink` 只清理自身写入的临时文件；安装目录只读。
- 文件锁使用 `fcntl`，仅支持 macOS/Linux；Windows 需串行写入或自行加锁。
- 没有项目目录时停止并询问律师，不回退安装目录。

## 输出验收

- `content_brief.md` 符合 [`references/content-brief-contract.md`](references/content-brief-contract.md) v2；
- `content_job_id`、`position_snapshot`（含项目标识）、主题判断、素材边界与缺口一次性交接；
- `planning-board.yaml` 位于当前项目状态目录，包含本次 brief 的记录；安装目录未被修改；
- 对外 brief 的 `publisher_profile` 与项目级已确认身份源逐字段一致；
- 规划看板可追溯本次 brief，但不含自动发布或自动回写命令。
