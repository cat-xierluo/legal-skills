# Desktop 装载与隔离实验

出处：dsh-plugins 仓 DSH-002 与五次装载实验（docs/evidence/dsh-{env,002-gui-experiment,pilot-load,bizlink-load,consumer-selftest,slice3-load}-20260929）。

## 版本锚定（一切的前提）

- 本机安装的桌面 App 内嵌全部 `@deepseek-ai/dsh*` 运行时（`/Applications/DSH Desktop.app/Contents/Resources/app/node_modules/`）——**内嵌版本才是真实契约**（当前核查 2.0.17 → 0.2.0-rc.2；npm channel 与线上 alpha 独立记录，见当前事实快照）。
- 研究所依据的源码 tag 必须与内嵌版一致；错位研究（如按 0.2.0-rc.1）的接口结论必须按实物重核。
- 桌面仓库（anywhere-labs/deepseek-harness-desktop）release = 外壳版本线（2.0.x），与内嵌运行时是两条版本线。

## 装载路径（profile 工作区）

- DSH home 默认 `~/.dsh`；profile 在 `~/.dsh/profiles/<名>/`：package.json（`dsh.profile.bundles` 数组 + dependencies）+ cordis.yml（空表）+ cordis.patch.yml（配置覆盖）+ pnpm-workspace.yaml。
- **GUI profile 必须直接包含 `@deepseek-ai/dsh-web-app`**（dsh-base 之后）——缺了 selectableProfile 直接拒绝启动（error: "must directly include dsh-base before dsh-web-app"）；headless/CLI profile 无此要求。
- **官方 bundle 从安装锚点解析**（桌面打包 node_modules）——profile 里**不需要**物化 @deepseek-ai 依赖；本地插件用 `link:` 依赖 + `node_modules/<scope>/` 符号链接即完成"零物化装载"（无网络拉包）。
- 组合层序：profile bundles → profile cordis.patch.yml → home 级 cordis.patch.yml → `--patch`。
- 桌面专属 flags：`--dsh-desktop-workspace=<路径>`、`--dsh-desktop-safe-mode`（一次性隔离环境）、`--dsh-desktop-recovery`；启动器 flags：`--profile`、`--patch`。

## 当前实验顺序

1. 固定候选、实际 Desktop/runtime、测试 profile、合成数据、独立端口、唯一实例 owner；先读项目的实验约束。
2. 优先同时隔离 `DSH_HOME` 与 `--user-data-dir`，采用下方已记录的并行实例路线。不要复制生产 sessions、settings 或凭据作为种子。
3. 需要 GUI 时提前告知窗口归属，在本实例完成设置流程；自动预置向导状态只使用已核当前 schema、版本和路径哈希，不照抄旧例的版本/日期。
4. 核真实候选代码/工件已加载，再验证实际服务或交互；Web 与 Desktop 两条装配链分别签。错误日志只截必要片段并脱敏。
5. 测试后关闭本任务实例，确认自己持有的 PID、端口与资源已释放。SIGTERM 超时先保留诊断；若确需强制退出，只针对经身份核对的本任务隔离 PID，不能按进程名批量终止或波及生产。

下方 2026-10-11 经验基于当时 2.0.15/0.1.7 的实测。本次 0.2.0 升级只静态核对与真实库消费者，未重新跑 GUI 并行实例，当前 GUI 行为保持 NOT_VERIFIED。

### 隔离盲点与坑（实测）

| 现象 | 根因 | 处置 |
|---|---|---|
| 实验后生产 profile 变了 | **profile-selection/profile-preferences 按共享 userData 存放**，`DSH_HOME` 隔离不了它；隔离 home 无 profile 时应用回退创建默认并改写选择 | 实验前后快照/恢复该文件（流程 1/6） |
| 每次启动重弹基础配置向导 | 向导完成态在 `userData/profile-setup/<homeHash>/state.json`；只有 `.pending` 就重弹 | 按完成态 schema 补种（7 字段按排序比较、profileHash 须与路径哈希一致、outcome=completed/skipped、version=2；解析器 profile-channel-admission） |
| `open -a` 恢复"没反应" | 单例锁把启动请求**转发给尚存活的实验实例**（ premature 恢复） | 退出验证与恢复命令**分步执行、逐门通过**——曾因此时序竞态二次 SIGTERM |
| renderer 偶发 boot failed | 30s 健康超时；两种形态（compatibility-chrome.html ERR_FAILED / Unknown client plugin），五次实验两现。**语义解码（2026-09-29 静态归因）：「Unknown client plugin」是显示伪影——插件列表为空时的占位文案，而主进程超时路径恰好构造空列表报告；当次路径含义为渲染器 30s 整体静默；占位文案不足以证明被测插件有错，也不足以排除插件导致的其他启动失败** | Host 侧不受影响；GUI 级验收（截图/交互）前需定位；三假设（资源竞态/首启路径/系统代理）与判别复跑方案见 dsh-plugins `docs/research/2026-09-29-renderer-static-diagnosis.md`；隔离 home 种子 cordis.patch.yml 只留本实验 insert 行（生产皮肤残留只警告但添噪）。**2026-10-11 内容工厂 W7 实证补充**：系统代理（scutil --proxy HTTPProxy:1082）瞬断时段该静默**稳定复现**（非偶发两现）——`--no-proxy-server` 不解除（静默在 Renderer boot health 上报层）；代理恢复后同 profile 正常。 **同日终轮补充（5 连败实测）**：坏窗口内 `--proxy-server='direct://'` 同样不解除；**单次 curl 经代理外网 200 不能预测窗口好坏**（窗口分钟级翻动，须直接试 boot）；坏窗口内挂死实例 **SIGTERM 可能无响应须 kill -9**；GUI 模式 stdout **不打印 token 行**（token:0 非故障信号）。处置=保留轮次、版本、日志和实际加载身份后有界复跑；这些相关性观察不构成“凡同文案必是代理”的诊断规则。另两条新增前置坑：共享 userData profile-selection 指向隔离 home 不存在的 profile 必进恢复模式（恢复助手「切换 Profile」UI 可切）；profile 级 cordis.patch.yml **只有注释行会被拒**（须顶层数组，`[]` 即合法） |
| 全屏截图取证 | 会截到用户无关私人窗口 | **不用全屏截图做宿主证据**；Host 半体以宿主日志为权威 |

## 并行测试实例（不影响正在使用的 DSH，2026-10-11 双实例共存实证）

**问题**：Desktop 调试每次都要 SIGTERM 生产实例（单例锁 + 共享 userData 的 profile-selection 循环），打断正在使用的 DSH。

**解法**：`--user-data-dir=<隔离目录>` 开完全并行的第二实例——独立单例锁/独立 profile-selection/独立向导态/独立 Cookies，与生产实例**同时运行互不干扰**（实测双 pid 共存：并行实例侧栏=内容工厂，生产实例侧栏=常驻任务/合同审查各自插件集）。

**下列为原版本复现实例**：字段含历史版本/日期。当前实验先核真实版本和 setup schema，再替换；不要直接复制为已完成向导的证据。

```bash
# 1) 隔离 userData 预置（自带 selection + 向导完成态）
UD=<隔离userData>; mkdir -p "$UD/profile-selection"
echo '{"version":2,"active":"<测试profile>"}' > "$UD/profile-selection/state.json"
PH=$(python3 -c "import hashlib;print(hashlib.sha256('<DSH_HOME>/profiles/<测试profile>'.encode()).hexdigest())")
mkdir -p "$UD/profile-setup/$PH"
cat > "$UD/profile-setup/$PH/state.json" <<J
{"version":2,"profileHash":"$PH","outcome":"skipped","desktopVersion":"2.0.15","dshVersion":"0.1.7-rc.2","setupRevision":1,"recordedAt":"2026-10-11T15:30:00.000Z"}
J
chmod 700 "$UD/profile-setup" && chmod 700 "$UD/profile-setup/$PH" && chmod 600 "$UD/profile-setup/$PH/state.json"
# 2) 并行启动（生产实例保持运行）
DSH_HOME=<隔离home> CONTENT_FACTORY_SCAN_ROOT=<夹具> \
  "/Applications/DSH Desktop.app/Contents/MacOS/DSH Desktop" --user-data-dir="$UD"
```

**权限坑（实测）**：向导完成态校验要求 **state.json 600 且其父目录链 700**（`state directory permissions must be 700`——只 chmod 文件不够）。

**注意**：① 并行实例窗口出现在用户桌面前台——用户可能误当生产实例操作（实测撞见 textarea 出现用户输入），测试完及时关闭并行实例或提前告知；② 生产实例全程零接触（无需 SIGTERM/无需改共享 userData——那是旧配方）；③ `--profile` 参数在 GUI 模式被忽略，profile 由该实例自己 userData 里的 selection 决定。

## 无 GUI 验证入口

`ELECTRON_RUN_AS_NODE=1 "<应用>" --expose-internals "<应用>/lib/desktop-cli.js" <dsh 参数>`（`DSH_HOME` 同样生效；`DSH_DESKTOP_DEFAULT_PROFILE` 注入默认 profile）——`--version` 冒烟、headless 任务等无窗口场景用它，绕开单例锁。

## 生产数据红线

不读 `~/.dsh/sessions`、`.credentials.yaml`、settings 文档、storages；状态比对只到 ls 级目录名元数据。关停生产实例前后向用户报备（授权流程）。

## 历史共享 userData 配方（非默认）

以下为旧 0.1.7 实验恢复记录；仅在独立 userData 路线不适用、且本次已明确授权操作具体生产实例时采用，不能因调试方便就停止生产。

1. **快照**：`~/.dsh` 顶层/profiles/sessions 目录列表 + 共享 userData 的 `profile-selection/state.json` 内容。
2. **退出生产**：`kill -TERM <pid>`（SIGTERM 触发内置关停协调器，干净退出的标准方式）→ **循环探测进程真正消失**（每次 sleep 3，最多 8 轮）→ 确认后才算退出。
3. **切 selection**：写 `~/Library/Application Support/DSH Desktop/profile-selection/state.json` 为实验 profile（version 2 格式）。
4. **隔离启动**：`DSH_HOME=<隔离目录> nohup "/Applications/DSH Desktop.app/Contents/MacOS/DSH Desktop" >> stderr.log 2>&1 &`——全新 home 自动自举默认 desktop profile 与模板凭据。
5. **验证**：宿主日志 `~/Library/Application Support/DSH Desktop/logs/host/dsh-<date>.log` grep 插件激活标记（`[<插件name>]`）；error log 查相关报错；依赖物化需网络时等待或观察 node_modules。
6. **分步退出**（同 2）→ **恢复 selection 原值** → `open -a "DSH Desktop"` 恢复生产 → 比对快照。
