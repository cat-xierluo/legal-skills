---
name: lawyer-ip-reflux
description: 律师 IP 图文分发套件的回流节点。应在内容已发布或已获得真实反馈后，把内容拆回选题、观点、问答、案例、表达五类卡，登记退役状态，并生成下一轮供同套件 lawyer-ip-planner 读取的选题线索和人工定位复盘信号。不要用于改已发布内容、自动改定位/计划/成稿参数、替律师决定入库层级。
license: CC-BY-NC
metadata:
  version: "0.2.2"
  homepage: https://github.com/cat-xierluo/legal-skills
---

# Lawyer IP Reflux

发布不是终点。回流将已验证或已暴露问题的内容转成下一轮可用线索，但保持克制：它只读 `content_brief`，不自动修改 Position、Planner 或已发布内容。

## 一、唯一职责与边界

**只负责**：拆解选题 / 观点 / 问答 / 案例 / 表达五类卡；标记 `可用` / `限用` / `过期` / `禁用`；沉淀律师复核意见；生成 `next_topic_leads` 与 `position_review_signal`。

**不负责**：自动改 `content_brief` 字段、自动写入 `positioning.yaml` 或 planning board、重写内容、替律师决定入库层级或发布状态。

## 二、输入

- 已发布或已取得真实反馈的母版、平台稿及 v2 `content_brief.md`；
- `律师复核记录.md`（缺失时标“回流不完整”，仍可拆卡）；
- 可选的发布表现、客户追问、评论、咨询和法规/案例更新。

## 三、工作流

1. **拆五类卡**：为每张卡记录来源、可复用范围、例外与更新触发条件。
2. **过三道关**：来源、脱敏、可复用边界；不明来源或公开边界的卡不得标“可用”。
3. **登记退役状态**：新规、典型案例或公开边界变化触发降级，不删除历史判断。
4. **生成下一轮输入**。将 `next_topic_leads`（目标受众、问题、可用素材、缺口、建议平台）交到当前项目的 `lawyer-ip/content-jobs/` 或 `lawyer-ip/state/`。把项目内清单位置交给同套件的 [lawyer-ip-planner](../lawyer-ip-planner/SKILL.md) 作为候选输入。链接仅供查阅技能说明，不向安装目录写入，不直接生成新 brief。
5. **生成定位复盘信号**：只汇总按月人工复盘所需的信号，例如“某受众持续追问”“平台角色可能不匹配”。Position 是否更新由律师决定。

## 四、硬约束

- 不自动改 Draft、Planner 或 Position 的文件与参数。
- 不写 Skill 安装目录；不读取其他项目状态。
- 每张卡必须有来源、退役状态与更新触发条件；没有则不入库。
- 律师在 `律师复核记录.md` 中提出的修改，应沉淀到对应卡的可复用边界，而不是被遗忘。

## 五、输出验收

- 五类回流卡及其退役状态；
- `next_topic_leads` 清单及其在当前项目中的位置，可供同套件规划技能读取；
- `position_review_signal`，仅供人工月度复盘；
- 未自动写回任何上游状态的明确记录。
