# 解释性 SVG

先按[编排规则](visual-composition-rules.md)定读者任务和图型。有顺序、条件、归集或状态变化需要解释时，再用动作引导视线。稳定关系、精确对照和逐项核数优先使用可以停下来细读的画面或表格。

| 读者要看懂的变化 | 画面做法 | 法律信息要保留 |
| --- | --- | --- |
| 哪个条件进入哪条程序或服务路径 | 显示条件满足后实际新增的记录、对象归属或阶段变化 | 两条分支的触发条件、各自结果，示例假设 |
| 分散材料如何归到同一事实 | 保持各份来源身份，移动到对应事件或争点旁 | 各自日期、出处与状态。记载差异仍然可见 |
| 两段期间如何重叠、分割或归并 | 共用日期基准，保留原区间，让其副本对齐。结果保留接合位置或交集 | 原始起止、计量粒度、首尾口径、重复部分和结果的适用范围 |
| 一项工作怎样交给下一角色 | 同一对象跨越职责分区，停在下一接手节点 | 责任主体、必需输入，以及尚未完成的事项 |
| 对象的样态或范围发生什么变化 | 用对应位置对照或短时替换 | 原样与后样的标识、版本、范围和限定 |

只有选择、展开和原页定位需要操作时，用[离线 HTML](reading-modes.md#交互与动态-svg)承载交互。一个文件也可同时嵌入本地 SVG 和普通证据链接。

## 按读者问题选构图

先核对本次材料里什么能保持不变，什么会改变判断。每次围绕一个问题选一种构图。下表的链接打开合成示例的静态稿。改用真实材料时，页码、原文、主体、金额、图形位置与替代文字一起换，重新核验动作和结果。

| 读者要解决的问题 | 图中保留什么 | 条件变化时怎么画 |
| --- | --- | --- |
| 哪一区还缺验收记录？ | [查看分区](../assets/examples/reading/area-records/gap.static.svg)。用同一组区域对照变更单、施工日志和验收单，标明各自能证明什么和原件页码。分区只作索引。 | [补入一页](../assets/examples/reading/area-records/listed.static.svg)后，只在有记载的区域补出处。未列明仍需补查，有记录也不等于认定履行。位置固定就能看出缺口，两种情形都用静态图。 |
| 补件后谁现在就能做什么？ | [只交一份](../assets/examples/reading/material-handoff/partial.static.svg)。固定客户和律师的位置，移动实际交来的材料，交出一方留下已交记录。律师可先核这份，客户继续补另一份。 | [两份已收](../assets/examples/reading/material-handoff/received.static.svg)仍须核对。只有已核实达到约定条件，才画[可以启动初评](../assets/examples/reading/material-handoff/checked.static.svg)。播放到末尾不能替业务人员确认完成。 |
| 付款期限从哪天开始？ | [起算对照](../assets/examples/reading/payment-start/later.static.svg)。同一刻度上保留原稿和修订稿，用两段等长区间说明期限不变，起点相差多少。 | [收票时验收已合格](../assets/examples/reading/payment-start/together.static.svg)就让两段对齐。若触发日期待核，保留已知条件，不测算差值。 |
| 修订究竟增加了哪几个字？ | [原句修订](../assets/examples/reading/clause-insert/later.static.svg)。保留原稿，修订行在插入处腾出空间，将新增词组放回句子，只标出变化的词。 | [起点相同](../assets/examples/reading/clause-insert/together.static.svg)时，新增条件仍然存在。需要看清原文时，时间差只作辅助。 |
| 三行记录为什么只算两笔？ | [合并同一笔](../assets/examples/reading/payment-merge/matched.static.svg)。保留三条来源，将已核实同笔的两条归到同一计数位置，另一笔单列。 | [回单缺号](../assets/examples/reading/payment-merge/missing-id.static.svg)时断开对应关系，区分明细小计与两份材料合计待核。 |
| 回单对应明细里的哪一行？ | [凭证对齐](../assets/examples/reading/payment-align/matched.static.svg)。保留原行顺序与页码，按可跨材料核实的交易标识对齐对应行。 | [只能看见金额](../assets/examples/reading/payment-align/missing-id.static.svg)时保持错开，静态标明待核。不能仅凭等额、同日或位置相邻认定同笔。款项用途另核。 |

动图的源文件与静态稿同目录、同名前缀。例如 `material-handoff/partial.static.svg` 对应 `partial.skeleton.svg` 与 `partial.timeline.json`。在[编译与交付](#编译与交付)时选用这一对文件。印刷或不支持播放的载体直接使用配套的 `.static.svg`，不要从骨架覆盖它。没有轨道的示例只交静态稿。

客户问“现在怎么配合”，只展示这次已知的交接状态和双方下一步。材料份数、先后顺序和启动条件取自本次约定。只有讲完整流程时才并列各阶段，并标明哪些是假设。若任务是逐笔核数、逐页查证或填报，保留可核的明细表。

## 动作计划

- 先找图里哪一种关系值得在读者眼前建立。时间或数量先建立共尺，再沿读法逐段绘线；证据定位让来源线落回对应事实；比较区间让交集在同一刻度上形成。保留可辨认的参照和必要标签。实体移交适合移动对象，其余变化可由线段、区域、轮廓或投影承担。
- 写下静态版已经表达的事实和条件，再写一句运动额外帮助看懂的关系。先安排识别对象的初态、中途交接和结果停留。
- 用初态、动作、结果三个画面回答同一个问题。每段动作要能指出读者因此看见的顺序、同时性、汇合、拆分、归属或状态变化。光点、描边和缩放可辅助手势与定位。现有静态箭头已经说清路线时，保持静态分支图即可。
- 形随机能：手机外框可以帮助识别设备，可以保留；案卷对读直接呈现来源与摘录，不需要弧线装订、书脊、卷边。曲线只用于表现实际轮廓、路径或结构。
- 保持同一对象的可辨形状或位置锚点。给条件分支标注条件。若仅演示一条可能路线，在相邻正文或图内短标签交代示例情形。画面的相继出现应与业务顺序一致，示例路径也不表达案件结果已发生。
- 每个状态切换都要能指出具体触发事件和依据。收到材料时写收件与待核事项，确认材料齐备后再切换到齐备。显示“核对后给初评”时，把条件和下一步一起留在画面上。讲者翻页和读者点击仅控制观看位置。
- 通常把一段解释安排在 3–5 秒，给结果留可读停留。电子方案默认播放一次或由讲解者触发，适合复读的载体按约定循环。复杂过程可按阅读任务拆段。
- 静态稿保留必须看见的标签、条件、事实状态和来源。法院材料、Word、纸面和减少动效环境用静态副本。线上播放器、Markdown 与各类编辑器按实际载体验证。
- 对照证据覆盖时，先固定共同的对象或部位基准，再让各来源的覆盖沿该基准形成；最后指出缺少哪一份记录及下一核查动作。缺少验收记录不等于工程未完成，也不等于已经验收。标识来源、覆盖和待核边界，静态稿独立保留这些信息。

## 按载体交付

法律业务里的关系、证据、责任与状态由本 Skill 组织和验收。通用文章插图或知识机制图由 `svg-article-illustrator` 负责。法律图件选定动效后复用后者的编译、导出及测量工具。章节和页面仍由方案、庭前提纲、Slides、Code Slides 或网站的入口编排。

| 载体 | 图件如何进入 | 到实际载体核对什么 |
| --- | --- | --- |
| 服务方案 | Word/PDF 插入静态对照或打印图。电子方案可在对应章节提供一次播放和重播，图中保留启动条件、分工和下一步。 | 静态稿完整回答问题。补件交接或条件切换在电子稿里有清楚的前后状态。 |
| 庭前准备与出示 | 庭前 HTML 中可播放争点形成、区间变化或材料交接。打开卷页使用普通链接；正式出示提供可定位原件的静态图。 | 停在任一讲解状态都能辨认来源、异议和待补项。播放和切换只改变观看位置。 |
| Slides / PPTX | 默认用静态矢量或高清图。需按讲解分步时，可把关键状态分到连续幻灯片，沿用同一组对象和定位。动画以实测播放器为准。 | 打开目标演示软件和导出的 PDF，分别核对文字、比例、关键状态及限定。 |
| Code Slides / HTML 演示 | 把图嵌进单张场景，由讲者在解释点触发。可以将几个关键状态交给宿主分步控制，配合讲述停住、回看和继续。提供静态讲义。 | 进入、退回与重播时检查起点、结束状态和文字可见性。翻页键与图件操作各有焦点。 |
| 网页与产品界面 | 页面负责导航、布局、筛选和操作反馈。嵌入图承担关系和变化的解释，说明控件宜靠近对应图件。优先交付正文宽度适配和可键盘操作的播放、重播入口。 | 窄屏、键盘、触屏和减少动效模式下，可看清同一组条件、状态和来源。无脚本或资源不可用时静态稿仍可读。 |

交接给宿主的内容包括动态 SVG、足以独立阅读的静态稿、替代文字、使用宽度、触发方式和需要停留的状态。图件可重复插入时，用独立图片或为内联的 SVG ID 和全部引用加实例前缀。题注沿用文档语境；播放、查证和切换使用可聚焦的控件与链接。

## 编译与交付

按已安装的 Skill 名查找 `svg-article-illustrator`，使用其 `references/timeline-tools.md` 中的 SVG 骨架、`data-cue` 与 JSON 秒数轨道。该工具负责编译、检查、清理和测量，图面信息、受众规则和静态交付由 Legal Visualization 确定。该工具缺失或实际载体不播放时，交静态版，并标明动效交付的验证状态。

将 `illustrator_dir` 指向已安装的文章配图 Skill，`sample_dir` 指向本次图稿的工作副本目录。以只交一份材料为例，`sample_dir` 下应有 `partial.skeleton.svg` 与 `partial.timeline.json`。在工作目录中运行一次本地编译与试画。

```bash
sample="$sample_dir/partial"
python3 "$illustrator_dir/scripts/check_figure.py" \
  "$sample.skeleton.svg" "$sample.timeline.json" -o handoff-check
```

输出使用新目录。`figure.svg` 用于播放，`frames.json` 记录关键帧检查结果。缺浏览器时可按上文工具文档的本地编译与校验步骤生成文件，另记播放未验。印刷直接用[本次交接的静态稿](../assets/examples/reading/material-handoff/partial.static.svg)。

其他样例换用相应目录、文件前缀和新输出目录。客户需要看完整流程时，`client-handoff` 的[骨架](../assets/examples/litigation/client-handoff.skeleton.svg)和[秒数轨道](../assets/examples/litigation/client-handoff.timeline.json)展示条件变化。[静态对照](../assets/examples/litigation/client-handoff.static.svg)将待补、已收待核、核对后的动作并列，适合说明流程。

两段工期记录的[骨架](../assets/examples/litigation/service-change.skeleton.svg)与[时间轴](../assets/examples/litigation/service-change.timeline.json)用 `service-change` 前缀。两段记录横向锚定日期，归并行显示重叠的两个日格和结果。副本在移出和归并时会与原条、结果条叠放。若检查提示重叠，逐帧核对是否只叠合对应日期，文字和原记录是否可读。这一例的骨架本身包含完整结果，按同一工具文档的“本地 SVG/HTML 片段交接”说明，用 `--allow-static` 另存副本。其他示例先查配套静态稿。

证据覆盖关系可参考合成示例：[骨架](../assets/examples/litigation/evidence-scope.skeleton.svg)、[秒数轨道](../assets/examples/litigation/evidence-scope.timeline.json)和[静态稿](../assets/examples/litigation/evidence-scope.static.svg)。两份记录沿相同部位对齐，以范围线和投影显出差异；证据号、页码及覆盖文字始终可读，运动只用于建立关系。该构图只是示例，实际图型应由材料和阅读任务决定。文件名前缀换成 `evidence-scope`。

将全阶段动图另存为 `client-handoff.svg`，与 `client-handoff.static.svg` 和[讲解页样例](../assets/examples/litigation/client-handoff-demo.html)放在同一目录，可试实际的播放入口。它先显示静态对照。网页可用 `picture` 在 `print` 或 `prefers-reduced-motion: reduce` 下选择静态图。Word 与 PDF 从静态副本生成。正式文件使用清理后的 SVG，保留制作骨架和时间轴供修改。用编译产物执行有标注的 DOM 测量。

## 真实画面复核

两组可复用的合成对照如下。按上文命令替换同名前缀编译和导出，打印使用配套静态稿。

| 读者问题 | 可编辑示例 | 换一个条件复核 |
| --- | --- | --- |
| 付款仍为 10 日，新增的词改变了哪一步？ | [草案对读](../assets/examples/litigation/contract-revision.skeleton.svg) · [轨道](../assets/examples/litigation/contract-revision.timeline.json) · [静态](../assets/examples/litigation/contract-revision.static.svg) | 两版同时保留。假设先收票，再验收，分两次核对起算条件。若收票时验收已合格，两版在此例中应同时满足条件。 |
| 两份凭证的三行记录能合计成几笔？ | [入账核对](../assets/examples/litigation/payment-match.skeleton.svg) · [轨道](../assets/examples/litigation/payment-match.timeline.json) · [静态](../assets/examples/litigation/payment-match.static.svg) | 示例已核准交易号可跨材料对应。若只有金额相同，去掉匹配线与确定合计，标出仍需核对的依据。款项用途另核。 |

入账示例的直线描绘需要支持 `line` 描线的文章工具链（1.4.0 起）。两组示例均可独立用静态稿逐项核对。只有需要带读者理解条件或查重过程时才播放。将讲解页中的时点当作阅读位置，暂停或复位不改变案件状态。

遇到交接、归集或证据定位，先把初态、关系实际改变的一刻、结果停留并排看一次。中间画面按业务动作选取：材料刚跨过两方边界、两段日期第一次重合、标注落到对应原文处。检查同一对象能否认出、条件在哪一刻成立、结果是否提前出现。关键画面对照供制作复核；纸面交付另按读者任务决定用并排状态还是一张对照表。

在最终宿主和实际正文宽度先读一次静态稿，再看运动稿。对照两份媒介查必要标签和条件是否都能看到。分别检查起始、关键交接、结果停留和结束或复位。检查真实文字边界、线条遮挡、视线指向和缩小时的可读性。结构检查与浏览器截图分别记录。自动播放和手动回放各检查一次，循环方案还要核下一轮。浏览器播放证据对应当前宿主，其他阅读器的表现单独记录。
