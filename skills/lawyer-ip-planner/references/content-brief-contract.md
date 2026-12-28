# content_brief 契约（v2：统一规划 + 人工复核）

`content_brief.md` 是图文链的轻量任务载体。它是“律师IP图文 Skill 套件”自己的任务契约，不替代其他套件的任务契约，也不读取后者的状态。Skill 间以 brief 和明确产物接力，不互相调用脚本。

## 一、谁写什么

| 字段 | 写入者 | 说明 |
|---|---|---|
| `brief_version` | 全部 | 当前固定为 `2` |
| `content_job_id` | `lawyer-ip-planner` | 本次图文内容的唯一标识；回流沿用 |
| `position_snapshot` | `lawyer-ip-planner` | 当前项目 `lawyer-ip/state/position.yaml` 的路径、项目标识、版本、受众和主视角摘要 |
| `audience` / `positioning` | `lawyer-ip-planner` | 从本套件定位快照读取后为本次内容具体化 |
| `platform` | `lawyer-ip-planner` | `xhs-card` / `moments` / `wechat-long` / `poster` 等 |
| `main_task` / `suggested_angle` / `must_avoid` | `lawyer-ip-planner` | 传播任务、切入方向和硬红线 |
| `source_materials` | `lawyer-ip-planner` | 来源、跟包强度、公开边界、脱敏和时效状态 |
| `material_gaps` | `lawyer-ip-planner` | 不足以支持成稿的缺口；下游不得臆补 |
| `publisher_profile` | 律师确认、Planner 原样带入 | 对外展示姓名、专业标签和分享范围；首次使用按 [`publisher-identity-contract.md`](publisher-identity-contract.md) §六询问，后续节点不得推测 |
| `master_version` | `lawyer-ip-draft` | 母版版本；母版变动后派生稿须更新 |
| `status` | Draft / 律师 | 见下方状态机 |

`source_materials` 每项至少有 `material_id`、`source`、`follow_strength`（`full_text` / `excerpt` / `reference_only`）、`publicability`（`publish` / `redact` / `review` / `blocked`）、`deidentification` 和 `freshness`。`review`、`blocked` 或 `pending` 不能被 Draft 当作可公开事实。

## 二、正文三区块

1. **判断摘要**：核心观点、适用条件、例外。
2. **原文摘录**：可定位的引用片段及来源；来源未展开时明确写出。
3. **风险提醒**：脱敏、法源时效、表达边界和待补信息。

## 三、C-xxx 主张台账（Draft 维护）

母版中每条法律或事实主张对应一行：

| 字段 | 说明 |
|---|---|
| `id` | `C-001` 自增 |
| `claim` | 主张文本 |
| `status` | `fact` / `inference` / `quote` / `source_assertion` |
| `publicability` | `publish` / `redact` / `review` / `blocked` |
| `allow_rewrite` | `yes` / `no`；`no` 的法律结论、金额、日期或否定边界不得被平台稿改写 |
| `source` | `material_id` + 可定位来源 |
| `限定` | 适用条件与例外 |

## 四、人工复核，不设 Reviewer Skill

Draft 先产出 `母版.md`、`主张台账.json` 与 `律师复核记录.md`。律师必须在记录中对以下五项逐项作出“通过 / 修改 / 不通过”判断：

1. 事实是否与来源一致；
2. 法源是否有效、是否需要更新；
3. 案例能否支持该类比；
4. 保密、脱敏和公开边界是否足够；
5. 表达是否越过个案结论、承诺或营销边界；发布画面是否含微信号、手机号、二维码 / 扫码话术、公众号引导、私信领取、资料包或完整 URL 等站外引流要素。

人工复核通过后，律师将 `status` 改为 `master_approved`，并在平台稿 / 渲染前明确保留记录路径。自动检查只能提示缺项，不能代替这项签核。

## 五、状态机

```text
planning_ready
  → drafting_master
  → needs_master_review
  → [律师人工复核：律师复核记录.md]
  → master_approved
  → drafting_platform
  → render_ready（仅视觉交付时）
  → publish_approved（律师确认；可发布 ≠ 已上传）
```

- 律师不通过时，状态回到 `drafting_master`；平台稿不得绕过 `master_approved`。
- `master_version` 不匹配（母版已改、派生稿未更新）时为 `blocked`，必须重派生。
- Render 仅接受 `master_approved` 且 `render_handoff.ready: true` 的视觉稿。
- 回流卡可生成 `next_topic_leads` 和 `position_review_signal`，但不能直接写回定位、计划或发布状态。

## 六、最小 YAML 头示例

```yaml
brief_version: 2
content_job_id: ip-20260811-ai-compliance-001
position_snapshot:
  source: <项目>/lawyer-ip/state/position.yaml
  project: <项目标识>
  version: 2026-08-11
  audience: AI 创业公司法务与产品负责人
  stance: 中立
platform: xhs-card
main_task: 帮产品负责人识别上线前应先确认的三类风险
suggested_angle: 从“上线前最后一晚”倒推判断顺序
must_avoid:
  - 不承诺审批或备案结果
source_materials:
  - material_id: M-001
    source: 《生成式人工智能服务管理暂行办法》第四条
    follow_strength: excerpt
    publicability: publish
    deidentification: not_needed
    freshness: 2026-08-11
material_gaps: []
publisher_profile:
  display_name: 示例律师
  professional_tag: 法律 AI · 企业合规
  share_scope: external
master_version: v1
status: planning_ready
```

## 七、项目状态路径

- `position_snapshot.source` 必须指向当前项目的 `lawyer-ip/state/position.yaml`；不得指向 Skill 安装目录、其他项目或示例文件。
- `position_snapshot.project` 由 Position 状态的 `project` 字段原样带入，用于确认本次 brief 属于哪个项目。
- `planning_ready` 还须填写 `version`、`audience`、`stance`。版本与当前定位一致，立场与 `target_audience.stance` 一致且为劳动者方、公司方或中立。待确认时保留未就绪计划。脚本核对受众摘要已填，交接前另核其含义与定位相符。
- 安装目录只保留示例与空白模板；没有项目状态目录时，Planner 退回 Position 初始化，不回退安装目录。
