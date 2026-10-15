# 官方开发路径与实现样本

核查日期：2026-10-15；依据 `dsh-v0.2.0-rc.2`，完整 OID `639ed015397290b3745d163aafe02ffee4aa3f84`。安装产物与未验证项见[当前事实快照](harness-facts-020rc2.md)。

## 按任务查官方入口

| 任务 | 固定版本入口 | 关注点 |
|---|---|---|
| 第一个插件、配置、服务、事件与 HMR | [Cordis 教程][tutorial]、[插件入门][basic] | 形态、依赖等待、effect 所有权 |
| 组合包、profile、链接安装与分发 | [打包安装教程][publish] | manifest、层序、运行时依赖解析 |
| 浏览器模块与构建 | [Client Modules][modules]、[构建预设][build] | 两面、共享实例、factory 工件 |
| 页面与 slots | [client 规范][client-rules] | 组件与 ctx 分离、数据权威、扩展座位 |
| 真实行为验收 | [测试政策][testing]、[包级规范][package-rules] | Loader 真装配、dispose、可观察结果 |

官方仓的脚本、审批和目录治理只约束其仓库；第三方插件吸收运行合同与工程方法，不照搬整套内部流程。

## 形态与依赖

| 形态 | 入口/职责 | 注意 |
|---|---|---|
| function plugin | 命名导出 name/inject/Config/apply | 不混 default，避免 Loader 选中另一个对象后丢失 namespace 元数据 |
| object / service plugin | 默认导出对象或服务类，使用相应 apply/构造合同 | function 的命名导出规则不是禁止所有 default |
| Host-only | Node 服务、工具、存储或事件贡献 | 不制造空 client 半体 |
| Host＋client | Host 入口与 `exports["./client"]`、`dsh.client` | 业务事实在 Host，client 通过正式服务/Remote 与 slots 呈现 |
| 静态共享库 / 组合包 | 普通代码依赖 / 配置层装配 | 无运行贡献的库不需 bundle；组合包可装配别的包与子路径入口 |

代码 `inject` 是服务键；`dsh.client.inject` 是包依赖边；`dsh.client.external` 是模块请求。缺必需服务时等待，依赖撤回时卸载，恢复后重新装配。可选能力用 `ctx.get(name)` 或 scoped `ctx.inject(...)`，属性可选链挡不住 Cordis Proxy 的读取异常。

Host 需要共享实例的 DSH 包按官方规则同时声明 peer 与 dev；独立第三方依赖、无状态库按实际需要置入 dependencies。peer 范围不等于兼容已证，链接解析还受物理包位置影响。Client external 取当前平台基线＋明确模块请求，其他依赖按构建合同内联；INLINE_SAFE、Schemastery/Cosmokit 和生成 `/remote` 有各自规则。[打包教程][publish]、[构建预设][build]是依据。

功能插件之间通过注入服务和 slots 协作；ui-primitives/dockkit 是合法窄静态共享 owner，其供给链已核。不要将官方 monorepo 内部源码路径当成对外发布 API，第三方构建须自包含。

## schema 与业务写入

| 消费位置 | 优先参考的官方范式 | 不能省略的验证 |
|---|---|---|
| Config / settings | Schemastery，live 字段声明 `.volatile()` | 同步校验、默认值、表单元数据、序列化与脱敏 |
| projection / wire | 官方消费者采用 Zod；明确 stateVersion 与 wire | 重放、恢复、传输形状、非法输入 |
| 模型工具 | defineTool / 运行时支持的 JSON Schema | 参数、output/render、无损 JSON、领域失败与所属会话 |
| storageDomain | 满足持久读边界的 schema | open 的 parse 不代表 put/update 自动校验；写入口另做领域校验 |

窄接口允许的 `{parse()}` 不等于通用 schema 替代品；不要伪装 vendor 方言绕过 Config 合同。通过实际 executor/写入口验证 owner、revision/CAS、取消和失败；直接调用工具内部 execute 不能代替官方输出校验。AbortSignal 不保证回滚已开始的持久写，也不替代并发守卫。

## 五个官方实现样本

| 样本 | 固定源码锚点 | 可复用规范 |
|---|---|---|
| tool-todo | [实现][todo]：123–134、192–199 | 事件为权威，投影重建；写入调用者所属 Session，无 owner 明确拒绝 |
| schedule | [领域服务][schedule]：100–105、140–148、289–370 | 工具与 Remote 共用业务规则；停止接收、等待写链、再关闭域 |
| ui-schedule | [client][ui-schedule]：88–100、123–130、168–184、231–244 | 一份 Host catalog 支撑多个视图；通知后重读；写后不复用写前请求 |
| ui-theme | [client][theme]：190–195、421–478 | Host 保存偏好；功能贡献 settings UI，订阅与样式跟随生命周期 |
| settings-controller | [Remote owner][controller]：69–74、193–221 | 脱敏读取、expectedRevision、错误分类、缺 provider 的可操作诊断 |

[locale 样本][locale]使用中文键集合、`keyof typeof zh` 和英文 `Record<Key,string>`，跨文件词典展开也是合法形式。正文、aria、loading/error/empty 一起验收。界面可变事实通过官方 hook/store/注入回调进入组件，不另造业务真值。

`ctx.on`、`ctx.plugin`、工具注册等已经自带 effect。额外 timer、watcher、连接要显式获取/释放。异步 disposer 可并发；有先后依赖的关闭操作放在一个 disposer 中逐步 await，见[生命周期教程][lifecycle]。

## 分发与真实验收

组合包贡献配置层，profile 描述可启动组合；`dsh.bundle.patch` 支持字符串或有序文件数组。层序是 bundles→profile→home→命令行 patch；config 覆盖不是深度合并。检查实际 pack 的 patch、入口、client 和资源；不要只检查开发目录。Git 安装有 prepare/安装构建的执行边界，预构建 npm 包或 tarball 是另一种交付方式。[官方教程][publish]

| 变化 | 证据 |
|---|---|
| Host/组合 | 隔离 profile 经真实 Loader，实际消费者与权威结果 |
| 工具/写入 | executor、owner、参数、冲突、取消与失败；检查真实存储 |
| 注册/生命周期 | dispose 后贡献消失、恢复不重复、邻居仍可用 |
| client | 实际第三方工件加载与代表性交互；Web/Desktop 各自取证 |
| 模型 | 仅针对受影响模型行为补实际调用，离线桩分开记录 |
| 分发/升级 | 实际包内容、安装方式、运行代码身份、卸载结算与重开 |

按插件形态选证据：无 UI 的服务不索要截图，无工具不制造工具调用；应做而缺失的记 NOT_VERIFIED，不用 NA 消掉缺口。官方样本或静态模块供给可用不代表本插件运行已证。

[tutorial]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/docs/cordis-tutorial/index.zh.md
[basic]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/docs/user/develop/basic/index.zh.md
[publish]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/docs/user/develop/basic/publish.zh.md
[modules]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/docs/subsystems/client-modules.zh.md
[build]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/tsdown.client.ts
[client-rules]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/AGENTS.md
[testing]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/docs/testing.zh.md
[package-rules]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/AGENTS.md
[todo]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/todo/tool-todo/src/index.ts
[schedule]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/schedule/schedule/src/index.ts
[ui-schedule]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/ui-schedule/src/client/index.ts
[theme]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/ui-theme/src/client/index.ts
[controller]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/api/settings-controller/src/index.ts
[locale]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/ui-schedule/src/client/locales.ts
[lifecycle]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/docs/cordis-tutorial/02-lifecycle-and-effects.zh.md
