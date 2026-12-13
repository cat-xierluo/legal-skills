# 原生 Desktop 页面回归：CDP 驱动（官方 0.2.2-rc.5 实测，2026-12-08）

固定步骤的原生页面回归优先用 CDP。证据取景台复用了合成浏览器的操作与断言脚本，在原生 Electron 页面通过 27 项检查。脚本可批量执行动作、等待状态并输出回执，减少逐步截图和点选。两种方式的速度尚未做对照测量。生产数据和并行实例的边界见[隔离装载](desktop-load-and-isolation.md)。

## 先选通道

| 要验证的东西 | 通道 | 结论记在哪一层 |
|---|---|---|
| Host 半体、RPC、落盘、工具调用 | 官方 CLI headless 或隔离 Host probe | 宿主日志 + 接口回执 |
| Web 渲染（外部浏览器连官方 Web） | 官方 Web + 浏览器驱动 | Web 层 |
| 原生 Desktop 插件页面的固定步骤 | **CDP（本文）** | 原生页面层 + 业务落盘 |
| 系统文件选择器、原生菜单、系统对话框、窗口焦点、整窗外观 | 能精确定位实例的 Computer Use 或人工 | 系统和窗口层 |

CDP 截图取证范围为 renderer。工具只能按同名应用匹配时，窗口层验收记 `NOT_VERIFIED`。

## 现成实物，先复用

- 通用适配器 `plugins/dsh-evidence-capture/scripts/native-page.mjs`：`connect({port})`、`click`/`fill`/`keyboard`/`setInputFiles`/`screenshot`/`fetch`、`waitForFunction`。
- 该适配器的目标选择取首个 `type === 'page'` 且 URL 等于 `dsh-app://app/` 的目标，仅核 WebSocket 的协议、主机与端口，未核 `/devtools/page/` 路径；同类同 URL 多目标时会静默取第一个（2026-12-13 只读核对 `connect()`）。按本文合同使用时，由调用方先完成目标唯一性与路径校验，再把端口交给适配器；适配器本身的修复归证据取景台项目。
- 启动器与业务驱动 `scripts/verify-suitagent-native-parity.py` 和 `scripts/fixtures/suitagent-native-parity/README.md`，入口已见 dsh-plugins `8fc1e611`，工作区隔离与退出阶段样例见 `23d39a66`。使用所选候选的 README 和 `--help`，同批双侧复跑需有两侧的完整 Git 对象。

各插件维护自己的业务样本与通过线。参考上述实物复用启动、就绪和清理步骤，按目标宿主确认支持的参数。

## 1. 隔离与归属（启动前）

- 四样都独立：`DSH_HOME`、`--user-data-dir`、进程 `HOME`、工作区。官方 macOS 0.2.2-rc.5 会独立解析系统「文稿」目录，用 profile 里的 `{'id':'workspace-controller','config':{'documentsDirectory':'<隔离目录>'}}` 指定，验收时核对实际落点。
- SuitAgent 的 profile 直接列 `dsh-base`、`dsh-web-app`、自有 bundle。项目驱动从 `git archive` 准备插件，使用最小启动环境，默认关闭模型和标题生成。其他组合按实际 Host 条目确认相关设置。
- 启动：`<应用>/Contents/MacOS/DeepSeek Harness --user-data-dir=<目录> --remote-debugging-port=<端口> --remote-debugging-address=127.0.0.1`。端口先 `bind('127.0.0.1', 0)` 取空闲值再释放；子进程 `start_new_session` 自成进程组。
- 每轮用 `lsof -nP -iTCP:<端口> -sTCP:LISTEN -Fn` 核监听只属于本次 PID 与 `127.0.0.1`。从同端口 `/json/list` 筛选页面，按下一节分辨欢迎页和工作区。连接前核 WebSocket 属于同一 loopback 与端口、路径为 `/devtools/page/…`。归属不清或多目标歧义时停止。
- 调试端口对本机所有进程可达，不是秘密边界。WebSocket 目标、启动 token 不写入公开证据；验收结束立即关掉实例并确认监听消失。
- 并行任务若共用启动资源，复用项目的锁与进程归属记录。发现上一轮残留先核对归属。生产实例保持运行。

## 2. 就绪门

0.2.2-rc.5 实测中，欢迎页 URL 是应用归档下 `renderer/welcome.html` 的 `file:` URL，工作区是 `dsh-app://app/`。两类 `page` 目标可同时出现。按各自 URL 独立筛选，每类出现多个目标时终止本轮并记录歧义。启动过程中暂时缺目标可继续有界等待，进入业务前须看到唯一可操作的工作区。

- 在官方 0.2.2-rc.5 的无凭据组合中，欢迎页提供「添加 API Key」→「稍后配置」。用可见入口进入，重启时再次判断。受测驱动区分工作区本就可见、经过欢迎页、欢迎页未完成、目标不唯一和等待超时。
- 核 `document.visibilityState`、入口可见和点击命中。已渲染的按钮可能被设置遮罩覆盖。遇到首启失败先记录进入路径与清理状态，再按项目已验证的条件复跑。
- 重载前订阅导航与网络事件，等待新文档加载，再检查控件，防止旧文档先满足断言。
- 目标选择合同：欢迎页与工作区按 URL 分开计数，同类出现多个目标即终止本轮，不派发任何输入；连接前核对 `webSocketDebuggerUrl` 是同一 loopback 与端口的 `ws:`，且路径为 `/devtools/page/<id>`。检测逻辑可在离线合成目标清单上复演四类场景——欢迎页与工作区共存、同类重复、监听归属不符、正常唯一；离线复演只证明选择逻辑，不证明真实实例。

## 3. 驱动页面

仓内示例以具备原生 `WebSocket` 的 Node 24 运行，驱动依赖和超时沿项目实际设置。

- **读取**：用 `Runtime.evaluate` 计算可见状态、边界和命中，检查 `exceptionDetails`，给协议请求和页面等待各自设上限。
- **点击**：`scrollIntoView` 后取元素中心，`document.elementFromPoint` 必须命中该元素或其子节点，再发 `Input.dispatchMouseEvent` 的 `mousePressed`/`mouseReleased`。元素禁用、`aria-disabled="true"`、尺寸为零或被遮罩时继续等。
- **输入框**：受控输入用原生 setter（`Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set`）再派发 `input` 和 `change`；或者聚焦后 `Input.insertText`。
- **键盘**：`Input.dispatchKeyEvent`。证据取景台按钮回放补齐 Enter 的 `text:'\r'` 和 `unmodifiedText:'\r'` 后观测到一次可信点击。需要证明真实输入时断言事件及效果，禁用 DOM 点击兜底。
- **文件**：用 `DOM.setFileInputFiles` 为真实 file input 设置合成文件。系统文件选择器单独验收。
- **截图**：`Page.captureScreenshot`，可带 `clip`。
- **下载**：在页面内 `fetch`（带 credentials），把字节转 base64 回传后落盘并算哈希。

## 4. 绑定实际加载的候选

- 固定应用字节、候选完整 OID、实际装载路径和夹具摘要。Host 核激活条目、入口身份和受测服务回执。
- 排查挂载、缓存、构建替换或版本推进时，对照 renderer 实际请求到的字节。重载前订阅 Network，从本轮 `Network.getResponseBody` 取得已捕获响应，从合并响应唯一识别目标模块后比对。只有磁盘包摘要时，明确记录其覆盖范围。
- 错过首屏网络响应时（如重启回读阶段）改走「已解析脚本」：`Debugger.enable` 后收集 `Debugger.scriptParsed` 中长度足够且 URL 属于应用来源的条目，用 `Debugger.getScriptSource` 取回源码，与安装目录中的工件字节做唯一匹配——恰好一个解析脚本包含完整工件且无重复。SuitAgent 的 `scripts/fixtures/suitagent-native-parity/client-artifact.mjs` 是这一路径的实物。

## 5. 业务断言与回执

- 断言落在业务结果上：台账文件前后 SHA-256、批次回执 JSON、原页摘要、未动案件保持不变。页面可见不等于落盘。
- 「确认前不写入」单独断言：确认归档、确认登记之前，台账哈希与目录内容不变。
- 关模型回归用 `Network.requestWillBeSent` 统计：外部主机请求为 0，模型类 POST 为 0。写明观测范围——只覆盖驱动的观察窗口和 renderer，Host 请求未插桩；宿主自建空白会话的 `/api/session/create` 单独计数。
- 受影响的恢复路径可复用合成反例。如在独立夹具复演损坏记录，核明确报错、重试策略与恢复原字节后的读回。
- 重启回读：同一 profile 再启动，回到同一任务、同一页，哈希一致。
- 回执分段：启动（尝试次数、进入路径、耗时）、页面门、业务步骤、重启回读、退出。首个失败保留页面可见文本、按钮清单和请求路径（`ui-failure.json`），复跑的时间另记。

## 6. 受控退出

1. 再核一次端口仍只由自有 PID 在 loopback 监听。
2. 在已实测支持的官方版本，取 `/json/version` 的同端口 browser 目标，请求 `Browser.close`。分别记录已发送、收到应答、应用进入清理等观察。发送后断线或超时只作阶段信息。
3. 退出码 0、受测主进程及 Host 消失、独占调试监听释放均核实后记录正常退出。超时按归属先收尾自有主进程，再处理其残留，强制清理单列异常。对整组抢先发 SIGTERM 曾触发 renderer 错误恢复。

## 出处

- dsh-plugins `plugins/dsh-evidence-capture/evidence/native-rc5-20261031/NOTES.md` 与 `native-keyboard-rc5-20261101/NOTES.md`，实测为官方 `0.2.1-rc.5`。SuitAgent 原生回放与工作区隔离实测为官方 `0.2.2-rc.5`。
- 2026-12-13 的适配器目标选择与 SuitAgent 监听归属断言、`client-artifact.mjs` 解析脚本匹配为只读核对，来源为 dsh-plugins 仓对应文件；离线合成目标清单复演与适配器修复未执行，标 `NOT_VERIFIED`。
- 协议参数查 [Chrome DevTools Protocol](https://chromedevtools.github.io/devtools-protocol/) 及目标运行时支持的协议版本。
