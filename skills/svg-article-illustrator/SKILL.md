---
name: svg-article-illustrator
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "1.4.5"
license: MIT
description: 根据文章内容创作动态 SVG 文章配图，以构图、图形关系和状态变化解释内容；默认输出3–5秒原生SMIL动画，静态图仅作为明确例外。支持时间轴编译、布局检查与PNG导出；不用于完整视频制作或自动发布。
---
# SVG Article Illustrator

读正文和项目约定。默认交付 **3–5 秒原生 SMIL 动态 SVG**。先选构图，再制作代表图，确认事实和关键帧后扩展全篇。

先问读者看完要能做什么。围绕操作、核对、比较、追踪、辨认结构或解释机制等主问题，[从关系选画法](references/visual-design.md#按关系选择画法)，再看相近样例。拿掉题材名和界面外壳后，读者还能凭什么认出这种关系？比如引用一句话和交出一份原件，起点留下的东西不同。样例里有、正文没有的后续步骤就不画。原文用清单更方便查找时可以不配图。

校准画面精致度时，只看[仓库审阅和两层错峰](references/visual-design.md#审美参照)。其余样例供查动作与信息关系。新图按自己的内容构图，不必套用网页或时间轴。

跨页、查改字或找操作入口，先看[同题怎样选构图](references/visual-design.md#同题怎样选构图)。讲跨窗引用先判断[原处留下什么](references/ui-interaction.md#引用与采用)。界面动效先分清[哪一处真的改变了](references/ui-interaction.md#哪一处真的改变了)，再决定读者需要看到哪个操作或反馈。法律主题文章可用本技能讲机制。实际办案、方案或庭审需要核对事实状态和出处时，交给 `legal-visualization` 组织图件，按需复用这里的动画工具。

## 从正文到画面

1. **先选值得画的关系。** 读完整篇，找出最难凭一句话说清的地方。图位由理解需要决定。能共用同一场景说清的相邻段落可合图，已经清楚的地方留给正文。按原文核对象、条件、时间、量纲和比例。示意量不要画成貌似精确的数值。
2. **先在小画幅上作选择。** 每个图位简画或简述两个真正不同的空间安排。各用一句话交代主形占哪里、眼睛接着看哪里、什么关系一眼可见。先写出遮字后的两幅轮廓。至少一个方案直接把段落中的物件、痕迹或共同尺度放大成完整主形，拿掉流程框架与另加的箭头。另一方案改变观察位置或空间关系。两幅若都可概括为相同区域排列和视线路径，就换掉一幅再比。并排选更能让读者自己发现关系的一个，记淘汰理由。代表图或难分优劣时先做两张无结论的静态 SVG 小样，按手机宽度缩看，再交独立读者只看图选择，才进入动画制作。[构图取舍与示例](references/visual-design.md#用小样选构图)
3. **让主体有分量。** 按杂志内页插画构思。先做一幅首帧就值得看的插画。让主要关系占住画面，先画深浅分明的面和轮廓，再添必要的线与标注。用物件的边、缝、缺口或真实刻度来分组。除非容器本身有含义，不用一排配字小框代替场景。放大最有辨识度的轮廓，让它的结构、切面、接触处或真实刻度本身表达关系。深浅分出主面、次面与背景，强调色只落在需要追踪的差异上。留白把相关物围在一起。缩小后若只剩一排小图标、几个同样重的框或零散细线，重排主次。随文图舍去正文已说的标题和总结句，保留必要名字、短标签、单位和条件。[画面质感](references/core-principles.md#缩略图和实尺寸)
4. **用动作表达变化。** 首帧把主物、参照和需要比较的事实摆好。让主要画面在任意时刻都能读，优先只给发生改变的对象写轨道。只动决定理解的部分，优先让对象自身转移、伸缩、显露边界或改变相互位置。文字与稳定参照常驻，显隐用于真的增减或状态替换。删掉入场表演。如果相邻几张都要等字和图标挨个出现，回到对象重新设计。末态给人读完的时间。按[沿用、局改或重画](references/visual-design.md#判断旧图该改到哪一层)处理读不懂的图。

给需核对的固定参照和运动对象各一个唯一 `data-cue`。核数量时连续编号。连续场景内用同一对象表示位置变化，复制与分屏比较按原义处理。共同运动的对象放在同一父组。按[动作的含义](references/reading-sequence.md#分清画面和事实各自的变化)核对途中接触、停靠和复位。换一个条件时，检查受影响的结果和仍该保持原样的部分。可用 [`--fixed`](references/timeline-tools.md#核对固定参照)排查误动。字段容易归错时，[从成图回读](references/timeline-tools.md#按时点核对成图)。如果线、括号或选中底色也在传递意思，再看它实际指向谁。有连续记录时按[交付图中的实际变化补查过程](references/timeline-tools.md#核对连线与过程)，只有两次观察就保留中间的未知。

## 一张图的最短制作路径

按[画布规范](references/core-principles.md#画布与样式)选尺寸。常用宽 800，浅灰 `#F3F4F4` 圆角底、深墨字、深青强调。手机正文用 30–34 号起试，缩到 375 宽仍要读得清。主对象占据阅读中心，留足运动空间，删掉重复说明。用轮廓、局部细节和对齐帮助辨认。每张图 ID 加独立前缀。

先交给工具两个文件。源图用 `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450" style="width:100%;height:auto;display:block">` 这样的根元素。骨架只画静态内容。秒数时间轴中 `target` 必须匹配实际图形的 `data-cue`。**骨架把对象摆在最终位置。** 平移的起点填「初始位置减最终位置」，终点填 `[0,0]`。从左边往右移，起点横向偏移为负。父组移动后，子物件会同步移动。下面只示范语法。

```json
{"duration":4,"loop":true,"tracks":[
  {"target":"piece","attribute":"transform","type":"translate","keyframes":[[0,[-96,0]],[0.5,[-96,0]],[1.8,[0,0]],[4,[0,0]]]}
]}
```

优先用默认线性插值。每轨从 0 递增至全图周期。变换只用 `g` 上的相对平移或正值缩放。沿刻度、连接或轮廓逐段建立关系可用[路径描线](references/timeline-tools.md#路径描线)，文字与刻度保持原位。界面操作可拆看[仓库审阅的源图和轨道](references/ui-interaction.md#变换与可运行示例)。默认循环，复位会被误读为撤回或重复办理时用 `loop:false`，停在结果供重读。[时间轴契约](references/timeline-tools.md#json-契约)

在 Skill 目录运行，输入和输出换成实际路径。每轮用新目录。

```sh
python3 scripts/check_figure.py 01.skeleton.svg 01.timeline.json -o trial-01
```

定量图按源图实际编号前缀与原文总数传参。例如 `sample-1`、`sample-2` 用 `--count sample=2`，别照抄示例组名。核对参照物、编号、接触边缘，特别留意动作结束时有无物件出界或重影。目录内有 `figure.svg` 和 `preview.html`。有 Python Playwright 和本机浏览器时还会输出手机与桌面帧、对象位置及 `frames.json`。控制台按秒列出具名对象的边界与透明度。`REVIEW` 时按 `review.txt` 修正并复测。`NOT_VERIFIED` 时用可用的浏览器打开预览实测。取帧后读 `visual-check.txt`，核对图中前后差异和结论文字出现的时机。[取帧和排错](references/timeline-tools.md#一次试画和读回)

## 交付前检查

- **独立读图先于作者复盘。** 代表图小样和整组均给未见正文、计划或旧答案的新上下文。先只发遮字实图，收回并保存读法，再发有字版，最后才核正文。不要先给作者辩解或通过数。按[独立试读](references/reading-sequence.md#独立试读)逐张处理误读、取舍和连读疲劳。修订后用新读者复核，未能独立试读就注明。用 `python3 scripts/reading_board.py -o board 01.svg 02.svg` 按正文顺序生成两轮分开的材料。

- **逐张**。按[布局验收](references/layout-verification.md)检查桌面、375 CSS px 及更窄的实际版心。循环看两轮，单次播放看停留再重播。定格后[遮住结论再看动作](references/reading-sequence.md#定格和播放对读)，核对数量、时间、边缘和移动对象。若只看到标签或底框入场，找回该变的对象，返修重测。截图只供审图。
- **整组**。全文先看实图和已有图，按尚未讲清的关系补图。不给篇幅硬配张数。作者指定优先。运行 `scripts/vi_audit.py` 和 `scripts/motion_audit.py` 的 `--report-only`，把[相似图并排](references/reading-sequence.md#按正文顺序复核整组)。对提示指出定格会漏掉的那一步和时点，仍靠文字宣布结论时重画。
  - 核对 `vi_audit.py` 的底色覆盖数和待核位置。`--report-only` 遇到问题仍返回 0，须读 `VI_WARN` 或 JSON 的 `ok`。仅统计与 `viewBox` 或显式画布尺寸对齐的根级实色矩形。存在样式表或外链样式时不推断底色，样式继承、渐变和多候选须人工核实。
  - `background_coverage` 是已识别张数。`background_unknown`、`background_ambiguous` 分列未识别和多候选位置。覆盖不全时 `background_lightness_spread` 为 `null`，已识别部分仍按 `background_observed_spread` 检查超限。
- **回读**。交付经 `publish` 或 `validate` 核验的图，公众号 Markdown 副本默认内联完整 SVG。核正文、ID、动画和实际呈现。保留源骨架、时轴及验证结果。平台与真机按实际验证范围说明。静态仅用于明确要求、目标平台拒绝动画或动态确无阅读增益的图，逐图说明后用[静态路径](references/static-svg.md)。

## 按需加载

| 任务 | 参考 |
|---|---|
| 选画幅、安排文字与对象 | [共享原则](references/core-principles.md) |
| 固定用色与同类组件 | [同篇视觉系统](references/core-principles.md#同篇视觉系统vi) |
| 选择构图与主动作 | [按关系选择画法](references/visual-design.md#按关系选择画法) |
| 旧图取舍、从零构图、同题对照 | [判断修改范围](references/visual-design.md#判断旧图该改到哪一层) |
| 验证动效能否说清关系 | [定格和播放对读](references/reading-sequence.md#定格和播放对读) |
| 设计读者观看顺序、动作接续及新旧版本对照 | [阅读编排](references/reading-sequence.md) |
| 操作演示、机制或状态变化 | [动态 SVG](references/dynamic-svg.md) |
| 编译 JSON、校验与预览 CLI | [时间轴工具](references/timeline-tools.md) |
| DOM 测量、长文本、重叠反馈 | [布局验收](references/layout-verification.md) |
| 明确静态例外与静态后备 | [静态 SVG](references/static-svg.md) |
| 需要表现真实操作，或选择用界面呈现状态变化 | [UI 与微交互](references/ui-interaction.md) |
| 输出 PNG | [PNG 导出](references/png-export.md) |
| 多图有界委派 | [并行协作](references/multi-agent-generation.md) |
| 维护与回归、独立复验 | [验证设计](references/verification.md) |
| 借鉴来源与评估边界 | [来源记录](references/provenance.md) |

## 运行条件

编译和本地导出用 Python 3.9+ 标准库。浏览器取帧依赖另见[一次试画和读回](references/timeline-tools.md#一次试画和读回)。PNG 导出沿用 Node.js、Puppeteer 和浏览器。专用工具按需调用，发布和安装遵循用户授权。
