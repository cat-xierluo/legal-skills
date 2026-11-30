---
name: lawyer-ip-planner
description: 律师IP图文 Skill 套件的 Planner 节点。应在本目录 lawyer-ip-position 已提供本地定位快照后，把主题与素材放在同一轮判断中，生成 content_brief.md、素材边界和内容计划。不要用于读取视频套件状态、定位诊断、直接成稿、人工复核、渲染、发布或自动回流。
license: CC-BY-NC
metadata:
  version: "0.3.1"
  author: 杨卫薪律师
  homepage: https://github.com/cat-xierluo/legal-skills
---

# Lawyer IP Content Planner

## 唯一职责

本 Skill 合并原来的 Topic 与 Material：不把“讲什么”和“凭什么讲、能讲到哪里”拆成两次交接。它读取本目录 `lawyer-ip-position/assets/position.yaml` 的快照，维护 `assets/planning-board.yaml`，并生成图文链唯一的 `content_brief.md`（v2）。

它不读取成熟视频套件的 Planner、Position 或视频 handoff；成熟套件只能作为方法论参考，不能成为本 Skill 的运行时前置条件。

## 输入

- 必需：本目录 Position 的 `position_snapshot`；以及主题、问题、材料或它们的组合。对外内容还须有律师已确认的项目级 `publisher_profile`。
- 可选：法规、案例、旧文、讲座转录、客户问题摘要、运营反馈。

只有链接或题目时，明确标为“原文未展开”或“待补支撑材料”；不能假装已核验原始内容。

## 工作流

1. **读取本地 Position 与发布身份**：确认目标受众、内容主线、平台角色、主视角和公开边界；对外内容从项目级身份源读取律师已确认的 `publisher_profile`。若定位仍待确认，暂停规划或把限制写入计划；身份未确认则退回 Position 首次使用闸门。
2. **建立内容计划**：生成 `content_job_id`，识别输入是主题驱动、材料驱动或混合输入，并判断单条、组稿或系列。
3. **同时筛选主题与素材**：每项素材登记来源、跟包强度、公开性、脱敏状态和时效；同时确定 `main_task`、`suggested_angle`、`platform` 和 `must_avoid`。
4. **处理缺口**：素材不足、来源不明或公开性不清时写入 `material_gaps`；下游 Draft 不得自行补写。
5. **落盘并交接**：更新 `assets/planning-board.yaml`，将已确认 `publisher_profile` 原样写入 v2 `content_brief.md` 后交给 `lawyer-ip-draft`；并不替律师完成复核或发布确认。

## 硬约束

- 每个 brief 必须同时有传播任务和 `source_materials`；任一缺失时只能是未就绪计划。
- `must_avoid` 必须非空，或明确写“无（律师已确认）”。
- 客户/案件材料只登记可追溯的脱敏摘要、来源和公开边界；不把客户正文全文放进素材包。
- `review`、`blocked` 或 `pending` 材料不能被标作可公开事实。
- `position_snapshot.source` 必须指向本目录 `lawyer-ip-position/assets/position.yaml`；不得指向其他目录。
- `publisher_profile` 只能来自律师确认的项目级身份源；不得从素材、作者简介、旧卡片或文件名补写，且不把身份源写回 Skill 安装目录。

## 输出验收

- `content_brief.md` 符合 [`references/content-brief-contract.md`](references/content-brief-contract.md) v2；
- `content_job_id`、`position_snapshot`、主题判断、素材边界与缺口一次性交接；
- 对外 brief 的 `publisher_profile` 与项目级已确认身份源逐字段一致；
- 规划看板可追溯本次 brief，但不含自动发布或自动回写命令。
