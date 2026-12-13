# 官方开发资料与插件样本

用于找实现先例或核目标版本。先确定宿主、安装对象与构建入口，再用官方契约、安装实物和实际消费者交叉核对。以下是 2026-12-09 的定向样本；安装实物见 [0.2.2-rc.5 快照](harness-facts-022rc5.md)。

## 官方资料

- 公开标签 `dsh-v0.2.2-rc.5` 的 [开发教程](https://github.com/deepseek-ai/deepseek-harness/tree/9c2670d3bce5275e0d1610272958121af87787bb/docs/user/develop)按初次插件、配置、工具、服务与事件组织。预查 `basic/config.zh.md`、`basic/tool.zh.md`、`framework/service.zh.md` 和 `framework/events.zh.md`，并按功能读该标签的包 README、`docs/subsystems/` 与 `apps/cli/reference/`。
- [打包和安装](https://github.com/deepseek-ai/deepseek-harness/blob/9c2670d3bce5275e0d1610272958121af87787bb/docs/user/develop/basic/publish.zh.md)区分 `dsh.bundle` 和 `dsh.profile`。bundle 的 patch 可以是有序文件列表；安装库和启用 bundle 有不同结果。Git 依赖的 `prepare` 需能独立构建，pnpm 的 `allowBuilds` 是执行该包安装代码的授权。发布可选择预构建的 npm 包或 tarball。核实际包内的入口、patch、client、依赖及资源。
- Client 优先核同版本模块表、构建配置与 `exports["./client"]`。把 Cordis 服务键与 `dsh.client.inject` 的模块 ID 对账；主题和 locale 查目标版本的公开导出与实际用法。旧的 [开发规范](dsh-plugin-development-standards.md)和 [0.2.0-rc.2 装载实证](harness-facts-020rc2.md)可作查证索引。

## 官方安装样本

下表来自 `app.asar` 的内嵌包 manifest、产物和对应 `README.zh.md`。内嵌子插件由组合挂载，独立对外发行的包仍按官方教程准备自己的 bundle 声明。

| 样本 | 查什么 |
|---|---|
| `dsh-compaction-basic` | Host 一次性流式模型调用；核其实际注入、终态、取消。 |
| `dsh-tool-todo`、`dsh-schedule` | 工具、存储、留存与统合显示；从 Host 和 `./client` 导出追到各自注册入口。 |
| `dsh-client-ui-settings`、`dsh-client-ui-theme` | 模块依赖、设置 Remote、主题服务。优先复用安装版可访问的导出。 |
| `dsh-client-ui-sidebar-documentpreview` | 官方右侧预览的文件和渲染分工；PDF 走字节读取，Word/PPT 可用 Host 本地转换。业务需要同版同页、批注定位或确认流程时，另核这些能力是否公开且语义匹配。 |
| `dsh-experimental-plugin-market-bundle` | patch 组合 `dsh-plugin-market` 与 `dsh-client-ui-plugin-market`，发现 UI、消费市场索引及安装分别核对。 |

发行到官方发现页时，以目标版 `dsh-plugin-market-index` 的 `parseMarketIndex` 和 README 对账。内嵌 rc.5 校验 `format: 1`、插件名称和版本列表、精确 SemVer、发布时间和来源；Git 来源固定完整提交，npm 来源安装精确版本。未知字段可被忽略，校验器也不会核包自身是否真有 bundle、版本或兼容声明。社区目录的自有 JSON 索引需按其格式消费。

## 社区抽样

以[社区目录的 Stars 表](https://github.com/dshplugin-app/deepseek-harness-plugins)检索较常见项目，并补不同形态。以下是项目公开分支上的源清单或说明，未运行第三方包。以实际版本、精确发布包、许可及目标宿主验证判断能否复用。

| 项目与出处 | 适合借鉴的核对项 |
|---|---|
| [DSH Web 聚合](https://github.com/zhu1090093659/dsh-web) | 一个仓库多发布单元。审安装包名、子目录和聚合依赖；不要把仓库根当打包入口。 |
| [DSH Market](https://github.com/dsh-market/dsh-market/blob/main/package.json) | bundle、web client、导出和 `files` 各自声明；两半均沿实际工件核装载。 |
| [Vision Toolkit](https://github.com/Anionex/dsh-vision-toolkit/blob/main/package.json) | 看 Host/Client 分工、目标宿主兼容声明、上游快照和外置模块；声明用于选择待测组合。 |
| [Tianshu TUI](https://github.com/Primordial-Order/dsh-tianshu-tui/blob/main/package.json) | 检查 TUI 的宿主入口、profile 和 Node/DSH 版本要求；客户端工件检查按实际入口适用。 |
| [DSH Docs](https://github.com/Sqhao-O/dsh-docs/blob/main/package.json) | 文档与 OCR 工具附带运行时。审独立安装形态、运行时来源、失败回执及包内资源。 |

发布审查时选一个最接近本次形态的样本，沿「manifest → 构建/依赖 → pack 内容 → 目标宿主消费者」核对。目录关注度只用于选样。

## 发行前最小检查序

- **干净目录装包**：`npm pack` 产物在临时目录安装（npm 或目标版 CLI），只认装出来的入口、patch、client 与资源；repo 根里的可运行状态不算数。要外部运行时的包，另核运行时在干净环境可解析、失败路径有回执。
- **版本兼容声明**：`engines.dsh` 可选，但一旦声明必须是合法 SemVer 范围（0.2.2-rc.5 的 `dsh-plugin-market-index/lib/index.js:203`）。
- **图标按目标版本核**：图标可选，不是市场强制字段；内联 `data:` 仅 base64 SVG/PNG/JPEG/WebP，解码后不超过 32 KiB，其余 URL 须 https 或索引同源（同文件 `:33-36,212-226`）。
- 社区做法只作参照，不当通用强制规范：DSH Market 与 DSH Docs 都把构建/包内容检查接进 `prepack`（见上方社区抽样两行的仓库锚点）。最终以目标宿主实际装载和 `parseMarketIndex` 的当版校验为准。
