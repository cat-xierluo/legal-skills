---
name: lawyer-ip-draft
description: 律师 IP 图文分发套件的成稿节点。应在本目录的 lawyer-ip-planner 已交付 v2 content_brief 后使用：先起草可审阅母版和主张台账，等待律师人工复核，再派生小红书/朋友圈卡片、公众号长文或海报文案。不要用于定位、主题或素材规划（用本套件的 lawyer-ip-position / lawyer-ip-planner）、律师专业复核与发布决定（由律师完成）、图片渲染（用 lawyer-ip-render）或回流拆卡（用 lawyer-ip-reflux）。
license: CC-BY-NC
metadata:
  version: "0.3.2"
  homepage: https://github.com/cat-xierluo/legal-skills
---

# Lawyer IP Draft

成稿节点落实 ch15 的“母版优先、先审后派生”。它分为两个不可跳过的模式：先交付母版供律师审，再在 `master_approved` 后生成平台文案。这样把专业判断留在人工闸门中，而不是伪装成一个 Reviewer Skill。

## 一、唯一职责与边界

**只负责**：

- 将 Planner 交付的 `content_brief.md` 落成可审阅的 `母版.md`；
- 为每一法律或事实主张维护 `主张台账.json`（`C-xxx`）；
- 生成 `律师复核记录.md` 的待复核清单，并等待律师填写；
- 在律师签核后，按平台派生 `卡片文案与排版.md`、公众号稿或海报文案；
- 对派生稿执行 `must_avoid`、只减不增、风险等级、`master_version` 与发布画面零站外引流五项机械校验；视觉稿才输出 Render 所需的 `卡片_manifest.json`。

**不负责**：重做定位、主题或素材判断；确认法源和案例是否最终可用；代替律师批准发布；生成 PNG/HTML；自动修改 Planner 的计划。

## 二、输入与拒收

必需输入为 v2 `content_brief.md`，其中必须已有：`content_job_id`、`position_snapshot`、`audience`、`platform`、`main_task`、`must_avoid`、`source_materials` 与 `status: planning_ready`。对外平台稿还须有律师明确确认的 `publisher_profile`；Draft 不得从作者简介、文件名或旧卡片推测它。

- 缺 `must_avoid`、`source_materials` 或定位快照：拒收并退回本目录的 `lawyer-ip-planner`，不由 Draft 臆补。
- `position_snapshot.source` 是当前项目 `lawyer-ip/state/position.yaml` 的路径；Draft 只读 brief，不假设 Skill 安装目录有 `position.yaml`，也不读取其他项目状态。
- 存在 `publicability: blocked` / `review`、`deidentification: pending` 或时效待核验的关键依据：不得把它写成可公开事实；在母版和复核记录中明确标红。
- 若用户只要纯文字公众号稿，仍先走母版与人工复核；不创建 Render manifest。

## 三、模式 A：母版与人工复核

### Step 1 · 起草母版

产出 `母版.md`：核心判断、每条依据、适用条件、例外、风险边界均指向 `C-xxx`。首次 `master_version: v1`，修订递增。

### Step 2 · 建主张台账

`主张台账.json` 的字段以 [`../lawyer-ip-planner/references/content-brief-contract.md`](../lawyer-ip-planner/references/content-brief-contract.md)（总控节点内）为准。法律结论、精确金额/日期、否定边界、许可或行动路径通常应标 `allow_rewrite: no`。

### Step 3 · 交律师复核

生成 `律师复核记录.md`，逐项列出：事实、法源时效、案例类比、保密/脱敏、表达边界，并给出“通过 / 修改 / 不通过”栏。表达边界必须包含发布画面零站外引流复核。将 brief 状态设为 `needs_master_review`。

到此停止。只有律师本人完成记录并将状态明确改为 `master_approved`，才能进入模式 B；不通过则回到 `drafting_master` 修订母版。

## 四、模式 B：平台派生（只在 `master_approved` 后）

### Step 4 · 派生平台文案

- `xhs-card`：产 `卡片文案与排版.md`。每页须有页面角色、标题/短文案、对应 C-xxx、版式层级、来源公开性和不可改写限定词；默认 `3:4 / 1080×1440`。
- `moments`：一项判断加一个下一步动作。
- `wechat-long`：完整背景、规则、案例、例外与行动建议；无图时到此结束。
- `poster`：活动信息、主题文案与排版说明；对外发布画面不预留二维码或联系方式，确需引流时另放平台允许的位置。

视觉稿的 `publisher_profile` 缺失、为占位符或未由律师明确确认时，停止在平台文案阶段，不生成 manifest。

### Step 5 · 运行五项派生校验

1. **must_avoid 逐条核对**：不得违反任何红线。
2. **只减不增**：不得新增未经审定的法律判断或事实。
3. **风险等级不变**：不得扩张 C-xxx 的主语、范围、时间、因果或限定词。
4. **母版版本一致**：派生稿 `master_version` 必须等于当前母版；母版修改后旧派生稿为 `stale`。
5. **发布画面零站外引流**：小红书、朋友圈等对外发布画面的文案与排版 spec 不得出现微信号（含 wx / vx / weixin 账号）、手机号、二维码 / 扫码话术、公众号引导、私信领取、资料包或完整 URL。署名只保留律师已确认的姓名与专业标签；引流信息只放平台允许的正文、评论区或主页简介，不依赖 Render 兜底。

视觉交付还须扫描手机号、案号、身份证号、绝对路径及 token 特征；命中后将对应主张降至至少 `publicability: review`，不得交 Render。

### Step 6 · 按需交 Render

仅需要视觉产物时，生成 `卡片_manifest.json`，其中明确：

```yaml
status: master_approved
approvals:
  master_approved: true
  publisher_identity_approved: false
  publish_approved: false
  review_record: 律师复核记录.md
render_handoff:
  ready: true
```

`publisher_identity_approved` 与 `publish_approved` 仍须由律师确认。Render 只能执行版式和机械 QA，不能改变上述审批含义。

## 五、完成标准

母版阶段完成的最低产物：`母版.md`、`主张台账.json`、`律师复核记录.md` 与 `status: needs_master_review`。

派生阶段完成的最低条件：有律师完成的复核记录、`status: master_approved`、五项校验均通过；视觉稿另有 `卡片文案与排版.md` 与可被 Render 接收的 manifest。

本 Skill 保证内容可审阅、可追溯、可派生；专业判断、姓名身份确认和发布决定始终由律师承担。
