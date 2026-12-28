---
name: lawyer-ip-position
description: 律师IP图文 Skill 套件的 Position 节点。用于为随书图文分发明确服务对象、核心问题、内容主线、平台角色、表达边界和账号主视角，并维护当前项目的 lawyer-ip/state/position.yaml。不要用于视频 IP 套件的定位状态、选题与素材规划、成稿、人工复核、渲染或发布。
license: CC-BY-NC
metadata:
  version: "0.4.1"
  homepage: https://github.com/cat-xierluo/legal-skills
---

# Lawyer IP Content Position

## 唯一职责

本 Skill 只回答：**这套图文内容持续为谁解决什么问题，并以什么边界和视角表达。**

它维护当前项目的 `<项目>/lawyer-ip/state/position.yaml`，为本项目的 `lawyer-ip-planner` 提供可追溯的 `position_snapshot`。Skill 安装目录只保留 `position.example.yaml`（参考）和 `position.template.yaml`（空白初始化模板），不保存运行状态。可借鉴通用 IP 定位方法，但不读取、写入或复用其他套件的状态文件。

## 项目状态目录

运行状态不属于 Skill 安装目录。按以下顺序确定当前项目：

1. 律师明确指定的项目目录；
2. `LAWYER_IP_PROJECT_DIR` 环境变量；
3. 当前工作目录中的 `lawyer-ip/state/`（如果已存在）；
4. 都没有时，询问律师本次项目目录；不得回退到 Skill 安装目录，也不得读取其他项目状态。

首次使用时，从 `position.template.yaml` 初始化空白状态到 `<项目>/lawyer-ip/state/position.yaml`；不要复制 `position.example.yaml` 作为真实定位。可执行 `mkdir -p <项目>/lawyer-ip/state && cp assets/position.template.yaml <项目>/lawyer-ip/state/position.yaml`。若检测到旧版安装目录中的 `assets/position.yaml`，先询问律师是否迁移到当前项目；迁移后不再写回安装目录。

## 适用与不适用

适用：启动或收窄图文内容方向；调整目标读者、内容主线、平台角色、表达边界或账号主视角；把律师已确认的定位沉淀为本套件状态。

不适用：为视频链更新定位；判断某批材料该讲什么（用本目录 `lawyer-ip-planner`）；写图文、审核、渲染或发布。

## 输入

- 律师已确认或待校准的专业领域、服务对象、真实客户问题与既有内容；
- 可选：平台现状、内容数据、过往定位结论。

信息不足时列出待律师确认项，不从履历或热点臆断长期业务方向。

## 工作流

1. **确认项目状态目录**：按上述规则确定当前项目；没有时询问律师。首次使用从 `position.template.yaml` 初始化空白状态，不复制示例作为真实定位。
2. **首次使用先确认发布身份**：若当前项目没有律师已确认的 `publisher_profile`，先逐项询问 `display_name` / `professional_tag` / `share_scope`，按总控节点 [`../lawyer-ip-planner/references/publisher-identity-contract.md`](../lawyer-ip-planner/references/publisher-identity-contract.md) §六保存到 `<项目>/lawyer-ip/state/publisher_profile.yaml`（或律师明确指定的项目状态目录）；不得默认、推断或写入 Skill 安装目录。
3. **整理五维信息**：服务对象、核心问题、内容主线、平台角色、记忆点/表达边界。
4. **收窄并标注不确定性**：主线超过一条或受众相互冲突时，说明取舍依据，保留待确认项；不替律师拍板。
5. **写入项目 Position 状态**：更新 `<项目>/lawyer-ip/state/position.yaml` 的版本、项目标识、受众、主视角、主线、平台角色和公开边界。发布身份仍由项目级 `publisher_profile.yaml` 单独维护，不混入定位状态。
6. **交出定位快照**：向本项目 `lawyer-ip-planner` 提供路径、版本、项目标识、受众、主视角、本轮边界摘要和已确认发布身份源；不初始化或代写主题、素材、平台稿。

## 硬约束

- `content_mainline` 必须是一条可连续表达的专业主线；多条候选须标明尚待律师确认。
- `target_audience.stance` 只填一个值。初始为 `待确认`，律师确认后填 `劳动者方`、`公司方` 或 `中立`。未知时保留 `待确认`，不得推断为中立。
- `public_boundaries` 至少包含不承诺、保密/脱敏和个案表达边界；缺项时显式标为待补充。
- 运行状态只能写入当前项目的 `lawyer-ip/state/`；Skill 安装目录只读。没有项目目录时询问律师，不回退安装目录，不读取其他项目状态。
- `project` 必须填写为律师确认的项目名称或标识；不得使用示例值。
- 旧版安装目录状态只能在律师明确同意后迁移到当前项目；迁移后不得继续写回安装目录。
- 首次使用且没有已确认 `publisher_profile` 时不得直接交接；换人使用须重新确认发布身份，并在后续 `律师复核记录.md` 留痕。
- 本 Skill 不依赖其他套件的任何状态文件。日后如需与其他套件合并，应另立迁移决策并显式映射字段，不能通过隐式共享文件处理。

## 输出验收

- `<项目>/lawyer-ip/state/position.yaml` 为合法 YAML，含 `version`、`project`、`target_audience`、`content_mainline`、`platform_roles`、`public_boundaries`；
- 交给 Planner 前逐项核对 `position_snapshot` 的来源、项目标识、版本和立场与本项目定位一致。项目标识未填或不符、立场为多选或整串枚举提示时，退回填写。立场为 `待确认` 时明确列为待办，只供未就绪计划使用。
- 安装目录未被修改；没有项目状态目录时已明确询问，未静默回退；
- 对外内容的首次交接同时给出项目级发布身份源，且三个字段均有律师明确确认；
- 未确认内容均保留为待确认，不伪造成既定定位。
