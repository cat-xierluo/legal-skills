# 社区插件样本与工程取舍

查询日期：2026-10-15（Asia/Shanghai）。本轮只读研究源码、manifest、构建与测试；未安装或执行第三方插件，三者在本机 Desktop 2.0.17/runtime 0.2.0-rc.2 的实际兼容性均 NOT_VERIFIED。

## 发现与选择

[官方仓](https://github.com/deepseek-ai/deepseek-harness)指向[官方文档](https://deepseek-harness.github.io/deepseek-harness/)并建议 GitHub `dsh-plugin` topic。[awesome-dsh-plugin 收录规则](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin/blob/main/contributing.md)可用于候选筛选：真实 bundle、实际代码、描述与代码一致；它不是质量排名。DeepSeek API wrapper、通用 MCP server、VS Code 扩展不自动属于 DSH 插件。

社区 dsh-market 不是官方背书。官方 alpha.2 已公告应用内 Official 插件目录，区别于“官方自营公开市场网站”；本轮未找到后者的确证。搜索结果自称 Official 不能代替归属核验。

| DSH 样本 | 当次关注与活动口径 | 固定源码 OID |
|---|---|---|
| [dsh-market/dsh-market](https://github.com/dsh-market/dsh-market) | 6,572 stars，2026-10-15 01:26:57 最近 push；独立 DSH 市场插件 | `b8948c1aee21a5a10cf78266aadd0b49f8d2515c` |
| [Tencent/BrowserSkill](https://github.com/Tencent/BrowserSkill) 的 packages/dsh-plugin-browserskill | 8,910 stars、2026-10-15 10:34:37 push；数字属于整个 CLI/扩展/插件仓库 | `d9a78aed47874459ae1e44523a597e42dd9acf99` |
| [liustack/modlens](https://github.com/liustack/modlens) | 4,260 stars、2026-10-04 15:39:35 push；多 harness 产品，核到 DSH bundle | `1d8b20fc97a33b456e0d500037d4d66febaeb80a` |

元数据来自各仓 [market API](https://api.github.com/repos/dsh-market/dsh-market)、[BrowserSkill API](https://api.github.com/repos/Tencent/BrowserSkill)、[ModLens API](https://api.github.com/repos/liustack/modlens)。星数仅是关注量代理，未查询下载量；push 时间也不是所读提交日期。这里是有代表性的高关注样本，不是全市场榜单或安装推荐。

## 从实际代码吸收规范

| 来源 | 吸收的规则 | 避免误推 |
|---|---|---|
| market [preflight][market-preflight] | 核最终 pack 中 package、patch、exports、factory id 与资源身份链 | carrier bundle 可以装配别的包，不能强制每个 row.name 等于根包名 |
| market [安装 E2E][market-test] | 激活产生标记、dispose 删除，核停用/恢复/卸载与邻居可用；关闭请求后仍核实际终态 | UI 自报 live、HTTP 路由仍存在都不能单独证明插件活跃 |
| BrowserSkill [manifest][browser-package]、[bundle 测试][browser-test] | 构建 SDK、peer 兼容范围、真实宿主验证分别记；对真实构建产物注入受限模块表 | peer 范围不能替代当前 Desktop 实测；开发包多导出的组件可能掩盖宿主缺失 |
| BrowserSkill [apply][browser-apply] | 在后续注册可能失败前绑定资源清理；optional webServer 不应让 Host 工具整体等待 | 失败 apply、重复 dispose、取消、超时与资源 owner 都需实际证据 |
| BrowserSkill [迁移说明][browser-readme] | 工具名带所属命名空间；破坏性命名变化有迁移说明和旧别名策略 | bsk_* 是该项目选择，不是所有 DSH 工具的固定前缀 |
| ModLens [client 回归][modlens-test] | 异步上传绑定发起时目标；焦点变化不串写，失败有结果边界，dispose 移除监听 | 不照抄 DOM 标签推断当前模型等实现；应优先正式状态接口 |

BrowserSkill 此候选的开发依赖为 0.1.5-rc.3，peer 声明 `^0.1.5-rc.3 || ^0.2.0-rc.1`。这可作为兼容策略样本，不能当成本项目应使用的 SDK 版本。其测试把 attachment 模块限定为宿主实际具备的 apply/inject 导出，能发现“源码测试能跑、工件消费不存在导出”的错误。

## 代码与文档必须同候选对账

本轮两个真实漂移例：market [TESTING.md][market-doc]仍描述 HTTP liveness，安装测试已改为文件标记，注释说明旧路由可能在卸载后残留；BrowserSkill [development.md][browser-doc]仍有 browser_* 名称，当前 README/测试已转 bsk_*。冲突时应记录差异、追到真实调用与产物，不直接信更新日期或宣传描述。

更新本样本集时记录查询日期、仓库/子包、完整 OID、实际读取文件、SDK/peer/宿主版本、吸收规则、拒绝照搬的实现和未验证项。源码/测试存在是设计证据，不是本机执行通过。仅在实际选择要安装或复用时，再核许可、维护状态、依赖与候选供应链；调研本身不自动授权安装或市场投稿。

[market-preflight]: https://github.com/dsh-market/dsh-market/blob/b8948c1aee21a5a10cf78266aadd0b49f8d2515c/scripts/preflight.mjs
[market-test]: https://github.com/dsh-market/dsh-market/blob/b8948c1aee21a5a10cf78266aadd0b49f8d2515c/tests/web/install.e2e.ts
[market-doc]: https://github.com/dsh-market/dsh-market/blob/b8948c1aee21a5a10cf78266aadd0b49f8d2515c/TESTING.md
[browser-package]: https://github.com/Tencent/BrowserSkill/blob/d9a78aed47874459ae1e44523a597e42dd9acf99/packages/dsh-plugin-browserskill/package.json
[browser-test]: https://github.com/Tencent/BrowserSkill/blob/d9a78aed47874459ae1e44523a597e42dd9acf99/packages/dsh-plugin-browserskill/tests/client/client-bundle.test.tsx
[browser-apply]: https://github.com/Tencent/BrowserSkill/blob/d9a78aed47874459ae1e44523a597e42dd9acf99/packages/dsh-plugin-browserskill/src/index.ts
[browser-readme]: https://github.com/Tencent/BrowserSkill/blob/d9a78aed47874459ae1e44523a597e42dd9acf99/packages/dsh-plugin-browserskill/README.md
[browser-doc]: https://github.com/Tencent/BrowserSkill/blob/d9a78aed47874459ae1e44523a597e42dd9acf99/packages/dsh-plugin-browserskill/docs/development.md
[modlens-test]: https://github.com/liustack/modlens/blob/1d8b20fc97a33b456e0d500037d4d66febaeb80a/src/dshClient.test.ts
