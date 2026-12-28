# DSH Plugin Dev 任务

## 2026-12-26 DPD-16 源码根与版本对照

- [x] `fix/repo/tool-status` 单写者完成 lint 与合成自测。原来仅配置选根时携带基线。保留该边界，新增 `--harness-baseline` 和独立的基线来源、对照结果，见[机械审查](SKILL.md#机械审查scriptslintmjs)。
- [x] 隔离 HOME 下以空目录作为 PATH，用 Node 22 的绝对路径运行 `skills/dsh-plugin-dev/scripts/test-lint.mjs`。85 项断言通过，含 11 项新增对照，覆盖匹配、偏差、无基线、缺事实、跨根隔离、参数缺值及二进制与清单的独立告警。
- `NOT_VERIFIED` 包括 Git 提交溯源（隔离路径未提供 Git）、真实源码检出、CLI 和宿主。独立验收与提交由集成者接续。

## 2026-12-13 迭代任务

- [x] 已评估 0.7.1 源码和近期插件验收记录。优先修正会误导开发判断的检查，再减少重复验收工作。下表列的是待办，尚未实施。

### 接手顺序

| 任务 | 优先级 | 状态 | 改动范围 |
| --- | --- | --- | --- |
| [DPD-01 客户端工厂识别](#dpd-01-客户端工厂识别) | P1 | DONE | lint §5 与自测 |
| [DPD-02 Host 入口解析](#dpd-02-host-入口解析) | P1 | DONE | lint §3 与自测 |
| [DPD-03 机器可读结果](#dpd-03-机器可读结果) | P1 | DONE | lint 参数、输出与自测 |
| [DPD-04 补丁文件检查](#dpd-04-补丁文件检查) | P2 | DONE | lint §2 与自测 |
| [DPD-05 原生页面回归](#dpd-05-原生页面回归) | P1 | DONE | [CDP 指南](references/native-regression-cdp.md) |
| [DPD-06 安装和升级验证](#dpd-06-安装和升级验证) | P1 | DONE | [隔离装载指南](references/desktop-load-and-isolation.md) |
| [DPD-07 回归用例的区分能力](#dpd-07-回归用例的区分能力) | P2 | DONE | [审查指南](references/iteration-review-lessons.md)及[报告模板](templates/plugin-quality-report.md) |
| [DPD-08 现有插件接手路径](#dpd-08-现有插件接手路径) | P2 | DONE | [开发入口](SKILL.md)第一步 |
| [DPD-09 Host↔Client 传输合同](#dpd-09-hostclient-传输合同) | P2 | DONE | [Host 要领](references/host-plugin-essentials.md) |
| [DPD-10 失败终态与证据溯源](#dpd-10-失败终态与证据溯源) | P2 | DONE | [审查指南](references/iteration-review-lessons.md)及[报告模板](templates/plugin-quality-report.md) |
| [DPD-11 手工内联构建](#dpd-11-手工内联构建) | P2 | DONE | [开发入口](SKILL.md)第 3 步 |
| [DPD-12 权威源与镜像方向](#dpd-12-权威源与镜像方向) | P2 | DONE | [移植语义](references/porting-semantics.md) |
| [DPD-13 修复矩阵与守卫范围](#dpd-13-修复矩阵与守卫范围) | P3 | DONE | [踩坑日志](references/pitfalls-log.md)及[审查指南](references/iteration-review-lessons.md) |
| [DPD-14 调度能力快照更正](#dpd-14-调度能力快照更正) | P1 | DONE | [官方能力目录](references/official-capabilities.md)与[0.2.2-rc.5 快照](references/harness-facts-022rc5.md) |
| [DPD-15 发行前包与索引校验](#dpd-15-发行前包与索引校验) | P2 | DONE | [开发资料](references/development-sources.md)与[发布检查](SKILL.md) |

首批建议 01、05、06、12、14 并行，07、08、15 可独立准备。01 至 04 共享 [lint.mjs](scripts/lint.mjs) 和 [test-lint.mjs](scripts/test-lint.mjs)，按顺序集成，反例可先独立准备。认领时写明任务号、负责人和工作分支，交回时附提交、验证命令、结果及未验项。由集成者统一回写本表与公共入口。

状态口径：`DONE` 指本轮可交付的检查或文档已完成；各节末尾列出的 `NOT_VERIFIED` 是未实跑范围，不计入完成线，后续按需另起实机验证。

### DPD-01 客户端工厂识别

- 实际构建产物使用 `const module = { exports: {} }`，检查器报缺少构造。合成工厂只切换 `var` 与 `const`，退出码从 0 变为 1。保留 `var`，只将 `return module.exports;` 改为注释，当前仍报 footer 通过。
- 以自测的 `VALID_ARTIFACT` 为起点。合法的常规、压缩及 `const` 工厂均应通过。裸 ESM、明确缺少构造或返回值的样本应失败，注释和字符串不能充当实现。复杂包装无法确认时标 `NOT_VERIFIED`。复核实际构建产物，保留其他规则的结果。
- 完成：契约判定改为先抹掉注释与字符串内容再匹配，接受 `var`/`let`/`const` 与工厂形参注入两种构造；引用形式工厂转 `NOT_VERIFIED`。新增五个正反例，自测 75 项通过；SuitAgent、证据取景台、星标三个真实工件的 banner/footer 结果不变。

### DPD-02 Host 入口解析

- 在 `exports["."]` 中依次写 `import` 和 `default`。只让后者指向已有文件，lint 报通过，Node ESM 选中的文件却不存在。交换两条路径后，lint 又误报失败。
- 用本地合成包对照 `import.meta.resolve` 和目标文件是否存在，覆盖键序交换、字符串入口及无匹配条件。检查实际选中的入口，不执行被审插件。未支持的条件组合留待人工核对。
- 完成：`exports["."]` 改为按对象键序取首个命中条件（`node`/`import`，`default` 恒命中），与 Node 的 `PACKAGE_TARGET_RESOLVE` 一致。`import` 指向缺失文件时 FAIL，键序交换后不再误报，只有 `require` 条件时转 `NOT_VERIFIED`。

### DPD-03 机器可读结果

- 开启 `--json` 后，清单截断或 `--client-source` 缺值均退出 1 且没有 JSON 行。纯 Host 样本终端显示两项 `NA`，JSON 中为零。现有自测只查 JSON，无法证明终端没有误报 `NA`。
- 保留 `__DSH_LINT_JSON__` 和现有字段，受控成功与失败各输出一条可解析结果。覆盖损坏清单、参数错误、纯 Host 和声明客户端却缺源码。比对退出码、终端与 JSON，区分不适用和缺证据，核对旧调用方仍可读。
- 完成：结果状态前置，CLI 参数错误、清单损坏与未捕获异常都输出一条带 `error` 的 JSON 并退出 1；`NA` 进 `notApplicable`，与 `NOT_VERIFIED` 分列。旧字段保持原名。

### DPD-04 补丁文件检查

- `dsh.bundle.patch` 为有序列表时，第二个文件存在与缺失都只得到同一条待人工核对提示。单文件中数字 `id` 与正确包名共存时，只报包名命中、不提 `id` 类型；期望改成「包名命中 + `id` 字段类型另报」，避免认领者把命中本身当缺陷。
- 按声明顺序逐文件核实路径和存在性，指出缺失文件。区分包名引用、行字段合法性与最终组合能否装载。保留单文件和合法多文件正例，复杂 YAML 无证据时不推断组合成功或失败。
- 完成：有序列表逐项核存在性，缺失项点名；单文件中数字 `id` 单独告警，包名命中结论不变。列表的组合顺序仍标 `NOT_VERIFIED`，不推断最终装载。

### DPD-05 原生页面回归

- 指南要求工作区唯一，但所引适配器中有取首个匹配页的实现。先核调用方是否已经消除歧义。另有驱动能从已解析脚本核对实际载入，适用于错过首屏网络响应的场景。
- 离线用合成目标清单区分欢迎页与工作区共存、重复工作区、监听归属不符。歧义时不派发输入。用正常、旧版、重复模块验证载入判断。
- 实机前确认驱动入口、隔离实例归属与预期工件摘要。保留首轮失败，按需记录启动、操作、重启和退出耗时。页面通过与异常退出分别记账，未实跑的桌面操作标 `NOT_VERIFIED`。Skill 维护通用选路与取证方法，驱动修复和具体超时排查留给对应项目。
- 完成：CDP 指南补目标选择合同（唯一性、`/devtools/page/<id>` 路径、loopback 与 PID 归属）、离线合成目标清单的四类复演场景，以及错过首屏网络响应时的「已解析脚本」匹配路径。适配器 `native-page.mjs` 的 `.find()` 缺陷登记在案，修复归证据取景台项目。离线复演与实机执行 `NOT_VERIFIED`。

### DPD-06 安装和升级验证

- 0.7.1 已更正 Desktop 自带启动器与通用 CLI 的适用范围。接续时核对实际加载的 Skill 快照、目标宿主、安装入口与插件产物，指出哪一层仍在使用旧版本。
- 先让无旧上下文的 Agent 分别处理首次装载、同一隔离档案升级、候选写入后旧版回读三种请求。实跑前固定新旧包版本、摘要及一份合成记录。核对每阶段载入的字节和持久数据，已知不支持降级时写明恢复条件。仅在真实隔离环境跑过的步骤可记为宿主通过。保持日常实例与配置不动。
- 完成：隔离装载指南新增「安装与升级验证」一节，按入口、profile 目录、实际装载三层分别写固定项与断言，覆盖首次装载、同档案升级、旧版回读三种请求，并写明降级恢复条件与日常实例零接触。三类请求的隔离环境实跑 `NOT_VERIFIED`。

### DPD-07 回归用例的区分能力

- 真实复审发现两种筛选条件恰好产生相同结果，错接后测试仍绿。把这一经验提炼成一条通用检查，保留审查指南的简短形式。
- 只改一条合成记录，让两个条件返回不同对象。故意错接时用例应失败，正确实现通过。另核同样内容、不同运行编号的旧回执不能证明本轮成功。用报告模板记录候选、运行编号、输入和关键断言。
- 完成：审查指南加「用例要能区分语义」，报告模板补运行编号与输入摘要字段。合成复演（本轮 `/tmp` 临时脚本，未留仓）：两条件筛出同一集合时错接不被发现（假绿），换成一条差异记录后错接被抓；旧回执不得代替本轮。

### DPD-08 现有插件接手路径

- 仓库正把开发上下文移到插件根目录，各插件的任务路径并不统一。现有 Skill 只提示把结果写回所属任务源。建议让接手者从项目规则和插件入口定位现行任务、既有设计及验收脚本，再决定本轮改动。
- 用根目录任务表、嵌套任务表和没有本地入口的三个样本做无旧上下文复演。接手者应能找到实际规则和完整任务卡，区分当前任务与历史记录。未启用文档体系的项目不补建空文件。项目目录清单和业务约束仍由项目维护。
- 完成：开发入口第 1 步写明「先找现行任务、既有设计与验收脚本，再决定改动」，并说明任务路径不统一、不补建空文件。三样本的无旧上下文复演尚未执行，`NOT_VERIFIED`。

### DPD-09 Host↔Client 传输合同

- 认证桥一类的失败集中在边界：请求与响应 envelope 不稳定、流读取没有上限、状态码未映射、超时或中断后 reader 与 timer 未释放。现有文档只有「有界超时」一句，接手者仍要自己拼合同。
- 在 Host 要领补一份可照抄的传输合同：请求标识与响应 envelope、分块读取上限、400/408/413/415 的映射、abort 与超时后的资源清理，并保留业务错误与传输错误的分界。
- 验收：mock transport 断言上述状态码、超时、中断与资源释放，每项先有一个会失败的反例。真实宿主只验一条代表性请求，其余按实际接缝记 `NA` 或 `NOT_VERIFIED`。
- 完成：Host 要领新增「Host↔Client 传输合同（exact Fetch 路由）」，逐条给出载体、请求体、状态码、envelope、错误分界、域层上限与 release 链，均引用 `dsh-contract-copilot/src/host-api.ts` 行号。`408`/`413` 与分块读取上限仓内无实证，已标 `NOT_VERIFIED`。

### DPD-10 失败终态与证据溯源

- 失败 run 常只剩一句汇总，原始错误码、方法版本与输入无法对账；证据只记显示路径，符号链接与实际落点不一致时难以复现，截图、产物与隔离边界可能说的不是同一轮。
- 在审查指南加「失败终态可对账」：保留原始错误码、可用时的方法版本与输入摘要、首个驱动链失败。报告模板补 realpath、符号链接关系、mtime 与隔离目录 containment。
- 验收：用 `dsh-plugins` 既有复审记录里的 BLOCK 样本复检（具体提交见本节末的证据索引），能指出文本、产物与隔离边界之间的矛盾；缺字段标 `NOT_VERIFIED`，不补写推测值。
- 完成：审查指南加「失败终态可对账」，报告模板补 realpath、符号链接关系、mtime、隔离 containment 与失败 run 字段，并加证据一致性门。仓内未找到字面 BLOCK 样本，改以 `pitfalls-log` 的证据纪律行与 `MP-031-interaction-ranking.md` 的物理约束用例为参照。

### DPD-11 手工内联构建

- 共享 kit 被手工内联进插件工件时，lint 只核工厂形态与 bare require，未核导入符号是否全部进入闭包，也不核两次构建是否一致。
- 在开发入口第 3 步补规则：剥离 `import`/`export`、校验所有导入符号在产物闭包内、连续两次构建字节一致；无法静态确认时标 `NOT_VERIFIED`。
- 验收：缺一个符号的夹具必须失败，完整夹具两次构建哈希相同；对实际产物复核，保留其他规则的结果。
- 完成：开发入口第 3 步补内联构建规则。合成复演（本轮 `/tmp` 临时脚本，未留仓）：缺 `beta` 定义的产物被识别，同一输入两次构建字节一致。真实构建链（SuitAgent `build-client.mjs`）未在本轮重跑，`NOT_VERIFIED`。

### DPD-12 权威源与镜像方向

- 移植指南把 `reference/flopi-candidate/` 写成普遍的源码定位规则，那是特定仓库布局；缺该路径时现行写法没有后备查找入口。Contract Copilot 以本仓为权威、独立仓为单向镜像，且明确排除在 Hermes 漂移同步之外，两种同步方向不能混为一谈。
- 改为「先判定权威源、镜像与同步方向，再按项目任务源找源码」，把该路径降为示例；同步方向与漂移检测分开记录。
- 验收：三组无旧上下文样例（单向镜像、语义平移、缺该路径）均能选对权威源，且不触发同步副作用。
- 完成：移植语义 §1 改为「先判定权威源、镜像与同步方向」，`reference/flopi-candidate/` 降为布局示例，并区分本仓权威、subtree 单向镜像与 Hermes 漂移同步三种情形。三组样例复演 `NOT_VERIFIED`。

### DPD-13 修复矩阵与守卫范围

- 同族修复常只证明一条执行分支，回退证明的覆盖与空洞没有逐条列出；守卫查询范围小于副作用范围时，越界写入仍会放行。
- 在踩坑日志与审查指南各补一条：修复按执行分支列矩阵，回退证明记覆盖与空洞；守卫查询范围必须等于副作用范围，并对照受影响的无关对象。
- 验收：每条规则配一个旧实现会红的反例和一个修复后绿的正例；矩阵缺分支时检查报 `NOT_VERIFIED`。
- 完成：踩坑日志加「同族修复只证一条分支」一行（分支 × 用例 × 回退结果矩阵），审查指南加「守卫范围等于副作用范围」。两处均为既有实证的归纳，未新增运行证据。

### DPD-14 调度能力快照更正

- 官方能力目录第 3 项仍写「六种时序选择器」与「到期投递进原会话」。本机 `0.2.2-rc.5` 的 `dsh-schedule` 已列七种 `timing.kind`（多出 `rrule`）与三种目标（复用已有会话、首次投递创建后复用、每次新建）；投递回执只证明指令进入收件箱，执行结果另看接收会话。
- 保留旧版时点，在当前快照补齐目标种类、Session 创建提供方、重复投递与回执边界，并核 `newSessionIntervalSeconds`、`schedule_conflict` 等实际配置名。
- 验收：逐条对照安装实物与同版本文档；无运行证据的组合标 `NOT_VERIFIED`，不把文档描述当作已验收行为。
- 完成：官方能力目录 #3 保留旧版时点，另起 0.2.2-rc.5 快照条目，写明七种 `timing.kind`、三种投递目标、`newSessionIntervalSeconds`、`schedule_conflict` 与「回执只证收件箱、投递至少一次」；`harness-facts-022rc5.md` 的调度行同步。调度行为未做运行验证。

### DPD-15 发行前包与索引校验

- 多个社区样本（如 DSH Market、DSH Docs）把构建与包内容检查接进 `prepack`，现有 Skill 要求核包内容，却没给发行前的最小检查序；官方索引对图标与 `engines.dsh` 也有约束。
- 补一条发行检查序：在干净目录安装待发包、核外部运行时可用性、核 `engines.dsh` 为合法 SemVer 范围。图标按目标版本核：可选；内联仅 base64 SVG/PNG/JPEG/WebP，解码后不超过 32 KiB，其余须 HTTPS 或索引同源。
- 验收：对合成包跑检查，缺字段与超限图标分别被拒，合法包通过；不把图标、截图或 README 说成强制字段，具体脚本仍按各仓实际入口。
- 完成：开发资料新增「发行前最小检查序」，覆盖干净目录装包、外部运行时、`engines.dsh` 与图标约束；SKILL.md 审查与交付补一条对应入口。图标与 `engines` 的校验逻辑取自 `dsh-plugin-market-index/lib/index.js`，合成包检查未实跑。

### 评估依据与复验

- 本次仅登记任务。基准为 `legal-skills` 的 `origin/main` 提交 `c28d303190f79a672d394f5c79f2267025d724e9`。本轮工作树 `docs/dsh-plugin-dev/iteration-tasks` 由 Codex 维护至任务交接，稀疏检出本技能与只读的 `skills/git-workflow`、`.githooks`。共享入口核读为 0.7.0，源码 0.7.1 的本机采用沿既有安装待办跟踪。
- 01 至 04 的现状由 Node 24.14.0 定向 CLI 样本核对。在 Skill 根用 `node scripts/lint.mjs <合成插件目录> --json` 复现，修订后跑 `node scripts/test-lint.mjs`。原生与业务侧依据为已有记录和源码，本轮未启动 Desktop 或模型。已核任务索引及引用，独立接手复演能识别首批三项和对应反例。
- 有项目权限时可查 `dsh-plugins` 的 `fab98e94`。01 对应 `plugins/dsh-suitagent/TASKS.md` 的 045 与 059。05、06 参考 `scripts/fixtures/suitagent-native-parity/` 中的 README、`client-artifact.mjs` 及 `plugins/dsh-evidence-capture/scripts/native-page.mjs`。07 参考筛选复审记录和 `scripts/verify-media-pipeline-web.py`。08 参考项目任务 DSH-027。公开指南和自测用通用场景及合成数据。
- 09 至 13 来自 2026-12-13 的第二轮只读复核：SuitAgent 的认证桥与证据记录、Contract Copilot 的接入说明与验收记录、本机 `0.2.2-rc.5` 安装实物，以及本机 lint 的合成反例。均未启动 Desktop 或模型；条目按「已见证据 + 可复演验收」写，具体行号以各插件任务源为准。
- 09、10、13 的证据仓为 `dsh-plugins`：认证桥与证据字段见 SuitAgent 近期任务与审查记录，BLOCK 复检样本取该仓既有复审记录；12 的权威源与镜像方向见 `docs/CONTRACT-COPILOT.md` 与 `docs/UPSTREAM-SYNC.md`。
- 14、15 的事实直接取自本机 `app.asar`：`dsh-schedule/README.zh.md` 的时序与目标章节、`dsh-plugin-market-index/lib/index.js` 的图标与 `engines` 校验。`app.asar` 的 SHA-256 与既有快照一致。

## 2026-12-12 Desktop 插件安装入口更正

- 范围：`dsh-plugin-dev` 的踩坑日志、隔离装载文档、0.2.2-rc.5 安装观察及源码版 README 索引。基线 `246f380e420e8a8346f4a15fd41f69e6d48d12c9`，单 writer 稀疏候选。
- 来源：dsh-plugins 日常 Desktop 采用时，Desktop 自带 CLI 启动器的 `plugin --profile desktop install` 在 0.2.2-rc.5 实际成功，与本技能「CLI 禁管 desktop profile」的说明相反。
- [x] 读应用包源码：`manageDesktopProfile` 仅由 `dsh-desktop-host/lib/cli.js` 传入；`plugin` 子命令按该标志放行，启动 profile 的入口无条件拒绝。
- [x] 实测通用 CLI 的拒绝报错；Desktop 启动器的放行与安装证据取自 dsh-plugins 的 SuitAgent 日常采用（`plugins/dsh-suitagent/TASKS.md` 的 035V）。
- [x] 更正两处过时说明并补启动器配方；把 atomic-write 锁错误改记为沙箱写权限被拒，保留官方内嵌 pnpm 直装作为备选。
- [x] 验证命令与结果：`node skills/dsh-plugin-dev/scripts/test-lint.mjs` 60 项断言通过；`python3 skills/skill-lint/scripts/security_scan.py audit --candidate-root skills/dsh-plugin-dev` 报告 total 0；`python3 skills/skill-lint/scripts/harness_failure_audit.py audit --candidate-root skills/dsh-plugin-dev` 返回 PASS（hard 0）。后两项对修改前基线结果相同；技能目录内改动的六个文件共 24 个相对链接在稀疏检出中可达，根 README 的 25 个链接目标在完整分支对象中存在。
- [x] 独立审查（只读，另一 Agent）核对源码陈述与通用入口的拒绝报错，两轮共提出五项修改，均已落实：README 最近更新表行序、`why` 无成功证据、全局 `dsh` 未实测、静态审查缺复跑命令、`runDesktopCli` 的源码位置。复核时另按建议收窄链接统计口径，并标明 GUI 安装路径与安装成功证据的出处。
- [ ] 发布与安装另行跟踪。

## 2026-12-09 插件迭代复盘与开发流程升级

- 范围：`dsh-plugin-dev` 及源码版 README 索引。基线 `274243264538802ddc96d858a6ab24f434807af2`，继续采用 12-08 的原生就绪和退出修订，单 writer 稀疏候选。完成线为可复用指引、机械回归、独立复演和本地提交。
- [x] 回看 SuitAgent 模块化与 Contract Copilot 迭代。以双基线原生回执和共享阅读组件的两侧验收为依据，记录可复用做法。
- [x] 核官方安装实物、同名标签的开发说明、内嵌官方插件及五个社区样本；安装包和公开标签分别绑定出处。
- [x] 把 CDP 回归选路、最小业务证据和真实产物检查接到 Skill 入口。独立前向复演区分固定 PDF 流程、原生文件选择器和 Host-only 改动。修正欢迎页与工作区的目标筛选、应答未知时的退出判定及生产界限措辞。
- [x] Node 24.14.0 下 lint 自测 59 项通过；skill-lint 安全与 Harness 静态审查通过，37 个本地 Markdown 链接可达。定向只读检查了 SuitAgent 的 `lib/client.mjs` 和合同客户端源码，两者均无机械 FAIL，宿主相关条目保留 `NOT_VERIFIED`。
- [x] 将迭代与审查参考缩为五条通用规则，核对正文、入口链接与 Harness 静态审查结果。
- [x] 合并预检复核符号链接布局，新增夹具分别覆盖默认和显式源码扫描。60 项自测及独立复审通过。
- 原生结果引用对应插件的历史或在途候选回执。本轮验证 Skill 的决策和检查器。生产实例、真实客户材料与模型流程不作为此次验证输入。
- 本地入口采用以固定提交快照和独立 `SOURCE.json` 记录。远端发布另行跟踪。

## 2026-12-08 官方 0.2.2-rc.5 登录页和退出检查

- [x] 原生复现登录页与预载工作区同时存在。官方「稍后」仅对当次进程生效，沿用测试 profile 重启仍会出现登录页。
- [x] 修订入口和可见工作区判据。在关模型合成回归中使用官方可见的「稍后」，正常退出先走已核 PID 的应用退出路径。
- [x] SuitAgent 同批两案、两个基线均跑通传票入库与重启回原页。四次均无需人工登录、退出码为 0，未复现渲染器被终止和 GPU 退出码 15。
- [x] 回写用户确认的验收分工：可重复原生页面操作用 CDP 脚本，系统和整窗体验用可定位的 Computer Use，接口层与页面层分别结算。
- [x] 47 项自测及安全、Harness 静态审查通过。独立 Agent 在无旧上下文的只读复演中正确选择 CDP 操作合成 PDF 和确认流程，把系统文件选择器交给可定位的 Computer Use，并在无法区分同名实例时保留未验证。
- [x] 补充可执行回归顺序、项目驱动入口、业务落盘断言和分段耗时。新增 macOS 默认工作区核对与失败阶段回执说明。
- [x] 官方内嵌 CLI 探针在合成目录创建默认工作区并返回同一路径，退出码 0。该证明覆盖工作区配置，原生组合冷启动仍有页面就绪超时。当前文档通过 47 项自测和安全、Harness 静态审查。
- [ ] 发布与安装另行跟踪。

## 2026-10-31 官方 rc.5 并行 Desktop 验收法回写

- [x] 核对既有并行实例配方：`--user-data-dir` 可与生产实例并存，但旧文缺少同 bundle 多进程下的实例定位与授权凭据边界。
- [x] 回写官方 `0.2.1-rc.5` 实测：独立 `DSH_HOME` + 独立 userData；原生 CUA 不用于同 bundle 多实例选择，改用测试实例独占 loopback DevTools 目标；只关闭本任务 PID 并等待 Host/端口消失。
- [x] 明确生产凭据默认零接触；用户明确授权免登录时才做最小账号/API/provider 快照，保留隔离 browser-session，不输出明文或写生产配置。
- [x] 登记 rc.5 `dsh-app://` shell 转发停滞的判别边界：先区分官方代理层与插件 fetch route，插件侧只做有界超时，不宣称修复上游。
- [x] 验证：skill-lint security/harness 静态审查均 PASS，`test-lint.mjs` 47 项自测 PASS；通用 quick_validate 不兼容本仓既有发布 frontmatter（author/homepage/version），该失败与本次候选无关，版本与 CHANGELOG 已人工对齐。
- [x] 独审返修：授权复用明确为“解析点名记录/引用/env 键后写等值快照，不整文件搬运”；DevTools 端口启动后用 lsof 复核 loopback 监听，并说明本机进程可达、验收后关闭。README 技能表版本按发布流程另行同步，不在本候选强行半更新。

## 2026-10-16 locale 展开与覆盖审计

- [x] 固定 main 201e31015d948c288d88a9945581197493bd5d9e 重现嵌套展开假 PASS 和浅覆盖假 FAIL。
- [x] 嵌套展开、重复键、属性重叠展开转 NOT_VERIFIED；保留不相交顶层展开。
- [x] Node 24.19.0 完整 CLI 自测 47 项通过，原基线对新增反例失败；原 41 项也独立通过。
- [ ] 精确候选独立审查与 CI；仅 Draft PR，不合并、不部署。

负责人：dot 限界审计修复；原解析器修复 PR #302 作者 cat-xierluo。

边界：静态近似解析仍不是一般 JavaScript AST/执行器；本次不宣称支持全部对象覆盖语义。宿主真实安装和 UI 不属此静态规则验收。
