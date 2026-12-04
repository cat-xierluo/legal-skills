# 律师 IP 运营专家套件（随书图文版）

> [已发布 v0.1.0](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/suite-lawyer-ip-graphics-0.1.0.zip)
> 整套源码 v0.1.1 待发布

本书第十五章的随书图文配套：把一项专业判断加工为可审阅的图文内容，并按需渲染为小红书 / 朋友圈普法卡片；也可交付公众号长文或海报文案。

套件刻意保持精简：只有五项能力，不为“选题”“素材”“复核”各设一个 Skill。主题和素材在规划时一起判断；律师复核是人工闸门，不伪装成一个自动化 Skill。

本套件仅策展与分发，不提供运行时编排或套件入口 Skill。

## 适用场景

- 为律师个人 IP 建立稳定的图文定位：服务谁、解决什么问题、在哪个平台建立什么心智；
- 把主题与素材放在同一轮判断中，形成可追溯的图文内容计划；
- 先交可审阅母版，律师人工复核后再派生小红书、朋友圈、公众号或海报文案；
- 需要图片时，把已审定文案渲染为 3:4 或 9:16 竖屏卡片；
- 发布后把内容拆回选题、观点、问答、案例、表达五类卡，形成下一轮线索。

## 不适用场景

- 不替代律师的事实、法源时效、案例类比、保密和表达边界判断；
- 不自动发布、不自动群发、不自动改定位或选题；
- 不覆盖视频脚本、剪辑、Live Photo 或成片制作；
- 不把“母版已生成”当作“律师已批准”或“内容已发布”。

## 包含的 Skills

| Skill | 在本套件中的作用 | 单独下载 |
| :--- | :--- | :--- |
| [lawyer-ip-position](../../skills/lawyer-ip-position/) | 稳定图文定位，维护定位快照；源码 v0.4.0 待发布 | [已发布 v0.3.0](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/lawyer-ip-position-0.3.0.zip) |
| [lawyer-ip-planner](../../skills/lawyer-ip-planner/) | 主题与素材统一规划，生成 v2 内容 brief；源码 v0.4.0 待发布 | [已发布 v0.3.1](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/lawyer-ip-planner-0.3.1.zip) |
| [lawyer-ip-draft](../../skills/lawyer-ip-draft/) | 母版、主张台账、律师复核交接与平台派生；源码 v0.3.2 待发布 | [已发布 v0.3.1](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/lawyer-ip-draft-0.3.1.zip) |
| [lawyer-ip-render](../../skills/lawyer-ip-render/) | 按需把已审定卡片方案渲染为 HTML / PNG 交付包；源码 v0.7.2 待发布 | [已发布 v0.7.1](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/lawyer-ip-render-0.7.1.zip) |
| [lawyer-ip-reflux](../../skills/lawyer-ip-reflux/) | 发布后拆五类卡，生成下一轮选题线索与复盘信号；源码 v0.2.1 待发布 | [已发布 v0.2.0](https://github.com/cat-xierluo/legal-skills/releases/download/v2026.12.01/lawyer-ip-reflux-0.2.0.zip) |

## 与书稿第十五章的节点对应

书稿表 15-1 把律师 IP 运营拆成八个节点；本套件是随书图文精简版，按下列方式映射。书稿主案例和附录使用的是简化说法，节点数略有差异；以表 15-1 为准。

| 书稿节点 | 本套件 |
| :--- | :--- |
| 定位 | `lawyer-ip-position` |
| 选题 + 素材收集 | `lawyer-ip-planner` |
| 法律观点整理 + 初稿生成 + 平台改写 | `lawyer-ip-draft` |
| 发布交付 | 律师人工确认（不设自动发布 Skill） |
| 知识回流 | `lawyer-ip-reflux` |
| 视觉渲染（书稿未单列） | `lawyer-ip-render`（按需） |

专业复核是 `lawyer-ip-draft` 内部的律师人工闸门，不是独立 Skill；发布是人工动作，不是自动节点。

## 建议使用方式

1. 先用 `lawyer-ip-position` 确认服务对象、核心问题、内容主线、平台角色和公开边界；首次使用先确认发布身份。
2. 用 `lawyer-ip-planner` 把主题与素材放在同一轮判断，生成 v2 `content_brief.md`；素材来源、公开性和脱敏状态必须登记。
3. 用 `lawyer-ip-draft` 先交母版与主张台账，律师在 `律师复核记录.md` 完成五查和双门禁后，才派生平台文案。
4. 需要图片时再用 `lawyer-ip-render`；纯公众号文稿可以不渲染。
5. 发布后用 `lawyer-ip-reflux` 拆卡、登记退役状态，把下一轮线索交回 `lawyer-ip-planner`；回流不自动改定位或计划。

## 安装方法

下载并解压套件 ZIP，把其中 `skills/*` 复制到 Agent 的 Skills 根目录；不要把套件外层目录当作单个 Skill 安装。五个成员应以同名兄弟目录一起安装，`../lawyer-ip-planner/references/` 的相对引用才成立。若只安装单个成员，需同时安装 `lawyer-ip-planner` 以提供共享契约；否则 `lawyer-ip-draft` / `lawyer-ip-position` / `lawyer-ip-render` 的跨 Skill 引用会断链。安装目录只读，不要把运行状态写回 Skills 目录。

`lawyer-ip-render` 需要本机 Chrome / Chromium / Edge 做 HTML 渲染与 PNG 截图；“选题与素材规划”节点的并发看板写入需要 macOS 或 Linux、Python 3 与 PyYAML 6.0 或更高版本。

## 项目状态与安装目录

安装目录只保留示例和空白模板；运行状态放在当前项目：

```text
<项目>/
├── lawyer-ip/
│   ├── state/
│   │   ├── position.yaml
│   │   ├── planning-board.yaml
│   │   └── publisher_profile.yaml
│   └── content-jobs/
│       └── <content_job_id>/
└── 律师IP内容产出/   # Render 的 PNG/HTML 交付包
```

- 没有项目目录时，Position / Planner 会询问律师；不会回退到 Skill 安装目录，也不会读取其他项目状态。
- 本书早期版本若指向安装目录 `assets/position.yaml`，首次运行会提示迁移到当前项目；迁移后不再写回安装目录。
- 多项目共用同一安装时，每个项目有自己的 `lawyer-ip/state/`；`content_job_id` 在项目内唯一。

## 人工复核与使用边界

- AI 不能从草稿直接进入可发布状态；母版必须经律师人工复核。
- 平台版只能删减、调语气，不得新增判断或改变风险等级。
- 客户/案件材料只登记可追溯的脱敏摘要，不把客户正文全文放进素材包。
- 发布画面不得出现微信号、手机号、二维码、完整 URL 或站外引流提示。
- Render 在启动浏览器前拒绝额外脚本、远程资源、事件属性和 `javascript:`；交付后被篡改时独立验证失败。
- 本套件没有调度器或自动发布能力；`publish_approved` 不等于已发布。

## 版本与许可证

当前套件版本为 `0.1.1`，尚未完成真实业务端到端验证。套件本身不设独立许可证；各成员 Skill 按其目录内 `LICENSE.txt` 分别授权，下载或使用套件不改变成员原有许可条件。成员均为 CC BY-NC 4.0，不得把整套宣传为可自由商用。
