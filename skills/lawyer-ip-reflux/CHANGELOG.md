# 变更日志

## [0.2.2] - 2026-12-26

### 文档
- 将下一轮候选线索的接收方指向同套件规划技能，区分同级技能入口与当前项目内的清单位置。

## [0.2.1] - 2026-12-04

### 文档
- `next_topic_leads` 写入当前项目 `lawyer-ip/content-jobs/` 或 `lawyer-ip/state/`，不写 Skill 安装目录；不读取其他项目状态。

## [0.2.0] - 2026-08-11

### 变更
- 更名为 `lawyer-ip-reflux`，输出统一回到本目录 `lawyer-ip-planner` 的下一轮候选输入。
- 复核沉淀改读 `律师复核记录.md`；新增只供人工月度复盘的 `position_review_signal`。
- 明确禁止自动修改 Position、Planner、brief 或发布状态。

## [0.1.0] - 2026-07-27

### 新增
- 首次创建 lawyer-content-reflux：套件回流节点，把成稿拆回五类卡片 + 登记退役状态。
- 五类卡（选题/观点/问答/案例/表达）+ 退役四态（可用/限用/过期/禁用）+ 主线素材归层。
- 复核意见沉淀进卡；只登记不自动回写（继承 teardown 克制）。

### 文档完善
- 补齐 CHANGELOG / DECISIONS / TASKS / LICENSE。
