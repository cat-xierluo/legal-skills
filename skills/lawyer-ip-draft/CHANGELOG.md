# 变更日志

## [0.3.4] - 2026-12-29

### 修复
- 视觉稿向 Render 交接时随附母版版本和三份本地材料的摘要，说明缺项、签核未完成和材料变动时的处理。纯文字交付不受影响。
- Render 尚无证据脚本时提供本地摘要计算方法，并说明旧版 Render 不会自动核验。

## [0.3.3] - 2026-12-26

### 修复
- 修正对外展示未获批准却标为就绪的交接示例，补齐身份、画布、页序、逐页布局和交付格式的来源与核对条件。区分内部稿、对外稿与发布批准，纯文字稿仍免交渲染清单。

## [0.3.2] - 2026-12-04

### 文档
- 明确 `position_snapshot.source` 指向当前项目 `lawyer-ip/state/position.yaml`；Draft 只读 brief，不读取 Skill 安装目录或其他项目状态。

## [0.3.1] - 2026-09-13

### 变更

- 决策记录中的内容生产协作方统一切换为 `content-factory`。

## [0.3.0] - 2026-08-23

### 变更
- 把旧 Drafter 与 Reviewer 的站外引流规则映射到五 Skill 架构：Draft 起草源头执行第五项机械校验，律师在 `律师复核记录.md` 复核表达边界；不恢复 Reviewer Skill。
- 小红书、朋友圈等对外发布画面不得出现微信号、手机号、二维码 / 扫码话术、公众号引导、私信领取、资料包或完整 URL；引流信息只可放平台允许的正文、评论区或主页简介。

## [0.2.0] - 2026-08-11

### 变更
- 更名为 `lawyer-ip-draft`，与视频和图文共用的 `lawyer-ip-*` 命名对齐。
- 拆为“母版 → 律师人工复核 → 平台派生”两个模式；未获 `master_approved` 时停止派生。
- 由本套件的 `lawyer-ip-planner` 一次性交接主题、素材、定位快照和风险边界；不再接受三段式上游。
- 视觉 manifest 改用 `approvals`、`render_handoff.ready` 与 `律师复核记录.md`，供 `lawyer-ip-render` 按需读取。

## [0.1.0] - 2026-07-27

### 新增
- 首次创建 lawyer-content-drafter：律师 IP 内容运营套件的成稿节点（命门）。
- 起草可审阅母版 + 派生小红书/朋友圈普法卡片（主）、公众号长文/活动海报（可选）。
- 母版派生四校验：must_avoid 逐条核对 / 只减不增 / 风险等级不变 / master_version 一致。
- C-xxx 主张台账（allow_rewrite）+ publicability 双门禁 + 敏感信息正则扫描（方法论借自 transformer-content）。
- 产出"卡片文案 + 排版 spec"，不直接出图。

### 文档完善
- 补齐 CHANGELOG / DECISIONS / TASKS / LICENSE（CC-BY-NC）。
