# 秒数时间轴工具

命令在 Skill 目录运行。`scripts/svg_motion.py` 仅依赖 Python 3.9+ 标准库；读显式输入、写显式输出，不联网、不安装、不修改源文件。已有输出默认拒绝，确认替换用 `--force`。错误退出码 1，命令行用法错误为 2；validate 总是输出 JSON，失败不出成功标记。

```bash
python3 scripts/svg_motion.py compile assets/demo.skeleton.svg assets/demo.timeline.json -o /tmp/demo.svg
python3 scripts/svg_motion.py validate /tmp/demo.svg
python3 scripts/svg_motion.py preview /tmp/demo.svg -o /tmp/demo.html
python3 scripts/svg_motion.py publish /tmp/demo.svg -o /tmp/demo.publish.svg
```

## 一次试画和读回

```sh
python3 scripts/check_figure.py 01.skeleton.svg 01.timeline.json -o result-01 --at 0.8 1.6 3.2
```

复用 `svg_motion.py` 的编译、校验、预览和本地 publish。输出目录必须新建，图稿与时间轴不会被覆盖。省略 `--at` 时，按轨道选取首帧、离散切换前后、短暂停留、变化途中与最后的结果，每种宽度最多 16 张。循环边界另做布局测量。轨道只能提示视觉变化，不能判断业务交接点。动作密集或需精查接触、遮挡时，用 `--at` 指定本轮时点，自动补首帧。手机和桌面分别看图，并在预览中复核连续播放。

- `figure.svg` 是清除制作标记的交付文件，`preview.html` 保留制作标记。`frames.json` 将采样结果绑定到编译版与交付版。图像文件仅供查看关键帧。
- 控制台列出手机抽帧时每个具名对象的包围盒 `[左, 上, 宽, 高]`，单位是 SVG 画布单位。位置反映父组和本组的共同变换。透明度含祖先作用。裁切、后画的覆盖物、路径留白和子元素的局部显隐要看实际帧。用 `data-layout-id` 等标注补充[布局测量](layout-verification.md)，`data-cue` 负责跟踪对象。
- 需逐件核对时，按同一类物件的总数分别标 `data-cue="sample-1"`、`sample-2` 等，命令加 `--count sample=2`，不同类可多次指定。按实际实例编号，模板定义与位置标记不编号。先核编号。浏览器另在取样时检查同组非透明对象的包围盒，完全相同报 `coincident-items`。有意叠放时保留证据。有位置差或局部遮挡时仍可能数不清。停留时再按图数一遍，留意重叠、重复画出起点和终点、漏标或意外消失。具名对象完全出界报 `cue-outside-canvas`，未声明裁切的对象跨边报 `cue-crosses-edge`。出画本身是内容时保留理由。
- `cue-over-label` 仅在文字中线抽样命中其他具名对象的前景时提示。检查文字与实物之间的层次。相交本身可以传达信息，按画面判断。透明区域、局部笔画与未标图形仍可能误报或漏报。
- 依赖 Python 3.9+。浏览器取帧另用本机已有的 Python Playwright 和 Chromium 或 Chrome，隔离无头运行。退出 0 的 `MEASURED` 表示完成采样且布局未报错。退出 2 的 `REVIEW` 列出待复核时点；`NOT_VERIFIED` 表示缺浏览器实测，改用现有预览入口。输入、编译或写出错误退出 1。未标注图形等警告随报告保留。
- 每次有效取帧都有 `visual-check.txt`，用于对照原文、路径和时间轴复查首尾状态。即使返回 `MEASURED` 也要读一遍。只保留抽帧时透明度大于 0.05 的前十个具名对象作提示，其余见完整记录。
- 收到 `REVIEW` 时先读 `review.txt`，再从 `frames.json` 查具体时刻。短反馈显示文字开头、实测字号或完整入画所需的最小移动距离。距离使用画布坐标，对坐标轴未缩放或旋转的平移轨给出该帧参考区间。它只计包围盒，未计描边。改父组或子物件后须重测。自修时只需原段落、上次源图和时轴、这份短反馈及相关帧。保留上一稿。改完重跑同一命令，换新目录。先看关键关系，再看文字和留白。若同一处反复失败，简化动作或[重构](visual-design.md#判断旧图该改到哪一层)。刻意出画或叠放按实际画面解释，别为消警改变事实。
- 分镜或前后对比允许同一对象在两个画面各画一次。这种情形按画面分别编号、分别核对，避免把两次状态当成两件实物。
- 也可分步使用原有命令。运行条件只允许文字输出时，提供不含动画的骨架和秒数时间轴，由可执行环境编译和验收。

### 核对固定参照

例如回读前一页时，页末文字 `front` 应始终留在原位。用一份配套源稿试跑。

```sh
sample=assets/examples/reading/page-window/overlap
python3 scripts/check_figure.py "$sample.skeleton.svg" "$sample.timeline.json" --fixed front -o check-overlap
```

`--fixed NAME` 可重复，填本段不应受任何动画轨道影响的 `data-cue`。编译后先查结构。标记缺失、为空、位于定义区或受到自身、父层、子树及本地引用的动画影响时，退出 1，不产出试画目录。引用副本本身移动不妨碍原件固定。需要局部高亮时，把强调层与原件分开，只标记原件。

浏览器抽帧时另查标记对象的包围盒和透明度。对象未测到、宽高同时为零或实测透明度不高于 0.001 时，报告 `fixed-cue-hidden`，返回 `REVIEW`，退出 2。抽帧不能保证每个子项都可见、没有被遮挡或文字足够清楚。

首次讲解允许建立的关系，在切换条件时可能需要固定。分别试画两段，`frames.json` 的 `fixed_cues` 只记录本段检查的名字。它不比较两份骨架的数值、文字、坐标或遮挡，也不能判断哪些事实该变。仍须对照实际画面和来源。

### 按时点核对成图

当总数没错但可能归错对象，或首尾相同却可能提前显示结果时，可对**实际交付的 SVG**运行 [check_states.py](../scripts/check_states.py)。它和试画使用同一套本地浏览器依赖。简单配图直接对读即可。

先从原文、记录或独立的核对表记下预期值和位置。再把各字段与图中独立的纯文字 `<text id="…">` 对上。使用清理后仍保留的 `id`，不用 `data-cue`。不要从成图、轨道或同一份制图数据反生成答案。下面只演示输入语法。

```json
{
  "fields": {
    "选项": {"source": "操作记录第 2 行", "ids": ["local-old", "local-new"]},
    "列表": {"source": "刷新前后的两次观察", "ids": ["shown"]}
  },
  "checks": [
    {"at": 0, "values": {"选项": "全部", "列表": "18 项"}},
    {"at": 1.6, "values": {"选项": "仅本组", "列表": "18 项"}}
  ]
}
```

```sh
python3 scripts/check_states.py figure.svg expected.json --static paper.svg
```

- `fields` 的名称来自本图。每个字段列出它的所有候选文字 ID，同一时刻只应有一个可见。已知缺口用图上明确的限定词核对。每个时点的 `values` 都包含未变项。上下文容易混淆时，把对象标识本身也列成字段。
- `at` 用本图播放秒数，按时间递增，避开两态交接的模糊瞬间。静态原图只写一次 `0`。检查运动中的误读时，在触发前后和容易看错的停留处各取样。`--static` 可省略，提供时与最后一个指定时点对读。选择能代表所交付结果的时点，循环图避开复位。静态副本可省去不用的备选文字，保留在用的 ID。
- 最后一次取样和静态对照若确有行列关系，可给字段加 `"row": "另一字段名"` 或 `"column": "另一字段名"`。选能区分相邻对象的短标识作参照。同一行看文字的纵向中心是否落在参照字框的高度内，同一列看横向中心是否落在参照字框的宽度内。不要拿跨行长句当参照。仅在对齐本身传递归属时用。重排的纸稿可另列绑定，按同一份事实独立核对。
- 命令输出本地 JSON，含输入摘要、375 和 800 CSS px 的取样及偏差。`MATCH` 返回 0，只表示所列读数符合。`MISMATCH` 或 `INVALID` 返回 1，按字段和来源核对落点、时序与输入。浏览器无法测量时 `NOT_VERIFIED` 返回 2。预期表和回读记录只留在工作区。
- 普通核对只查列出的独立填充文字、可见数量、边界与声明的对齐。按显示属性、合成透明度大于 0.05 和实测尺寸判定候选文字。文字相符仍可能连错对象或在两次观察之间闪过错误状态。

### 核对连线与过程

**先判断依据覆盖了什么。** 只有几次观察就沿用上面的按点核对。能独立说明整个演示期间哪些值要保持、哪些时刻才允许改变时，才给同一命令加 `--process`。同一时间连续观察与事后两张相同的截图，支持的判断不同。若只在带读原文，区间按事先确定的阅读节奏核对，不把描线完成时间当成业务发生时间。

```sh
python3 scripts/check_states.py figure.svg expected.json --process --static paper.svg
```

- **区间取样。** `checks` 从 0 秒开始。每条完整预期从 `at` 起保持到下一条，最后一条保持到本轮结束。变化时刻取自独立底稿。工具从最终 SVG 读取所有动画的 `keyTimes`，合并两边的变化时刻，在间隔内的两侧和中间补查。零散时点不能扩写成区间。循环只写一轮，不列复位点，工具读两轮。从 0 秒开始描线时允许首帧尚无笔迹，区间内随即核对描线。单次播放另核末帧。区间内声明的行列约束也要保持。变化过密无法可靠测量时列为未验。
- **选中底色。** 某字段的选中状态还靠底色表达时，可给该字段加 `"backing": ["mark-a","mark-b"]`，列出所有候选底色。每个 ID 指一个 `rect` 或只含一个矩形的组。同时应恰有一个可见填色矩形，覆盖当前字段字框四角。把被选中的字放在字段 `ids` 里，不把始终可见的普通选项也列成选中态。判定不了的勾、轮廓、对比度或遮挡要看实图。
- **线与括号。** 只在真实联系靠线条表达时使用。可单独按点核，也可与区间核对合用。在预期表顶层加 `relations`，每条 `checks` 同时写 `pairs`。以下是语法片段，字段名须已在 `fields` 中定义。

```json
{"relations":{"source":"记录与对象的对应依据","anchors":["记录","甲","乙"],"gap":18,"group":"links"}}
```

`anchors` 包括可能误接的其他候选。`gap` 是线端到文字外框允许的最大图内距离，用本图的 `viewBox` 单位，根据相邻对象的实际间隔定。`pairs` 列出画完的线条，按路径起笔与收笔顺序写字段名，例如 `"pairs":[["记录","乙"]]`。仍在描画的部分另列 `"drawing":[["记录","甲"]]`。没有联系就写 `"pairs":[]` 并省略 `drawing`。进入独立纸稿前，应选取已读完的状态。

工具在浏览器里测量可见线条的两端，核对实际画出的部分是否越界或穿过其他候选字框。优先把所有相关线条放入同一独立 `g`，用 `group` 指定该组 ID，组内只放连续单段的 `path`、`line`、`polyline` 和它们的动画。少线、多线、两端归属不唯一、路线穿过旁项都要复核。没有 `group` 时只在全图中查找端点靠近候选的线，忽略两端都远离候选或同属一个字段的局部装饰。只有一端接近候选时无法排除悬空线，先人工复核或分组再查。核对“没有连线”时尤其要查指定范围是否完整。

**结果边界。** 支持本工具链的实线与受控描线。可能引入连线或重复候选的 `use` 实例、多段子路径、其他虚线模式和 SVG 箭头标记不能直接确认时返回 `NOT_VERIFIED`。路径从哪一端画起不能证明箭头语义。单独绘制的箭头、颜色、图标、裁切、叠放、未列对象、取样间隙和交付宿主仍须看实图。`MATCH` 只对应这份预期和已测画面，不能证明原始材料、业务效果或整段动画绝无错帧。

### 从静态结果重建动效

在 `assets/examples/reading/` 中，`.static.svg` 是可单独阅读的结果。要查看同一构图怎样到达结果，取同名前缀的骨架和轨道。例如从讨论页定位改字，用下列命令复查按下、换页和标词。

```sh
sample=assets/examples/reading/review-page/discussion
python3 scripts/check_figure.py "$sample.skeleton.svg" "$sample.timeline.json" -o review-trial --at 1.5 1.8 3.2
```

比较输出的 `figure.svg` 与原目录的 `discussion.static.svg`。替换正文时同时核对两个文件里的文字、位置、含义和无障碍描述。这里的单次播放样例停在结果，循环稿另核复位是否会被看作撤销。

## JSON 契约

```json
{"duration":5,"loop":true,"tracks":[
  {"target":"status","attribute":"opacity","calcMode":"linear","keyframes":[[0,0],[0.6,0],[1,1],[4.4,1],[4.8,0],[5,0]]},
  {"target":"cursor","attribute":"transform","type":"translate","keyframes":[[0,"600 320"],[1.2,"200 220"],[4.6,"200 220"],[5,"600 320"]]}
]}
```

- 顶层仅接受 `duration`（有限秒数）、可选 `loop`（boolean，默认 true）、非空 `tracks`。文章插图要求 `duration` 在 **3–5 秒**；低于 3 秒通常难以保留可读停留，高于 5 秒应先拆图或压缩过程。
- 每轨 `target` 对应骨架唯一且非空的 `data-cue`，支持中文。目标要有实际图形或文字。transform 目标限非空 `<g>`；opacity 可用于图形或组。
- `attribute` 取 `opacity`、`transform` 或 `stroke-dashoffset`。仅 transform 填 `type`，支持 `translate`、`scale`。同 target/attribute/type 不得重复。
- `keyframes` 为至少两个 `[秒数,值]`。首点 0、末点 duration，秒数严格递增，不自动 clamp 或纠正错误时码。静止段写两点相同值；瞬间切换用 discrete，不写重复时点。
- opacity 值为 `[0,1]` 数字。translate 为两个有限数字的字符串（`"20 30"`）或数组（`[20,30]`）。scale 为正数，或一/二个正数的字符串/数组；同轨维数一致。
- `calcMode` 可选 linear（默认）、discrete、spline。spline 额外提供 `keySplines` 数组，每区间一项，每项四个 `[0,1]` 数字，可为数组或空格分隔字符串。非 spline 不接收 keySplines。
- 未知字段、重复 JSON key、NaN、缺字段和非法目标均失败。所有轨道使用同一 duration、begin=0s 与 repeatCount（loop true 为 indefinite，false 为 1），末帧 freeze。浮点归一化若使极近时点合并，会被最终校验拒绝。

例如 spline 两个区间：`"keySplines":[[0.4,0,0.2,1],[0.4,0,0.2,1]]`。多个图可有不同 duration；同张图内共用周期，便于对齐状态与 scrub。

## 路径描线

当读者需要看到一条线依次经过哪些位置时，使用[两层间隔骨架](../assets/cadence.skeleton.svg)和[秒数轨道](../assets/cadence.timeline.json)。描线目标可用单个非空 `path`、两端不同的 `line` 或宽高为正的 `rect`。坐标和尺寸用无单位数。将可见的 `stroke`、`pathLength="100"` 和 `stroke-dasharray="100 100"` 直接写在目标上，不依赖父组描边或内联 style。矩形只描轮廓时加 `fill="none"`。

旧图中单笔从全隐到全显、虚线段与空隙都等于轮廓全长时，可用「原偏移 × 100 ÷ 全长」换算。例如长度 80，原偏移 80、40、0，换成 100、50、0。多个子路径、循环短虚线或独立时钟不能套用这个换算。保留旧稿，另建骨架与秒数轨道，按同一时点对读新旧图。

偏移量从 100 到 0 显出整条线。到达全长的 25% 时，偏移量为 75。轨道用 0 到 100 的有限数值，不加百分号或 type。描线沿几何长度前进，曲线经过某点的时间需按实际路径核对。多段互不相连的线分开编排。已用虚线表示推断或争议时保留其线型，另用端点或区域说明变化。

```bash
python3 scripts/svg_motion.py compile assets/cadence.skeleton.svg assets/cadence.timeline.json -o cadence.motion.svg
python3 scripts/svg_motion.py publish cadence.motion.svg -o cadence.svg
```

在浏览器核对线段起点、转折和终点。静态包围盒表示整条路径的位置，不能单凭它判断已经画到了哪里。需要保留旧图时先检查原稿，旧的 begin、from/to、CSS 写法和动态属性不会自动转换。

## 变换编译

骨架先通过校验且不含动画；重编译使用原骨架，不能把编译输出再当骨架。编译时在目标组内部增加运动 `<g>`，原静态 transform 不动。translate/scale 轨按 JSON 顺序从外到内嵌套；opacity 仍作用于 cue 外层。详见 [相对位移与绝对坐标](dynamic-svg.md)。

编译器不猜坐标意图、不重排文字、不静默调整轨道。外层静态坐标和绝对轨迹混用会双倍位移，只有浏览器测真实位置才发现作者意图偏差。

## validate 的 fail-closed 边界

这里的通过仅指下列检查，不是完整 SVG 规范验证或公众号白名单认证：

| 检查 | 失败条件/边界 |
|---|---|
| XML | 非 SVG 命名空间根、XML 无法解析、DTD/实体/外部样式处理指令 |
| 元素与属性 | 未列入脚本 TAGS/ATTRS 的元素、属性或命名空间；script、foreignObject、style 块、image、filter 均不在当前子集 |
| 资源与引用 | href 只允许现有本地 #id；url() 只允许现有本地 #id；拒绝外链、file、data URI、CSS @规则/转义/注释；id/cue 重复、use 引用递归失败。data-/aria- 是文字元数据，不作为资源解析 |
| CSS | 仅脚本 CSS 列出的内联属性；不支持 CSS 动画或任意样式表。此检查不替代完整 CSS 值语法验证 |
| viewBox | 四个有限数字，宽高为正。其他图形几何、path d 与所有静态属性值不作完整语义校验，留 DOM/截图验证 |
| 动画 | 至少一组原生 SMIL。animate 支持 opacity 和受控的 stroke-dashoffset，animateTransform 支持 translate/scale。核对 values、keyTimes、共同 dur（3–5 秒）、begin=0s、repeatCount、calcMode、数值范围与 spline。无动画文件仅能经 `--allow-static` 作为已记录例外通过。拒绝全恒定或全部确定永久隐藏的动画。 |
| 变换目标 | 空目标、定义区动画、同元素静态 transform 与 animateTransform、同属性竞争动画、additive=sum 或动画 href 均失败；使用有内容的嵌套组 |
| 循环 | 所有动画周期/repeatCount 一致；首尾值不同只警告，因为作者可能有意隐藏后复位；仍需查跨循环画面 |

有效的 SVG 可能超出此保守子集。失败后改为本子集、选择其他可验证路径，或明确缺失验证；不要因为浏览器显示就略过失败。要扩展子集，先加独立验证与正反例，再改 allowlist。引用检查确认目标存在和 use 无递归，不验证每一种引用目标类型、无障碍语义或 CSS 像素效果。

可见性检查只排除本子集中可确定的无效轨道；它不验证实际像素变化、遮挡、复杂CSS或解释增益。单条恒定/隐藏轨与其他有效轨共存时给警告，仍需浏览器复核。

报告包含 UTF-8 字节数、SHA-256、动画数、错误与警告，便于绑定当前源码。无外部资源的通过不代表纯矢量统计包含了字体文件，字体仍依赖浏览器环境。

## 自包含预览

preview 将 SVG、布局测量函数与控制脚本嵌入单 HTML，可用 file:// 打开，不启动服务、不复制富文本、不自动发布。支持播放、暂停、重置、±1 秒、0.01 秒滑杆、375px/800px 切换与当前帧测量。小窗口可滚动查看 800px 版本，正式测量须核实际 `width`。

[定格和播放对读](reading-sequence.md#定格和播放对读)时，拖到关键结果，点「记下当前帧」，再「从头播放」。点「回看」返回该时点。可展开「选择临时遮住的文字」，勾掉会直接给出答案的说明，保留必要的对象名和条件。遮字仅影响本地预览，量版前点「恢复全部文字」。同一 `text` 内的多段文字会一起隐藏，混合了必要标注时保留该项。

程序定位可用 `svg.pauseAnimations(); svg.setCurrentTime(seconds)`，调用 `window.measureSvgLayout(svg)`，函数自行有界等待字体和两帧；后台或超过 2 秒抛 NOT_VERIFIED，不能当成该时点通过。HTML 的 JS 是制作工具，最终发布的 SVG 无 JS。

## 本地 SVG/HTML 片段交接

`publish input.svg -o output.svg [--force]` 默认只接收含原生 SMIL 的动态 SVG；静态例外须在配图计划和交付说明中逐图记录理由后，额外加 `--allow-static`。先执行完整现有校验，再删除所有元素上的制作 `data-*` 属性，序列化后重新校验。保留 id、viewBox、文字、图形层级、局部引用、`animate` / `animateTransform` 及其关键属性；不重新编译时间轴，不添加 JS、CSS 动画或外链。现有输出默认拒绝覆盖，`--force` 也不能把输入路径作为输出。无效输入即使配 --force 也不改已有输出。

这是本地交付文件整理，命令名不代表已经向公众号发布或通过其后台认证。制作源 SVG 与 timeline 另行保留；清理版不再含 DOM 布局标注，布局测量继续使用制作源，交接后核动画与视觉是否保留。

1. 在本地文本编辑器打开生成的 publish.svg，复制完整 `<svg ...>…</svg>`，不要复制 Markdown 代码围栏、preview.html 的脚本或控制栏。多个图保留各自唯一 id 前缀。
2. 如已有富文本格式化器/编辑器支持 HTML 源码片段，将 SVG 放入其内容区；可手动组成 `<section>完整SVG源码</section>`。需要本地浏览器查看时，把该片段放入普通 HTML 的 body 即可，动画由 SVG 自身 SMIL 播放，无需 JS。
3. 普通公众号可视编辑区不等于 HTML 源码入口，直接粘贴 `<svg>` 字符串可能显示为文字。用户可从本地 HTML 选择渲染内容手动复制粘贴，或沿其已有可保留 SVG 的源码/富文本工具交接；两条路径都需实际核对，不能用浏览器播放成功代替后台解析证据。
4. 用户手动交接后，逐项记录编辑器保存、重新打开、公众号预览与手机结果；核 XML 层级、SMIL 标签/时码是否仍在、无脚本依赖及实际循环。被清洗或尚未验证就记录 NOT_VERIFIED；此 Skill 不操作微信账号，也不自动发送/发布。
