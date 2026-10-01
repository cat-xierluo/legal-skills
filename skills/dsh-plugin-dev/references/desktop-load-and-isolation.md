# Desktop 官方部署、模型验证与隔离实验（DSH Desktop 2.0.15 / 0.1.7-rc.2 实测）

出处：dsh-plugins 仓 DSH-002 与五次装载实验（docs/evidence/dsh-{env,002-gui-experiment,pilot-load,bizlink-load,consumer-selftest,slice3-load}-20260929）。

## 版本锚定（一切的前提）

- 本机安装的桌面 App 内嵌全部 `@deepseek-ai/dsh*` 运行时（`/Applications/DSH Desktop.app/Contents/Resources/app/node_modules/`）——**内嵌版本才是真实契约**（2.0.15 → 0.1.7-rc.2 = npm `latest`；`next` 是预发布线，没有任何桌面版内嵌）。
- 研究所依据的源码 tag 必须与内嵌版一致；错位研究（如按 0.2.0-rc.1）的接口结论必须按实物重核。
- 桌面仓库（anywhere-labs/deepseek-harness-desktop）release = 外壳版本线（2.0.x），与运行时 0.1.x 是两条线。

## 装载路径（profile 工作区）

- DSH home 默认 `~/.dsh`；profile 在 `~/.dsh/profiles/<名>/`：package.json（`dsh.profile.bundles` 数组 + dependencies）+ cordis.yml（空表）+ cordis.patch.yml（配置覆盖）+ pnpm-workspace.yaml。
- **GUI profile 必须直接包含 `@deepseek-ai/dsh-web-app`**（dsh-base 之后）——缺了 selectableProfile 直接拒绝启动（error: "must directly include dsh-base before dsh-web-app"）；headless/CLI profile 无此要求。
- **官方 bundle 从安装锚点解析**（桌面打包 node_modules）——profile 里**不需要**物化 @deepseek-ai 依赖；本地插件用 `link:` 依赖 + `node_modules/<scope>/` 符号链接即完成"零物化装载"（无网络拉包）。
- 组合层序：profile bundles → profile cordis.patch.yml → home 级 cordis.patch.yml → `--patch`。
- 桌面专属 flags：`--dsh-desktop-workspace=<路径>`、`--dsh-desktop-safe-mode`（一次性隔离环境）、`--dsh-desktop-recovery`；启动器 flags：`--profile`、`--patch`。

## 官方后端部署优先流程（0.1.7-rc.2 源码核查）

先确认正在使用的 profile，而不是猜测其名为 desktop；显式 `--profile` 优先，Desktop 包装器还可采用 `DSH_DESKTOP_DEFAULT_PROFILE`。用户已经授权在正常 profile 安装和测试时继续执行，不重复要求重登录或创建隔离环境。新实验仍默认隔离。

1. **候选与部署**：核对版本、构建与依赖，先用官方 CLI 或正式 PluginManager Remote 安装。已有运行时可用 `ELECTRON_RUN_AS_NODE=1` 调用应用内 `lib/desktop-cli.js`，先执行 `--version` 验证消费者；不要假定 PATH Node 兼容。
2. **当前 Host 实读**：安装退出码只证明包/profile更新。用已有授权认证连接读取当前 catalog、bundle/plugin清单与插件只读业务结果，确认实际激活。部署成功、HMR应用和Host业务可用分别记录。
3. **按行为选择验证**：仅涉及Agent或模型工具行为时，在专用测试 Session 使用已有模型配置发起代表性任务，确认真实工具调用及回执，不只检查registry注册或手工调用definition.execute。不得改默认模型或复制凭据；此类行为缺证据标 `NOT_VERIFIED`；纯Host接口或GUI插件不强制请求模型，验证实际接口/界面，模型层标 `N/A`。
4. **前端最后验证**：后端通过后，打开当前Desktop插件入口，执行代表性交互，用CU检查界面状态和必要截图。Web浏览器通过不外推Desktop通过；不截无关窗口或用户材料。

官方命令是 `plugin --profile <name> <pnpm-args...>`，不是猜测的 `bundle install/update`：

```sh
# 使用已验证兼容的官方Desktop CLI消费者；参数传到pnpm
<official-desktop-cli> plugin --profile <authorized-profile> add <package-or-local-spec>
<official-desktop-cli> plugin --profile <authorized-profile> update <package>
<official-desktop-cli> plugin --profile <authorized-profile> install
```

本地包可采用 `link:<absolute-plugin-directory>`。新dependency声明 `dsh.bundle` 时共享operations把包加入profile bundle名单；普通依赖不等于插件。CLI分支不调用runProfile，不启动第二Host；失败时读有界错误，不隐式安装缺失的包管理器。源码：内嵌 `@deepseek-ai/dsh/lib/bin.js`、`lib/plugin-*.js`、应用 `lib/desktop-cli.js`，以及 `@deepseek-ai/dsh-plugin-manager/lib/types/operations.js`。

### HMR与更新边界

`@deepseek-ai/dsh-hmr/lib/index.js` 的 Service.init（安装版约340–376行）监测profile `package.json` 和profile/home patch文件；bundle名单变化后读取patch并调用 `reconcileProfilePatches`，且等待appReady。因此CLI没有**显式调用**Remote/HMR，不代表当前Host没有watch：新bundle可以经manifest watcher触发reconcile，实际结果仍要读取确认。

已存在包的安装/更新在PluginManager路径返回 `restart-required`；manifest名单相同也不会证明代码缓存已刷新。不要承诺所有更改热更新。需要重启时安排正常Desktop重启、保护在途Session，不启动第二生产Host争用目录。

正式可编程Remote为 `ctx.remote.pluginManager`（包export `./remote`）：`inspect`、`listBundles`、`listPlugins`、`installBundle`、`waitForInstall`、`cancelInstall`、启停与remove方法。安装返回的application可为 applied/restart-required/overridden/failed/cancelled，必须核对并实际读清单；requestId不提供跨重启自动重装承诺。approvedBuilds等权限只按明确授权提供。

Remote来源：`dsh-plugin-manager/lib/typert.remote-client.js`、`lib/index.js`，官方消费者 `dsh-client-ui-plugin-manager/lib/client.js`。存在Remote与官方UI消费者证明可编程合同，**不证明本次外部消费者已经安装成功**。AA bridge可用于其实际暴露的initialize/catalog/模型会话能力，不是PluginManager通用代理；不能猜HTTP路由、转用未公开方法或输出token来补通道。

### 专用模型 Session 与 AA bridge 的参数、副作用

AA bridge `createAndStart` 要求绝对且可读的 cwd，并显式提供 model、permission、agentPreset；缺参可在创建前返回 `INVALID_PARAMS`。获得创建accepted、或会话恢复idle，都不能证明模型轮成功，必须读到对应 `turn/end`、实际工具调用与结果；`FAILED/MISSING_CREDENTIAL` 表示这次选择的模型通道没有可用凭据，不证明其他已配置账户或通道不存在。

安装版 `NativeConfiguration.apply` 调用 controller.selectModel，后续saveSelection可能写入全局默认选择。即使看似选同provider/model，未包含effort的canonical ID也可能归一为默认effort并保存新条目；不能把显式模型选择当作会话局部无副作用操作。

安全消费者优先采用已核正式 `SessionController.create/prompt` 并沿用已有模型默认；或对已经创建的专用Session调用 bridge.startTurn，**不传selections**。使用createAndStart或显式改选前核对匹配版本的参数与默认写入路径，只有现有授权覆盖该变更才执行，不盲创建、不改默认模型来绕过凭据失败。若本轮产生误写，只按预先记录及逐字段精确确认的自有变更恢复，保留其他配置与凭据；没有准确对账条件时不要批量回写。

2026-10-01实物验证分别证明：缺参创建被明确拒绝；完整创建accepted后模型轮以MISSING_CREDENTIAL失败；显式模型选择确有全局默认写入副作用。上述首次失败边界已经核实；在该失败阶段模型工具循环为 `NOT_VERIFIED`，不把注册工具、idle或创建accepted写成模型验收通过。

### 后续账号通道的有限实测（2026-10-01）

用户随后明确实际使用已登录的DeepSeek账号通道。沿用同一专用测试Session的后续模型轮，完整快照包含真实 `skill` 读取与插件 `orchestrator_task_list` 调用；两项均done且isError=false，任务列表为空，对应turn.end.reason为completed。该证据只证明账号通道下本次两工具的只读模型循环通过，不代表全部插件工具、业务派发、项目PM或全系统通过；也不抹去前一API Key通道的MISSING_CREDENTIAL历史。

默认选择曾受显式selections写入影响，后续已对自有新增条目逐字段精确匹配并撤销、保留其他默认记录。不能宣称此流程从未写默认；新增生产消费者仍优先已有Session startTurn不传selections，或先核正式SessionController默认继承合同与实际副作用。

公开文档只沉淀通道区分、轮终态和有限验收边界；原始快照与恢复记录保留在实际测试项目证据，不公开个人profile、会话身份、账号材料或凭据位置。

| 证据层 | 可证明 | 不能替代 |
|---|---|---|
| CLI install/add/update | profile与依赖部署结果 | 当前Host加载、业务结果 |
| HMR/application + 当前清单 | 实际激活或需要重启 | 模型选择并调用工具 |
| Host业务实读 | 当前服务和工具合同可用 | 完整模型tool loop、GUI |
| 专用Session模型tool loop | 模型真实消费工具与回执 | Desktop入口交互 |
| Desktop CU交互 | 本次真实前端行为 | 未执行的业务分支 |

2026-10-01固定版本实测补充：在用户授权的正在使用profile上，官方RunAsNode CLI首装本地link插件退出0；同一当前Host随后正式catalog读到插件enabled，既有模型preset与默认配置保持，未重启、未启动第二Host；随后原生Desktop可见新插件已启用与新页面入口，任务页只读快照和空列表渲染通过，未创建业务。该证据支持“有profile HMR时新bundle首装可以在线激活”，不外推既有包更新或所有环境。PluginManager Remote installBundle仍只有源码合同，未在此轮实测安装。

其余CLI、Remote与watcher细节为固定版本静态事实。具体安装、模型和Desktop实测必须绑定本轮候选、目标profile与记录，适用层缺证据分别标未验证，不适用模态标N/A；本技能不保留个人profile名、私有Session或认证URL。

## 隔离实验标准流程（五次实测收敛）

仅当本轮选择Desktop隔离实验且需切换共享selection时使用以下历史流程；不要把关闭生产与切selection当作所有部署前置。

1. **快照**：`~/.dsh` 顶层/profiles/sessions 目录列表 + 共享 userData 的 `profile-selection/state.json` 内容。
2. **退出生产**：`kill -TERM <pid>`（SIGTERM 触发内置关停协调器，干净退出的标准方式）→ **循环探测进程真正消失**（每次 sleep 3，最多 8 轮）→ 确认后才算退出。
3. **切 selection**：写 `~/Library/Application Support/DSH Desktop/profile-selection/state.json` 为实验 profile（version 2 格式）。
4. **隔离启动**：`DSH_HOME=<隔离目录> nohup "/Applications/DSH Desktop.app/Contents/MacOS/DSH Desktop" >> stderr.log 2>&1 &`——全新 home 自动自举默认 desktop profile 与模板凭据。
5. **验证**：宿主日志 `~/Library/Application Support/DSH Desktop/logs/host/dsh-<date>.log` grep 插件激活标记（`[<插件name>]`）；error log 查相关报错；依赖物化需网络时等待或观察 node_modules。
6. **分步退出**（同 2）→ **恢复 selection 原值** → `open -a "DSH Desktop"` 恢复生产 → 比对快照。

### 隔离盲点与坑（实测）

| 现象 | 根因 | 处置 |
|---|---|---|
| 实验后生产 profile 变了 | **profile-selection/profile-preferences 按共享 userData 存放**，`DSH_HOME` 隔离不了它；隔离 home 无 profile 时应用回退创建默认并改写选择 | 实验前后快照/恢复该文件（流程 1/6） |
| 每次启动重弹基础配置向导 | 向导完成态在 `userData/profile-setup/<homeHash>/state.json`；只有 `.pending` 就重弹 | 按完成态 schema 补种（7 字段按排序比较、profileHash 须与路径哈希一致、outcome=completed/skipped、version=2；解析器 profile-channel-admission） |
| `open -a` 恢复"没反应" | 单例锁把启动请求**转发给尚存活的实验实例**（ premature 恢复） | 退出验证与恢复命令**分步执行、逐门通过**——曾因此时序竞态二次 SIGTERM |
| renderer 偶发 boot failed | 30s 健康超时；两种形态（compatibility-chrome.html ERR_FAILED / Unknown client plugin），五次实验两现。**语义解码（2026-09-29 静态归因）：「Unknown client plugin」是显示伪影——插件列表为空时的占位文案，而主进程超时路径恰好构造空列表报告；真实含义 = 渲染器 30s 整体静默（未到插件枚举），与被测插件无关** | Host 侧不受影响；GUI 级验收（截图/交互）前需定位；三假设（资源竞态/首启路径/系统代理）与判别复跑方案见 dsh-plugins `docs/research/2026-09-29-renderer-static-diagnosis.md`；隔离 home 种子 cordis.patch.yml 只留本实验 insert 行（生产皮肤残留只警告但添噪） |
| 全屏截图取证 | 会截到用户无关私人窗口 | **不用全屏截图做宿主证据**；Host 半体以宿主日志为权威 |

## 无 GUI 验证入口

`ELECTRON_RUN_AS_NODE=1 "<应用>" --expose-internals "<应用>/lib/desktop-cli.js" <dsh 参数>`（`DSH_HOME` 同样生效；`DSH_DESKTOP_DEFAULT_PROFILE` 注入默认 profile）——`--version` 冒烟、headless 任务等无窗口场景用它，绕开单例锁。

## 生产数据红线

不复制、输出或提交 `.credentials.yaml`、token及密码；不直接读取无关生产Session或批量遍历存储。已有明确安装/测试授权时使用正式服务访问本轮必要对象，不将全部生产读取一概禁止，也不以测试为由扩大权限。隔离状态比对只需目录元数据；关闭当前生产实例需保护在途工作并说明影响。
