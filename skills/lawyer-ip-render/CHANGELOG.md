# 变更日志

## [0.7.4] - 2026-12-27

### 修复
- 修复同一段落内用 `bdi` 或 `cite` 拆开固定引流短语时的漏检。文字检查保留段落、卡片和表格单元格边界，交付 HTML 仍不允许使用 `bdi`。

## [0.7.3] - 2026-12-26

### 修复
- 独立验证补查行内标签、空白和换行拆开的固定引流短语，避免跨段、跨卡或跨表格单元格拼词。保留普通平台私信说明及其他原有检查。

## [0.7.2] - 2026-12-04

### 修复
- 导出前增加主动内容检查：除模板自带的固定审计脚本外，拒绝额外 `script`、`on*` 事件属性、`javascript:`、`iframe/object/embed`、远程 `src/href`、`meta refresh` 和 CSS 远程 `url()`；检查失败时在启动浏览器前终止。
- 独立验证对交付 HTML 复检同一组规则；导出后 HTML 被篡改时验证失败，不签发 `CARD_DELIVERY_VERIFIED`。
- 浏览器导出移除不必要的 `--allow-file-access-from-files`，增加 DNS 阻断与不可用代理作为第二道网络隔离。
- 模板审计脚本的错误文案避免与“律师姓名/专业标签”占位符同名，防止正文替换误伤审计脚本哈希。
- 只允许标准 HTML doctype 和完整的纯文本注释，防止浏览器与校验器对标记边界解释不一致。
- 拒绝 `<![CDATA[` 等标记声明，消除 `html.parser` 与浏览器对 bogus comment 的分词差异；增加裸 `<script` 计数兜底。
- CSS 检查先解码 `\XX` 转义再判断 `@import`、`url()`、`expression()` 和 `javascript:`；data URI 改为严格 MIME + 逗号校验，CSS 注释按字符串边界处理。SVG 纹理支持百分号编码与 base64，解码后检查 XML 及资源引用。

### 验证
- `python3 scripts/test_active_content.py`：模板通过；额外 script、远程 img、onerror、javascript URL、iframe、meta refresh、CSS 远程 url、篡改审计脚本全部阻断；导出在浏览器前返回 3。
- 同一测试新增 CDATA、CSS 转义、data MIME 伪造、data 缺逗号、SVG data URI 含 script 用例；篡改 HTML 的 `verify_card_delivery.py` 返回 2 且浏览器未启动。
- `python3 scripts/test_card_contract.py --case all`、`test_approval_gates.py`、`test_forbidden_patterns.py` 通过。
- `python3 scripts/test_template_layout.py` 在沙箱外用本机 Chrome 通过（`CARD_LAYOUT_POSITIVE_VERIFIED`）。

## [0.7.1] - 2026-09-30

### 修复
- 按 DEC-006 / DEC-007 既有契约，母版批准、视觉交接就绪及对外身份批准仅接受 JSON 布尔值 `true`，拒绝字符串、数字、数组、对象、空值和缺失值；补充相关对象 / 状态类型检查。
- 独立验证器重新检查当前状态、母版批准与交接就绪，避免审批撤回后仅凭未变的 HTML / PNG 重新签发通过。内部稿的对外身份批准仍可省略。

### 验证与边界
- `python3 scripts/test_approval_gates.py -v`：6 组通过，覆盖真 / 假、字符串、数字、空值、缺失、数组 / 对象及原有内部稿和 publish_approved 路径；同一测试对未修复基线产生 47 个失败、14 个错误。
- 既有 `test_card_contract.py --case all`、`test_forbidden_patterns.py` 与 Python 编译检查通过。
- 验证器回归使用真实合成 PNG，但浏览器 DOM 审计边界为 stub，不是视觉验收。真实 Chromium 在当前容器受 ptrace 权限限制，本轮未完成浏览器渲染复验；不扩张历史视听、专业审核或跨运行稳定性结论。

## [0.7.0] - 2026-08-23

### 变更
- 在五 Skill 架构与 `lawyer-ip-render` 新名称下整合后续迭代，不恢复旧 card-renderer 或 Reviewer。
- 视觉预设由 3 个扩为 8 个，装饰色改用 `--tint` token；发布画面禁止模式扩为内部编号、路径 / URL、微信号、手机号、站外引流提示与字面 `\n`，并提供正反例测试。
- 默认 `--png-scale 2` 输出高清 PNG（3:4→2160×2880，9:16→2160×3840）；manifest 记录倍率，独立验证器按逻辑画布乘倍率校验，旧包缺字段按 1 兼容。
- 补充 `render_handoff` 字段速查：`canvas` 必须为对象、`roles` 必须为数组、`layout_plan.index` 从 1 起且使用脚本白名单。

### 验证
- 本次集成的实际测试与退出码记录见 `TASKS.md`。

## [0.5.0] - 2026-08-11

### 变更
- 更名为 `lawyer-ip-render`，作为五 Skill 图文分发流的按需视觉分支。
- 用 `approvals.master_approved`、`approvals.publisher_identity_approved` 与 `render_handoff.ready` 替代 Reviewer 字段；导出器、验证器和正反例测试同步。
- 支持文件改为 `律师复核记录.md`；专业签核仍由律师作出，Render 只核对字段与逐页一致性。

## [0.4.0] - 2026-08-01

### 新增
- manifest schema v3 新增 `publisher_profile` 渲染快照；每页根节点绑定姓名与专业标签。
- 默认模板新增逐页页眉专业标签、页脚律师姓名，以及浏览器可见性/位置/一致性审计。

### 改进
- 正式导出会阻断缺失身份、占位符、不当宣传、未获对外批准或任一页身份漂移。

### 技术优化
- 独立验证器重新核对顶层 profile、渲染快照、HTML 根属性、浏览器可见文字和逐页 PNG，避免生产器自报身份正确。

### 已验证
- 3:4 与 9:16 示例各生成 1 份 HTML 和 4 张 PNG，均输出 `CARD_DELIVERY_VERIFIED`；人工抽查确认页眉标签、页脚姓名未挤压正文。
- 身份未批准、逐页漂移、占位符和可见署名缺失均被故障用例阻断。

## [0.3.0] - 2026-08-01

### 新增
- 从 Visual Card 迁入逐页 `role / skeleton / density / lower_fill` 布局计划，并作为 manifest 硬契约。
- 新增 `primary / secondary / support` 模块层级、八类静态骨架及大模块内部信息类型标记。
- 新增真实浏览器四段密度、78% 活跃构图、骨架多样性、封面克制和大模块内部填充审计。

### 改进
- 默认模板由连续同构盒子升级为克制封面、非对称编辑页、高清单页和 takeaway 收束页。
- 9:16 不再仅增加画布高度，而是按上、中、下锚点重新分配主模块、侧栏、判断条和底部功能区。

### 技术优化
- 新增真实浏览器模板正常用例与“缺少辅助模块”“骨架连续重复”故障注入。
- rendering manifest 升级为 schema v2，逐页记录骨架、密度和下半屏承载物。

## [0.2.0] - 2026-08-01

### 新增
- 新增 `9:16 / 1080×1920` 竖屏长卡，与原有 `3:4 / 1080×1440` 并列为内置画布。
- 新增 `--ratio` 确认参数；manifest、HTML 默认预览、截图窗口和 PNG 验证统一绑定比例。

### 改进
- 同一 HTML 模板按画布重新分配纵向空间，不拉伸、不裁切已有 PNG。
- 对误写为竖屏的 `16:9` 明确阻断并提示改用 `9:16`。

### 技术优化
- 导出器和独立验证器改为从受支持画布表解析宽高，不再硬编码单一尺寸。
- 浏览器 DOM 审计结果增加比例和画布信息。

## [0.1.0] - 2026-08-01

### 新增
- 新增自包含的小红书静态卡片渲染节点，正式交付 HTML 与逐页 `1080×1440` PNG。
- 新增专业纸媒、清晰信息卡、稳重深色三个视觉预设和八类页面角色。
- 新增“用户指定目录 → 当前项目 → 桌面”的输出路由，验证成功后自动打开目录。
- 新增 Chrome/Chromium/Edge 截图导出脚本和独立交付校验脚本。

### 技术优化
- 将 HTML 作为规范中间产物、PNG 作为正式视觉产物，并用 SHA-256 绑定当前候选。
- 对真实浏览器渲染结果检查画布、越界、文本溢出、分区重叠和下半屏功能区。
- 避免为每页创建临时浏览器 Profile 导致的截图超时，并以真实字形边界替代中文行盒高度判断，降低误报。
- 增加审核状态、交接页数和损坏 PNG 等正反例验证。

### 文档完善
- 补齐渲染契约、视觉系统、任务、决策与许可证文件。
