# 官方 DeepSeek Harness 0.2.2-rc.5 安装观察

2026-12-09 只读核 macOS arm64 应用 `DeepSeek Harness.app`。下文路径均相对 `Contents/Resources/app.asar`；包名省略前缀 `dsh/node_modules/@deepseek-ai/`。换安装版本后重读实际文件，并按改动选验收通道。

| 事实 | 核对入口 |
|---|---|
| bundle `com.deepseek.dsh`，Desktop 和内嵌 `@deepseek-ai/dsh` 均为 `0.2.2-rc.5` | `Contents/Info.plist`、归档根 `package.json`、包 `dsh/package.json` |
| 应用 manifest 构建提交 `3f85d888b1297107937d9bd5b853f7e733e179a4`，`dshBuildDirty: false` | 归档根 `package.json`。公开 [同名发行标签](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.2.2-rc.5) 指向 `9c2670d3bce5275e0d1610272958121af87787bb`，记录为另一出处 |
| 受测归档 SHA-256 `6f019878f523428f452957dbaad601c6468051df4093eda8af751ec65226f88e` | 直接对 `app.asar` 取摘要，可与原生验收回执核对 |
| Node `24.21.0`、pnpm `11.28.5`、Python `3.12.14` | 归档外 `runtime/versions.json`、`runtime/primary-runtime/runtime.json` |
| Desktop 自带启动器 `Contents/Resources/runtime/cli/bin/dsh`（归档外）执行 `dsh-desktop-host/lib/cli.js` 并传入 `manageDesktopProfile: true`，其 `plugin --profile desktop` 可用；通用入口 `dsh/lib/bin.js` 不传，报 `managed exclusively by the Electron application`。启动 profile 的 `dsh --profile desktop` 不看该标志 | 通用入口 `dsh/lib/bin.js` 及其加载的 chunk（`parseDshArgs`、`rejectElectronProfile`、`runCli`）；`dsh-desktop-host/lib/cli.js` 的 `runDesktopCli`；包 manifest 的 `bin.dsh` 同指 `lib/bin.js`；`rg -a -n "manageDesktopProfile" app.asar`。2026-12-12：通用入口的拒绝为本机实测；Desktop 启动器的安装成功引用 dsh-plugins `plugins/dsh-suitagent/TASKS.md` 的 035V，未在此复跑 |

安装内容按需从 ASAR 读 manifest、`README.zh.md`、`lib` 和 locale。仓内 `scripts/verify-factory-official-fresh.py` 的 `asar_read` 提供只读示例。`app.asar.unpacked` 主要承载拆出的文件，`runtime/primary-runtime` 提供工具链。`lint.mjs --harness-root` 需要可信源码布局，安装归档单独用于实物核对。包 manifest 的 `types` 路径要查实际文件，宿主类型目录另见 `dsh-tool-cordis/lib/types/api-catalog.js`。

## 从旧快照迁移时先查

| 面 | 0.2.2-rc.5 安装实物 | 开发含义 |
|---|---|---|
| Host 能力 | `dsh-compaction-basic/lib/index.js:282`、`:323` 消费 `ctx.llm.stream`。`dsh-tool-cordis/lib/types/api-catalog.js` 可查 `registerModelDiscovery`、服务和事件类型 | 先看公开服务及实际组合，再决定是否需要自建 |
| 调度 | `dsh-schedule/lib/index.js:2091` 的服务直接注入 `agents`、`sessions`、`storageDomain`、`sessionPersistence`，`:2097` 声明历史留存与新会话间隔配置；安装包 `README.zh.md:60,64,72,281` 另列七种时序、三种目标及至少一次投递边界 | 旧快照里的六项注入与「只投递原会话」不是当前声明；目标与回执含义见[官方能力目录](official-capabilities.md) #3。工具及投递能力按目标组合进一步核对，**NOT_VERIFIED** |
| 工具 | `dsh-tools/lib/index.js:641` 的 `execute` 选择 executor。`lib/pipeline.js` 仍有 `snapshotToolValue` | 用真实 executor 验注册、校验及结果，接口测试要覆盖实际消费路径 |
| 持久域 | `dsh-storage-domain/lib/index.js:62`、`:73` 校验域和表名。`:381` 的 `open` 保留逐记录解析；`:399` 有显式 `invalidRecords: "backup-and-skip"` 分支，要求后端支持备份 | 默认读取损坏记录的拒绝与启用备份恢复的行为分别验。旧的 `lib/invariant.js` 路径未找到，当前护栏存在性 `NOT_VERIFIED` |
| 设置 | `dsh-settings/lib/index.js:413` 提供 `describe`，`:470` 提供 `update`，更新仍拒绝非 volatile 字段。`dsh-client-ui-settings/lib/client.js` 消费 `settings.describe` | 接入表单前用目标组合核 Config、表单与设置回读 |
| Slots、主题 | `dsh-cordis-client-runner/lib/client.js` 的静态 `CLIENT_SLOT_API` 有 116 条记录。`dsh-client-ui-renderer/lib/client.js` 有 `SlotCore`，`dsh-client-ui-theme/lib/styles/` 带样式 | 槽位、所有者和注册参数查目标包与当前组合。旧 `dsh-client-ui-slots`、`dsh-client-ui-primitives` 包名在该归档中未找到。旧优先级冲突与替换实测按旧版本引用 |
| Client 工件 | `dsh-client-ui-settings/lib/client.js:2` 使用压缩后的 `window.__ModuleLoader__.load`，含 `module`、`exports` 和返回值。manifest 有 `./client` 及模块级 `dsh.client.inject` | 按装载结构与实际模块依赖核对。需要服务的插件还要声明服务键；不能用固定空格或分号当格式契约 |

官方原生启动、欢迎页、默认工作区和退出的行为证据见 [CDP 指南](native-regression-cdp.md)。本页是安装字节的定向复核。未重跑旧快照的所有语义、动态注册检查或各平台回归。
