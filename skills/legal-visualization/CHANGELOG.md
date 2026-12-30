# Changelog

## [0.8.13] - 2026-12-30

### 改进

- 按原件核对关系的方向、范围和不能成立的联系。缺少区分依据时保留记录，撤去无依据的指向，另有依据的关系继续保留。
- 复核成图时检查起止、途中误指、引文范围和独立纸稿。可复用文章配图工具检查指定连线和有连续观察依据的状态区间。

## [0.8.12] - 2026-12-29

### 改进

- 跨材料核对先确认对象、范围和版本，再从实际图面的文字、落点和连线反查出处。只确认到事件或总数时，保留未归属记录。
- 为多对象和多处反馈补充错位、错配和撤去依据的复查方法。可复用文章配图工具核对成图与静态副本上的字段。

## [0.8.11] - 2026-12-29

### 改进

- 庭前对读区分一致、局部分歧与未涉及。条款修订按同一履行事实核对各方义务，分清起算与到期。
- 款项核对分别追踪实际收付和抵款依据。客户分工按前置材料安排并行与等待，区分可开始、已完成和可汇总。
- 对比假设时只更新受影响的事项和后续判断。演示和方案沿用同一份事实与来源，静态稿保留选定条件。

## [0.8.10] - 2026-12-29

### 新增

- 按阅读目的补充分区核查、材料交接、条款原句与起算对照、款项归并与凭证对齐。每种构图配有条件变化示例和能独立阅读的静态结果。
- 交接过程区分材料已收、已核与可以开始初评。凭证缺少对应依据时保留明细小计，合计待核。

## [0.8.9] - 2026-12-26

### 修复

- 修复 draw.io 节点省略事实状态时被当作已核的问题。旧规格仍可读取，校验和编译会提示缺项，并按 `missing` 使用灰色虚线，保留原文和几何。关系状态仍须单独声明。
- 节点或关系的状态误填为列表、对象时，返回对应字段的校验错误并阻止编译。

## [0.8.8] - 2026-12-21

### 改进

- 法律方案交接读者任务、材料状态、来源和版面。电子图可用浅灰底，正文嵌图可沿用章节标题，纸稿和黑白稿保留原有输出方式。
- 新增施工与验收记录覆盖范围的动态、静态样例，区分已有记录、缺项和下一核查动作。
- 新增付款条款对读与入账去重示例，分别展示起算条件变化、跨材料交易号的对应及仍待核实的事项。

### 修复

- 期间图显示起止日期、点事件日期和备注。过长来源、无法分辨的日期标记和穿过其他卡片的连线会触发拆图提示。
- 日期标签只写“待核”等限定时保留定位日期，含限定的完整日期与结构日期矛盾时报错。期间图避免重复显示同一日期，辅助阅读描述保留备注和来源。
- 关系图和时间轴共用文字宽度估算。检查注释遮挡时单独核对文字底板、定位线和绘制顺序。

## [0.8.7] - 2026-12-15

- 时间轴结构日期收紧为 `YYYY-MM-DD`，拒绝紧凑日期与 ISO 周日期，避免 Python 版本差异导致排序和坐标不一致。
- `dated` 模式校验完整中文公历日期与 ISO 日期标签，和结构日期矛盾时报错；自由文本标签保持原样。
- 新增回归覆盖非标准结构日期、矛盾/一致/自由文本日期标签；时间轴定向回归 26 项通过。

## [0.8.6] - 2026-12-14

- 新增视觉语言基线：中性基线 + 单一论证强调、宋体标题 + 黑体正文、固定字号层级、卡片小圆角与时间条直角、固定箭头与禁则换行、A4 优先画布、强调纪律与禁止清单。角色色与状态色保留原有语义，可多次出现；受“一处，最多两处”约束的只是论证焦点。基线不替代场景路由、VizSpec 三维语义与 draw.io 正式路径。
- 新增其他 Skill 的调用契约：调用方只提供经核的事实、读者、问题、来源与媒介；本 Skill 统一负责法律/业务图件的选图、编排、出图与验收，业务 Skill 不再各自维护视觉规范；通用文章配图仍由 `svg-article-illustrator` 负责。
- 新增确定性时间轴渲染器 `scripts/render_timeline_svg.py`：`dated` 点事件与 `gantt` 期间两种模式，脚本计算日期比例、卡片位置、换行与避让，模型只写日期、原文标签与一处强调；作为可选质量地板，不替代 VizSpec 与 draw.io 正式路径；附示例与回归。
- 时间轴渲染器补齐纵向边界：预留图题带，卡片超出 A4 横版可用高度时报错而不是裁切；黑白稿用实色块、粗描边与更重字重保留论证强调；gantt 支持强调点事件，事件标签自动换行并在画布内避让。注册表颜色、字体、画布统一到 `visual_language`，移除重复的 `figure_style`。
- 时间轴第二轮修复：gantt 左侧行标签在强调时保持可见；事件标签按实际底边分行，不再因多行标签误报；事件虚线移到期间注释下层；期间标签只保留一处；dated 画布按内容自适应，2 事件图高从 534px 收到约 300px（随标签长度变化）。
- 时间轴第三轮修复：gantt 期间标签与注释按可用宽度换行，右侧不足时改用左侧或卡片宽度，越界即报错；`date_text` 超出卡片宽度时报错；事件虚线在标签处分段，并用纸色底块与期间注释错开；历史调色板速查表不再重复维护色值。
- 时间轴第四轮修复：字符宽度按全角/半角、大小写、数字与标点分档并取保守上限，覆盖全角破折号、省略号等 1.0 em 字符，避免拉丁或全角标点文本越过卡片或注释遮罩（全大写英文可能多换一行）；标题与副标题超过可用宽度时报错；副标题字号进入注册表 `type_scale`。
- 注册表 `visual-role-registry.json` 新增 `visual_language` 机器值；编排规则补充主线优先、密度分诊、强调纪律与出图前确认；动态 SVG 补充“关系先行”与形随机能。

## [0.8.5] - 2026-12-08

- 补充材料汇合、逐项核对与人工确认的图文表达及成品复读检查。

## [0.8.4] - 2026-12-01

- 同源阅卷支持标注状态基准日和材料截止日。补件样例区分收件与核对，代表图增补按读者任务复述的验收方法。

- 补充窄屏比较项重排、动态图关键画面对读和庭审导览的用法，区分程序位置与逐项举证、质证、采信记录。
- 明确动态 SVG 在服务方案、庭前 HTML、演示文稿及网页中的插入和验收方式，增加可控播放与静态回退的 HTML 样例。
- 统一成套图件的文字层级、色彩、分组、连线与动态焦点。更新庭前证据及客户补件样图的视觉表现。
- 三方关系与并行策略 SVG 新增正文嵌入和同构图黑白输出。关系与状态放在对应对象旁，并行策略同时呈现。旧策略动效参数仍可调用，输出静态对照并提示。

## [0.8.3] - 2026-11-19

- 统一首轮与庭前阅卷、客户方案、法院附件的选图和验收。增加可调用的三方关系与双线策略 SVG、可选顺序动效和配对的合成样例。
- 集中维护离线证据跳转、图样对照、Markdown 与 Word 兼容图以及图注和分页适配。
- 由同一份结构化事实底稿生成可以回查来源的时间线、逐份记载与待核清单，并支持嵌入已有提纲。
- 统一案件与服务图件的阅读任务、图面设计和验收。支持按需复用现有 SVG 时间轴编译与测量，附工期区间对齐、重叠与归并的动态及静态样例源。
- 图题与题注按正文语境、独立流转和正式编号需要选用。静态图可直接嵌入正文。
- 纳入庭前证据汇聚和客户补件交接的合成样例，给出按读者任务选择静态图或动效的依据。

## [0.8.2] - 2026-07-28

### 新增

- 新增 `config/visual-role-registry.json` 机器可读注册表，统一维护 VizSpec 版本、角色、形状 token、事实状态、关系状态、强调、密度和三套主题。
- 新增 `scripts/apply_visual_roles.py` 样式编译器，把 VizSpec 2.1 的视觉语义编译进既有 draw.io；只改样式与视觉元数据，并逐项证明 `mxGeometry` 未改变。
- 新增 `assets/examples/multi-party-visual-spec.yaml` 完整示例，以及几何守恒、三主题差异、角色/状态分离、缺节点和缺依赖回归。

### 修复

- 修复 `decision` 在文档中合法但被校验器拒绝、`section/lane` 与角色表漂移的问题；角色枚举改从注册表加载。
- 修复非法 `theme/density/shape_token/emphasis/epistemic_status/icons` 静默通过，以及缺少 PyYAML 时无法可靠阻断的问题。
- 取消“被告默认虚线、原告默认高强调”等立场预设；角色、事实认知状态和图面强调改为独立字段。
- 修复 4 个官方模板中的椭圆、圆柱、文档形和未登记决策菱形；19 个发布模板的 `shape_policy` 告警清零。
- 重做多主体借款关系模板：合同节点进入关系链，增加信息分层和统一图例，缩短边标签并修复底边留白。
- 新增 edge label 与独立节点/文字块的估算叠压 warning；真实渲染发现的“合同关系”与栏目标题叠压已转为最小反例回归。

### 改进

- 落地 `client_report`、`court_submit`、`lawyer_workpaper` 三套可执行主题；同一 VizSpec 可由同一编译器生成可区分的样式。
- `shape_policy` 要求菱形节点显式声明 `visualRole=decision`；圆角率变化仍归为圆角矩形，不再误报胶囊形。
- 对齐 `SKILL.md`、VizSpec 2.1、shape registry、视觉常量、XML 示例、输出流程和质量清单，移除失效的 emoji opt-in 与不规则形状示例。

### 技术优化

- 25 项单元测试通过；19/19 发布模板通过结构、容器、重叠、文字容量、边标签和形状策略全检，并由 draw.io 桌面程序实际导出 19 张非空 PNG。

## [0.8.1] - 2026-07-28

### 改进

- 形状策略收敛：放弃 0.8.0 的"九类语义各配不同形状"，回归**统一圆角矩形**（菱形仅决策判断点，容器为背景框）。基于用户反馈"形状没本质差别、椭圆/圆柱/文档形等奇怪形状不要、统一矩形、虚线可以"。
- 语义区分改为三维度：线型（虚线表对抗 / 争议 / 待证）+ 配色（主体蓝 / 资金橙 / 风险红 / 证据绿 / 文书黄）+ 描边粗细（emphasis）。
- `references/shape-registry.md` 重写为"节点表达规范"：`visual_role` 映射（配色，线型，emphasis）而非形状。

### 修复

- 解决 0.8.0 不规则形状（圆柱顶椭圆、文档形波浪底）导致文字压到边线的问题——统一矩形后文字区规整。

### 变更

- `validate_drawio.py`：`shape_diversity` 检查替换为 `shape_policy`（限定形状白名单：圆角矩形 / 矩形 / 菱形 / 文本 / 容器；对椭圆 / 圆柱 / 文档形 / 六边形等非限定形状告警）。单测同步更新。
- `legal-visual-constants.md` 节点样式表回退统一圆角矩形，新增线型列。
- `vizspec-schema.md`：`visual_role` 映射目标改为配色 / 线型 / 强调；`shape_token` 默认圆角矩形。

### 保留

- VizSpec 声明式（`visual_role`）、`check_vizspec.py`、`client_report` 主题、emoji opt-in、shape-registry 单一真相源机制均保留。

## [0.8.0] - 2026-07-28

### 新增

- 新增 `references/shape-registry.md`：法律语义 → 视觉角色（`visual_role`）→ 形状 token → drawio 样式 → 配色的权威映射，覆盖主体 / 文书 / 证据 / 资金 / 风险 / 裁判 / 程序 / 时间 / 容器 9 类语义、17 个视觉角色。形状一律用 drawio 原生几何（六边形 / 菱形 / 文档形 / 圆柱 / 平行四边形 / 椭圆 / 双椭圆 / 胶囊），弃用依赖外部 stencil 的 `mxgraph.basic.person`。
- 新增 `scripts/check_vizspec.py`：校验 VizSpec 的 `visual_role` / `theme` / `icons` 字段合法性，对照 shape-registry 总表与主题清单。
- 新增多主体关系图 after 演示样板（`archive/0.8.0-shape-demo/`），与原模板 before 对比，验证形状升级效果。

### 改进

- VizSpec schema 升级到 v2.0：节点新增 `visual_role` / `shape_token` / `emphasis` / `icon`，整图新增 `visual.theme` / `density` / `icons`；旧 `style_key` 保留兜底。节点视觉从自由发挥收敛为声明式语义角色。
- `validate_drawio.py` 新增 `shape_diversity` 检查（排除文本节点后，主导形状占比 > 80% 且节点 ≥ 5 时告警），量化"全方框"问题；不阻断导出。
- `legal-visual-constants.md` 节点样式映射表降级为速查，权威指向 `shape-registry.md`；新增公司 / 法院 / 证据 / 风险 / 裁判 / 程序形状。
- 默认主题 `client_report`：`icon_mode=off`（不渲染 emoji，保持法律图严肃）、`density=detailed`、强调色限蓝 / 橙 / 红三个；分类辅色（法院金 / 监管深蓝 / 证据绿）用于区分语义类别，不计入强调色配额。

### 设计决策

- emoji 默认不渲染：法律图需保持严肃，emoji 仅 opt-in（用户显式声明 `icons: true` 或单节点 `icon` 时才出）。形状区分纯靠几何形状 + 配色 + 描边。
- 本轮为形状主线 MVP：shape registry + VizSpec 声明式 + 1 套主题 + 1 个场景 before/after。自动布局层、完整美学 lint、法官 / 律师两套主题、其余场景样板留待下一轮。
- 严格区分强调色（≤3：蓝 / 橙 / 红）与分类辅色，既丰富形状又守"强调色不超 3 个"。

### 技术优化

- 13 项单测通过（含 `shape_diversity` 双例、`check_vizspec` 三例）；before / after 经 draw.io CLI 导出 PNG，目视确认 after 含椭圆 / 圆柱 / 文档形等多种形状，不再是全方框。

## [0.7.0] - 2026-07-26

### 新增

- 新增几何锁定模板实例化脚本，只允许替换 `value` 占位符；缺失值、未知值、残留占位符或实例化后领域校验失败时阻断输出。
- 新增复杂案件三分区模板及去标识证券虚假陈述代表性输入，容量不足时要求拆主图与附图。
- 新增重叠、文字溢出、长 edge 标签三个最小违规反例，以及合法父子容器、背景框包含和边界相接近似正例。

### 修复

- 修复校验器把合法容器子节点误判为非法 parent 的问题，并校验子节点相对坐标是否超出容器。
- 修复校验器无法发现节点正面积重叠、中文文本宽高溢出和超长 edge 标签的问题。
- 为房地产平面图背景框补充显式容器语义，避免合法包含被误报为重叠。

### 改进

- 有适配模板时强制锁定几何，仅填内容；无适配模板才允许新写 XML，并必须通过领域门禁。
- 明确复杂案件默认拆主图与附图；同图包含时间、计算、程序等多类信息时使用有容量约束的分区模板。
- 导出脚本在复制源文件和调用 draw.io 前重跑领域校验，错误产物不进入交付目录。

### 技术优化

- 容器感知碰撞算法排除真实祖先/后代与显式容器完整包含，仅阻断其他正面积相交；边界相接合法。
- 文本预检同时估算中英文混排宽度、显式/自动换行、字体、padding 和所需高度；临界风险告警，确定溢出报错。
- 8 项领域回归与 19 个发布模板全检通过；19/19 模板经 draw.io CLI 成功导出非空 PNG，并完成全量联系表及长标签风险图目视检查。

### 待办事项

- 原始证券虚假陈述案件材料与旧 `.drawio` 未随本轮提供，保留原始案例端到端复验任务，不以代表性样例冒充完成。

## [0.6.14] - 2026-06-12

### 修复

- 修复 `templates/litigation/three-line-flow.drawio` 导出后连线标签与线条、节点边界重叠的问题。
- 保留三线关系的直连表达，将 edge 上的长标签改为独立文本块，避免导出 PNG/SVG 后文字重叠。

### 改进

- 在 `references/visual-composition-rules.md` 和 `references/quality-checklist.md` 增加连线标签避让规则，避免后续模板继续把长标签压在线上。

### 技术优化

- 重新导出三件套抽检，确认 `.drawio`、`.svg`、`.png` 均能生成，PNG 视觉检查未见文字重叠。

## [0.6.13] - 2026-06-12

### 新增

- 新增 `references/advanced-case-patterns.md`，沉淀复杂案件、高阶论证图和图表化证据目录的编排套路。
- 新增 9 个 `.drawio` 模板，覆盖三线流向、统一入口流程、争点-证据矩阵、制度路径对比、工期延误进度、股权变动前后、项目平面标注、服务路线图和范围-交付物矩阵。

### 改进

- 在 `references/visual-composition-rules.md` 显性化 3S 精简原则，强化“简单、直接、服务策略”的取舍标准。
- 更新 `references/template-guide.md`、`references/chart-decision-tree.md` 和 `references/scene-composition-playbook.md`，让新增模板进入模板索引、图型选择和模板优先级表。
- 修正新增模板中的主体称谓和争议/待补充状态标签，使其通过命名规范抽查。

### 技术优化

- 运行脚本编译、全量 draw.io XML 校验、命名规范抽查和三件套导出抽检，确认 `.drawio + .svg + .png` 默认交付链路可用。

## [0.6.12] - 2026-06-12

### 改进

- 明确默认交付为 `.drawio + .svg + .png` 三件套：`.drawio` 是可编辑源文件，SVG 和 PNG 均由 draw.io / diagrams.net 从源文件导出。
- `SKILL.md`、`references/output-workflow.md` 和 `references/template-guide.md` 同步改为三件套表述。
- `scripts/export_drawio.py` 的帮助文本明确 `--format` 只控制图片格式，`.drawio` 源文件始终保留。

### 技术优化

- 增加默认导出抽检，确认未指定 `--format` 时输出目录包含 `.drawio`、`.svg`、`.png` 和 `export-report.json`。

## [0.6.11] - 2026-06-12

### 改进

- `scripts/export_drawio.py` 默认将 `.drawio` 源文件与 PNG/SVG/PDF 一起写入输出目录，确保用户拿到图片后也能继续编辑源文件。
- 即使未检测到 draw.io CLI，导出流程也会尽量保留 `.drawio` 源文件，并在报告中说明图片未能自动导出。
- `SKILL.md` 和 `references/output-workflow.md` 明确要求交付目录必须包含 `.drawio` 源文件。

### 技术优化

- 导出报告新增 `source_drawio` 字段，记录源文件保存路径、大小和是否复制到归档目录。

## [0.6.10] - 2026-06-12

### 改进

- 移除 Skill 内部关于特定外部来源的表述，不再在主入口、任务记录、变更记录或决策记录中引用该来源。
- 将 `SKILL.md` 定位改为“面向法律业务场景的法律图解与图表生成技能”。
- 保留 `Legal Visualization` / “法律可视化”作为现行名称。

### 文档完善

- 更新技能级记录，并完成全文检索确认。

## [0.6.9] - 2026-06-12

### 改进

- 将 Skill 目录从 `legal-viz` 迁移为 `legal-visualization`，让技术标识与对外英文名一致。
- 将 `SKILL.md` frontmatter `name` 调整为 `legal-visualization`，避免继续使用 `Viz` 缩写。
- 更新脚本帮助文本中的默认归档路径说明。

### 文档完善

- 更新 `TASKS.md` 和 `DECISIONS.md` 记录本轮内部标识迁移；历史记录中的旧名保留用于追溯。

## [0.6.8] - 2026-06-12

### 改进

- 将对外英文名从中英混排的 `Legal 可视化` 调整为完整英文 `Legal Visualization`。
- 从现行 `SKILL.md` description 中移除 `Legal Viz` 缩写，避免继续使用用户不喜欢的缩写表达。
- 保留“法律可视化”作为中文触发词，并保留法律业务场景定位。

### 文档完善

- 更新脚本帮助文本和现行参考文件中的名称表述，历史记录中的旧称保留用于追溯。

## [0.6.7] - 2026-06-12

### 改进

- 将对外展示名从“法律图表助手”调整为 `Legal 可视化`，强化法律可视化的名称体系。
- 在 `SKILL.md` description 中补充法律业务场景定位。
- 保留“法律图解与图表生成助手”作为中文功能说明，兼顾品牌延续和新用户理解。

### 文档完善

- 更新现行说明文件和脚本帮助文本中的名称表述，历史版本记录保留旧称用于追溯。

## [0.6.6] - 2026-06-12

### 改进

- 删除根目录 `CLAUDE.md`，避免 Skill 内部保留平台专用说明文件。
- 保留 `SKILL.md` 作为唯一主入口，模板说明继续放在 `references/template-guide.md`，工作记录继续放在 `CHANGELOG.md`、`DECISIONS.md` 和 `TASKS.md`。

### 文档完善

- 更新 `SKILL.md` 版本号为 `0.6.6`，记录本轮结构清理。

## [0.6.5] - 2026-06-12

### 改进

- 将对外展示名调整为“法律图表助手”，降低“法律可视化 / Legal Viz”对普通使用者的理解门槛。
- 优化 `SKILL.md` 触发描述，突出“把法律材料整理成关系图、流程图、时间轴、证据链、风险图、路线图”等具体任务。
- 保留 `legal-viz`、`Legal Viz` 和“法律可视化”作为兼容别名，不改动目录名和内部标识。

### 文档完善

- 更新 `CLAUDE.md` 和 `TASKS.md`，明确内部标识与对外名称的关系。

## [0.6.4] - 2026-06-12

### 改进

- 整理 `templates/` 目录：只保留可直接打开的 `.drawio` 模板，不再放置 Markdown 说明文件。
- 将业务条线目录改为英文命名：`litigation/`、`corporate/`、`compliance/`、`contract/`、`intellectual-property/`。
- 将 6 个 XML 语法示例从 `templates/` 移入 `references/`，统一命名为 `xml-example-*.md`。
- 将原 `templates/README.md` 迁移为 `references/template-guide.md`，作为模板目录指南。

### 技术优化

- 更新 `SKILL.md` 和 `CLAUDE.md`，明确模板目录只存放 `.drawio` 文件，XML 示例和说明性文档统一放在 `references/`。

## [0.6.3] - 2026-06-12

### 改进

- `scripts/export_drawio.py` 新增 `--png-scale` 参数，PNG 默认按 2 倍倍率导出，降低聊天分享、文档插图和汇报场景中的模糊感。
- 导出报告新增 `png_scale` 字段，便于追溯 PNG 清晰度设置。
- `SKILL.md`、`references/output-workflow.md`、`CLAUDE.md` 和 `templates/README.md` 同步补充高清 PNG 导出说明。

### 技术优化

- PNG 清晰度参数仅作用于 PNG，不改变 SVG/PDF 的默认输出逻辑。

## [0.6.2] - 2026-06-12

### 新增

- 新增 `archive/` 运行产物归档目录，使用目录内 `.gitignore` 忽略导出图片和报告，仅保留 `.gitkeep`。
- `scripts/export_drawio.py` 默认将 SVG/PNG/PDF 与 `export-report.json` 写入 `archive/<timestamp>/`。

### 改进

- `scripts/export_drawio.py` 增加 `--output-dir`、`--archive-dir` 和 `--in-place` 参数，支持指定归档目录或恢复旧的同目录导出行为。
- `references/output-workflow.md` 增加“归档机制”说明，明确运行产物不进入版本库。
- `SKILL.md` 和 `CLAUDE.md` 同步说明默认归档输出路径。

### 技术优化

- 导出文件名按 Skill 内相对路径生成，批量导出多目录模板时避免同名文件覆盖。

## [0.6.1] - 2026-06-12

### 修复

- 修正 `CLAUDE.md` 中滞留的 0.5.1 状态、旧模板数量和旧目录结构说明。
- 修正 `templates/诉讼/layered-timeline.drawio` 中“对方”等口语化身份词，统一改为“原告/被告”。
- 修正 `scripts/normalize_naming.py` 对“证据目录”“证据初步梳理”等泛称的误报，避免把材料名称当成证据编号错误。

### 改进

- `SKILL.md` 新增“依赖”章节，明确开箱即用能力、可选 PyYAML 功能和 draw.io CLI 导出能力。
- `scripts/export_drawio.py` 调整为明确检测本机 draw.io / diagrams.net CLI，并增加 SVG viewBox、PNG/PDF 文件头等轻量导出检查字段。
- `references/output-workflow.md` 区分 CLI 自动导出、MCP/浏览器/桌面手动导出和无导出环境三类路径，避免脚本能力边界不清。

### 技术优化

- 增加常见 macOS draw.io / diagrams.net 应用路径检测，降低用户未配置命令行别名时的导出失败概率。

## [0.6.0] - 2026-06-07

### 新增

- 新增 `references/chart-decision-tree.md`：在 `scene-routing-guide.md` 之后给出"业务条线→图型变体→关键考虑"决策表，是路由的下游不替代路由。
- 新增 `references/naming-conventions.md`：法律节点中文命名规范（程序身份、文书材料、证据编号、关系状态标签前缀、主体分组）。
- 新增 `references/legal-visual-constants.md`：把 `output-workflow.md` 第 37-39 行的硬编码常量（页面、字体、调色板、线型、节点尺寸）沉淀为单一事实源。
- 新增 `scripts/validate_drawio.py`：XML 自检脚本，对位 `quality-checklist.md` 第 32-38 行的 drawio XML 自检项。
- 新增 `scripts/export_drawio.py`：drawio 批量导出脚本，对位 `output-workflow.md` 第 47-49 行的导出策略；检测 drawio CLI/MCP，输出 `export-report.json`。
- 新增 `scripts/normalize_naming.py`：节点命名偏差检查，对照 `naming-conventions.md` 输出偏差清单。
- 新增 9 个业务条线 drawio 模板：`templates/诉讼/{multi-party-relation,layered-timeline,litigation-route}.drawio`、`templates/公司/{equity-structure,transaction-architecture}.drawio`、`templates/合规/{compliance-risk-map,approval-matrix}.drawio`、`templates/合同/contract-review-swim.drawio`、`templates/知产/infringement-compare.drawio`。

### 改进

- `SKILL.md` 顶部新增"硬约束"段（4 条）：缺失事实显式标注、业务条线优先于图型、VizSpec.routing 必填、一图一观点。
- `SKILL.md` 工作流第 3 步路由后追加 chart-decision-tree 引用；第 7 步编排图面后追加 visual-constants 与 naming-conventions 引用。
- `SKILL.md` 参考文件段新增 3 个 references；尾部新增"实现提示"段列出 3 个 scripts 的入口。
- `references/output-workflow.md` 把硬编码的 `x=60, y=80`、12-16px 字号、20-28px 标题改为引用 `legal-visual-constants.md`；导出策略段引用 `scripts/export_drawio.py`。
- `references/visual-composition-rules.md` 第 2 步末加 chart-decision-tree 引用，避免原则散落。
- `references/quality-checklist.md` 顶部"事实与法律表达"段引用 `SKILL.md` 硬约束；"draw.io XML"段引用 `scripts/validate_drawio.py`。
- `references/vizspec-schema.md` 字段说明表增加 `entities[].role` 与 `status` 的引用；关系状态样式段引用 `legal-visual-constants.md`。
- `templates/README.md` 重写为按业务条线子目录组织，并增加 scripts/常量/命名规范的引用段。

### 不变

- 对外契约（默认输出 `.drawio+SVG/PNG/PDF`、受众=律师、drawio 单引擎、触发描述）未变。
- 路由层（`scene-routing-guide.md` + `scene-library.md`）未变。
- 现有 6 份 XML 语法教程 `.md` 保留，仅作为"如何写 drawio XML"参考。

### 待办事项

- 沉淀剩余 6 个 P0 场景模板：法律关系图、分层时间轴、三线流向图、统一入口流程图、争点-证据矩阵、服务路线图。
- 补 5 个真实案例测试输入，验证 VizSpec→validate→normalize→export 全链路。
- 扩 `scene-routing-evals.md` 5 个高冲突用例，覆盖新业务条线。
- 跨平台适配：检测 macOS / Windows / Linux 下的 drawio CLI 路径差异。

## [0.5.1] - 2026-06-02

### 新增

- 新增 `scene-routing-guide.md`，提供大场景库下的评分法、冲突处理和主图/附图选择规则。
- 新增 `scene-routing-evals.md`，提供 20 个高冲突测试用例，用于检查场景误选。

### 改进

- 更新 `SKILL.md`，将场景选择流程调整为先路由、再查场景库、再生成 VizSpec。
- 更新 `vizspec-schema.md`，增加 `routing` 字段，要求记录主场景、备选场景和未选原因。
- 更新 `quality-checklist.md`，增加场景路由与备选场景检查项。

### 待办事项

- 后续新增场景时同步补充高冲突路由测试用例，避免场景库膨胀后误选。

## [0.5.0] - 2026-06-02

### 新增

- 新增法律全流程场景库，覆盖客户全生命周期、案件办理全流程、证据工作全生命周期、法律文书生产流程、企业经营全周期、争议解决路径全景和律师团队协作与项目管理。
- 在 `scene-composition-playbook.md` 中新增法律全流程场景编排规则，补充主图候选、必要字段和编排策略。

### 改进

- 更新 `SKILL.md` 触发描述和场景路由，使 Legal Viz 覆盖客户协作、团队办案、证据组织、文书生产和争议路径选择。
- 更新模板优先级，将客户生命周期路线图、案件办理路线图、证据生命周期图、文书生产流程图和争议路径选择图纳入 P0。

### 待办事项

- 后续增加法律全流程测试输入，验证客户生命周期、证据生命周期、案件办理路线和文书生产的一键出图质量。
- 将新增 P0 全流程图表沉淀为可复用 draw.io XML 片段。

## [0.4.0] - 2026-06-01

### 新增

- 扩充法律业务场景库，新增法律服务方案、客户汇报、合同流程、企业合规、投融资并购、劳动人事、知识产权、数据合规、债务化解、家族财富和行政监管场景。
- 在 `scene-composition-playbook.md` 中新增法律业务场景编排规则，覆盖主图候选、必要字段和编排策略。

### 改进

- 更新 `SKILL.md` 触发描述和工作流表述，使 Legal Viz 覆盖案件、非诉项目、合规管理、客户汇报和服务方案。
- 更新模板优先级，将服务路线图、范围-交付物矩阵、合同审查泳道、合规风险地图和交易架构图纳入 P0。

### 待办事项

- 后续将新增 P0 业务图表沉淀为可复用 draw.io XML 片段。
- 增加客户服务方案类测试输入，验证非诉项目一键出图质量。

## [0.3.0] - 2026-06-01

### 新增

- 新增 `scene-composition-playbook.md`，把场景索引扩展为可执行的图表编排手册。
- 新增 `vizspec-schema.md`，提供 Legal Viz 的结构化制图规格，提升一键出图稳定性。
- 新增 `templates/README.md`，说明现有模板定位和后续高频模板开发优先级。

### 改进

- 更新 `SKILL.md` 工作流，要求先生成 VizSpec，再按场景编排手册生成 draw.io。
- 将 `scene-library.md` 明确为场景索引，避免把索引误认为完整模板库。

## [0.2.2] - 2026-06-01

### 改进

- 移除内部文件中的非产品化表述。
- 将方法文件改名为 `visual-composition-rules.md`，统一为自有法律图表编排规则。
- 将描述调整为“法律可视化”“法律图表”“案件图表”等中性表达。

### 文档完善

- 更新 `SKILL.md`、`CLAUDE.md`、`TASKS.md`、`DECISIONS.md` 和场景库说明。

## [0.2.1] - 2026-06-01

### 改进

- 将 Skill name 从 `legal-drawio` 调整为 `legal-viz`，降低对 draw.io 工具名的传播依赖。
- 将对外展示名调整为 Legal Viz，中文定位保持“法律可视化”。
- 更新主入口描述，强调法律可视化场景优先，draw.io 作为默认可编辑源格式保留。

### 文档完善

- 更新 `CLAUDE.md`、`TASKS.md`、`DECISIONS.md` 中的命名和决策记录。

## [0.2.0] - 2026-06-01

### 新增

- 新增首批法律图表场景库，覆盖通用图表、借款、票据、建设工程、土地与房地产、国际货物买卖、公司股权、证据和复合案件。
- 新增法律图表编排规则引用文件，沉淀受众、图表类型、内容筛选和表达规则。
- 新增一步到位输出流程，明确 `.drawio`、SVG、PNG、PDF 的默认交付策略。
- 新增质量检查清单，覆盖事实表达、场景选择、视觉版面、draw.io XML 和导出图片检查。
- 新增 CC-BY-NC 许可证文件。

### 改进

- 将技能主入口从 6 类图表模板扩展为以场景路由驱动的一键出图流程。
- 将默认交付从“生成 XML/按需导出”调整为“默认导出可用图片并保留 draw.io 源文件”。
- 更新 frontmatter，增加版本、许可证、作者和主页信息。

### 文档完善

- 新增 `TASKS.md` 记录当前升级与后续模板化任务。
- 新增 `DECISIONS.md` 记录 draw.io 源文件加默认图片交付的技术路线决策。
