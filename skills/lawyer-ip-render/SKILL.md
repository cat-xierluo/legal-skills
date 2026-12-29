---
name: lawyer-ip-render
description: 律师 IP 图文分发套件的静态卡片渲染节点。应在 lawyer-ip-draft 已完成平台视觉文案、律师已签核母版及发布姓名/专业标签后，将卡片方案生成带逐页页眉标签和页脚姓名的单文件 HTML、3:4 或 9:16 竖屏 PNG、渲染 manifest 与视觉质检报告。不要用于：起草或改写法律观点（用 lawyer-ip-draft）、代替律师作事实法源、保密或身份展示审核、横屏 16:9、Live Photo、视频或自动发布平台。
license: CC-BY-NC
metadata:
  version: "0.7.5"
  homepage: https://github.com/cat-xierluo/legal-skills
---

# Lawyer IP Render

把已审核的卡片方案渲染成基础法律人可以直接找到、打开和检查的静态交付包。PNG 是正式交付物，HTML 是可编辑、可重复导出的规范中间产物。

## 一、职责与边界

只做五件事：

1. 把逐页卡片方案落成单文件 HTML。
2. 用本机 Chrome、Chromium 或 Edge 按 `1080×1440` 或 `1080×1920` 逻辑画布逐页导出 PNG；默认 `png_scale=2`，实际为 `2160×2880` 或 `2160×3840`。
3. 独立复核真实 HTML 与 PNG 的尺寸、页序、溢出、下半屏功能区和敏感展示项。
4. 把交付包放进当前项目；没有项目时放到桌面，并在完成后打开目录。
5. 把已批准的专业标签放在每页页眉、律师姓名放在每页页脚，并核对整套一致。

不得新增、删减或改写法律判断。内容装不下时，退回 `lawyer-ip-draft` 缩短文案；不要通过缩到不可读字号或擅自改写来通过渲染。

## 二、输入门槛

必需：

- `卡片文案与排版.md`
- `卡片_manifest.json`，且 `status` 为 `master_approved` 或 `publish_approved`
- `卡片_manifest.json.render_handoff.ready=true`
- `卡片_manifest.json.publisher_profile` 已包含 `display_name / professional_tag / share_scope`
- 对外稿 `卡片_manifest.json.approvals.master_approved=true` 且 `publisher_identity_approved=true`
- `主张台账.json`
- `律师复核记录.md`
- 当前 `master_version` 及三项材料在交接 manifest 中的 SHA-256；材料须声明相同版本，具体格式见 `references/card-render-contract.md` §4。

旧版 Draft 未提供版本、材料声明或摘要时，先按 [旧版交接补齐步骤](references/card-render-contract.md#旧版-draft-交接补齐) 交回上游补齐并重新确认；缺项不得渲染，旧就绪标志不能代替本次核对。

可选：用户指定输出目录、项目目录、主题名和八个视觉预设之一（完整 token 与选择表见 `references/visual-system.md` §4）：

- 纸感与编辑系：`professional-paper`（默认）、`warm-serif-editorial`、`clear-infocard`
- 权威与深色系：`classic-navy-gold`、`steady-dark`、`ink-stamp-red`
- 理性与极简系：`grid-tech-blue`、`soft-gray-trust`

按内容信号选择预设，渲染前给 2—3 个候选并说明理由；不要连续两套卡组用同一预设（防固化规则见 visual-system.md）。

`render_handoff` 必须逐字段核对（缺一即停止导出）：

- `card_count`：数字，等于 HTML 页数；
- `roles`：数组，与 HTML 页面角色序列完全一致；
- `html_required: true`、`png_required: true`；
- `canvas`：对象 `{ratio, width, height}`，不能写成字符串；
- `layout_plan`：逐页含 `index / role / skeleton / density / lower_fill`，`index` 从 1 起；后三项只能使用脚本白名单，骨架与角色须符合 `SKELETON_ROLES`。

`render_handoff.canvas` 必须选择一个竖屏规格：

- `3:4 / 1080×1440`：默认，适合小红书常规多图卡片。
- `9:16 / 1080×1920`：适合手机全屏长卡、竖屏故事和长图视觉。

不要把 `16:9` 写成竖屏比例；`16:9` 表示横屏，本 Skill 会明确阻断。

`render_handoff.layout_plan` 还必须逐页声明 `index / role / skeleton / density / lower_fill`。缺少布局计划、布局计划与 HTML 不一致、4–10 页卡组不足 3 种骨架或连续使用同一骨架时，停止正式渲染。

导出器默认使用 `--png-scale 2`；`canvas` 仍记录逻辑画布，PNG 物理分辨率等于逻辑画布乘以 `png_scale`。只有兼容旧流程时才显式传 `--png-scale 1`。

输入仍为 `needs_master_review`，或 `render_handoff.ready` 不为 true，或未由律师签核母版时停止正式渲染。用户只想看草图时可以生成 HTML 预览，但不得把 PNG 标为正式交付，也不得写入验证通过状态。

## 三、执行流程

### Step 1 · 读取规则并规划页面

先读：

- `references/card-render-contract.md`：交付、状态与失败语义
- `references/visual-system.md`：页面角色、竖版填充和视觉预设
- `references/layout-fill-system.md`：从 Visual Card 抽取的逐页布局计划、模块层级、系列变化和自动审计标记
- `../lawyer-ip-planner/references/publisher-identity-contract.md`（总控节点内）：发布身份来源、展示、复核与失败语义

逐页确认 `cover / context / ledger / workflow / comparison / evidence / quote / closing` 角色，并先写 `Page N / role / content signal / skeleton / density / lower-fill`。每页只承担一个理解目标；开始 HTML 前必须回答“下半屏由什么承载”。至少包含 cover、两个内容角色和 closing；内容不足时减少页数或改用 quote，不凑页。

### Step 2 · 解析输出目录

<!-- skill-lint:constraint OUTPUT-ROUTING -->
必须按“用户指定目录 → 当前项目目录 → 桌面”的顺序选择输出位置。调用发生在案件、书稿或内容项目中时，把该项目绝对路径传给 `--project-dir`；不要把产物写入 Skill 安装目录。

默认任务目录：

```text
律师IP内容产出/YYYYMMDD-HHMM-主题/
```

### Step 3 · 生成规范 HTML

复制 `assets/xhs-card-template.html` 到任务工作区后替换占位内容。所有动态文字按纯文本处理并做 HTML 转义；需要换行时只用 `<br>`；不得把素材原文、模型输出或用户输入当作 HTML 直接插入。模板内置审计脚本必须原样保留（包括空白），否则导出会被拒绝。保留：

- 每页根节点 `.vc-card[data-vc-card][data-vc-role]`
- 每页根节点的 `data-vc-skeleton` 与 `data-vc-density`
- 每页根节点的 `data-vc-publisher-name` 与 `data-vc-publisher-tag`
- `?vc-card=N` 单卡导出逻辑
- `data-vc-zone`、`data-vc-text`、`data-vc-lower-anchor`、`data-vc-density-box` 检查标记
- 内容页的 `data-vc-module-weight="primary|secondary|support"` 与大模块内部 `data-vc-info-type`
- 页面内置的 `vc-audit-result` 渲染审计
- 每页页眉唯一的 `[data-vc-publisher-tag]` 与页脚唯一的 `[data-vc-publisher-name]`

正文中不得出现字面 `\n` 转义符；多行标题使用 `<br>`。导出器和独立验证器都会将字面转义符视为生成缺陷并阻断。

<!-- skill-lint:constraint SERIES-LAYOUT-FILL -->
整套卡片共享一个视觉预设，但 4–5 页至少使用 3 种页面骨架；同一骨架不得连续出现，整套最多重复两次。除封面外，每页必须具有主、次、辅助三层模块。高度超过 220px 的大模块必须含至少两种内部信息类型，不能用空壳大框伪造页面填充。

<!-- skill-lint:constraint CONTENT-IMMUTABLE -->
HTML 只能调整换行、字号、间距、骨架和视觉层级；不得改变主张的主体、范围、时间、因果强度、风险等级或限定词。

<!-- skill-lint:constraint PUBLISHER-IDENTITY -->
姓名与专业标签必须从 manifest 原样进入每页根属性和可见页眉/页脚。不得保留“某某律师/律师姓名/待补充”等占位符，不得只在封面显示，不得因版面不足静默缩写。对外稿未取得律师的 `publisher_identity_approved=true` 时停止正式渲染。

### Step 4 · 导出交付包

运行：

```bash
python3 scripts/export_card_delivery.py \
  --html /绝对路径/卡片.html \
  --manifest /绝对路径/卡片_manifest.json \
  --topic "主题" \
  --ratio 9:16 \
  --project-dir /绝对路径/当前项目 \
  --supporting /绝对路径/卡片文案与排版.md \
  --supporting /绝对路径/主张台账.json \
  --supporting /绝对路径/律师复核记录.md
```

三项 `--supporting` 均为必需；缺项、版本或摘要不符时在启动浏览器前停止。审核材料保留在本机受控任务目录，不随发布图片上传；不要分享整个包含台账的交付目录。

`--ratio` 可省略；省略时以 manifest 为准，填写时必须与 manifest 一致。没有项目目录时省略 `--project-dir`，脚本自动写入桌面。脚本不覆盖已有非空任务目录；重跑时生成新时间戳目录或显式指定新的 `--output-dir`。

### Step 5 · 独立验证

生产脚本没有资格给自己签发完成状态。取得上一步输出路径后运行：

```bash
python3 scripts/verify_card_delivery.py /绝对路径/任务目录
```

<!-- skill-lint:constraint HTML-CANONICAL-PNG-FINAL -->
正式交付必须同时包含规范 HTML 和与页数一致的 PNG；PNG 必须匹配 manifest 声明的“逻辑画布 × `rendering.png_scale`”，缺页、错序、旧哈希、比例、倍率或尺寸不符一律失败。旧包没有倍率字段时按 1 兼容。

<!-- skill-lint:constraint RENDERED-GEOMETRY -->
正式交付必须通过真实浏览器渲染审计，不得出现卡片越界、文本溢出、分区重叠、连续两段低填充、模块层级缺失、大模块内部信息单一或下方 25% 无功能锚点。活跃构图低于 78% 一律失败。

<!-- skill-lint:constraint NO-INTERNAL-MARKERS -->
发布画面不得显示 `C-001` / `DEC-001` 一类内部编号、绝对路径、完整 URL、微信号、手机号或站外引流提示，也不得出现字面 `\n`；这些信息只保留在审核与生成记录或平台允许的位置。

独立验证会连读同一文本块内被空白、换行或 `strong`、`cite` 等行内标签拆开的固定引流短语，不跨段落、卡片或表格单元格拼词。文字检查也能识别被 `bdi` 拆开的短语，但交付 HTML 仍不允许使用 `bdi`。普通平台私信说明可以保留。谐音、暗示和其他变体仍须人工结合上下文复核。

<!-- skill-lint:constraint IDENTITY-EVERY-PAGE -->
独立验证必须确认每页可见专业标签和律师姓名分别与 manifest 完全一致；任一页缺失、重复、漂移或被裁切均失败。

独立验证器重新检查三项本地材料、版本、内容摘要与渲染快照；旧包缺少证据时不能沿用旧验证状态。此检查不证明法律内容正确、律师身份真实或防止全部记录被同时改写。

验证成功后脚本更新 manifest 为 `verified_needs_publish_approval`、生成 `视觉质检报告.md` 并打开输出目录。该状态不等于律师已经批准发布。

## 四、交付目录

```text
YYYYMMDD-HHMM-主题/
├── 00-整套卡片预览.html
├── 01-可直接发布PNG/
│   ├── xhs-01-cover.png
│   └── ...
├── 02-卡片文案与审核/
│   ├── 卡片文案与排版.md
│   ├── 主张台账.json
│   └── 律师复核记录.md
├── 03-生成记录/
│   ├── 卡片_manifest.json
│   └── 视觉质检报告.md
└── 使用说明.txt
```

## 五、依赖

### 系统依赖

| 依赖 | 用途 | 安装方式 |
|------|------|----------|
| Python 3 | 目录组织、导出与独立校验；只使用标准库 | macOS/Linux：通常由 Agent 环境提供；缺失时安装 Python 3 |
| Chrome / Chromium / Edge | HTML 真实渲染与 PNG 截图 | macOS：安装任一浏览器；Linux：安装 Chromium 或 Google Chrome |

### Python 包

无。不要安装 npm、Playwright、Pillow 或其他 Python 包。

脚本会自动查找浏览器。缺少依赖时必须保留已经生成的 HTML，明确提示“尚未生成正式 PNG”，不得把部分结果标为成功。

## 六、完成标准

- `export_card_delivery.py` 退出码为 0，只代表产物已生成。
- `verify_card_delivery.py` 退出码为 0 且最后输出 `CARD_DELIVERY_VERIFIED`，才代表机械交付约束通过。
- HTML 主动内容检查通过；交付后 HTML 被加入额外脚本、远程资源或事件属性时，独立验证必须失败。
- 人工仍需检查法律内容、整体审美、图片版权和平台发布效果。
- 人工还需确认姓名与专业标签确为本次发布主体；机械一致不等于身份授权永久有效。
- 最终回复给出可点击的绝对输出路径，并明确“PNG 发布前仍需律师确认”。

## 七、安全边界

- 卡片正文按纯文本处理；所有动态文字必须 HTML 转义，换行只使用受控 `<br>`。
- 导出前执行主动内容检查：除模板自带的固定审计脚本外，拒绝额外 `script`、`on*` 事件属性、`javascript:`、`iframe/object/embed`、远程 `src/href`、`meta refresh` 和 CSS 远程 `url()`；检查失败时在启动浏览器前终止。
- HTML 只允许标准 doctype 和完整的纯文本注释。CSS 会识别字符串边界并解码转义，阻断外部资源与主动内容。图片 data URI 必须使用受控类型。CSS 中的 SVG 纹理须为合法的静态 SVG，内部引用仅允许 `#` 锚点。
- 独立验证对交付 HTML 复检同一组规则；导出后 HTML 被篡改时验证失败，不签发 `CARD_DELIVERY_VERIFIED`。
- 浏览器导出使用临时网络隔离（DNS 阻断 + 不可用代理），不启用 `--allow-file-access-from-files`；网络隔离是第二道防线，不替代输入校验。
