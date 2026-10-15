# DSH 0.2.0-rc.2 事实快照

核查日期：2026-10-15。固定版本源码、安装产物抽验与合成库消费者分开记；不据此签署任何业务插件的完整 Host/GUI 验收。

## 三层版本锚点

| 事实面 | 本次值 | 来源 |
|---|---|---|
| 本机 Desktop / 内嵌 runtime | 2.0.17 / 0.2.0-rc.2 | app/package.json 与 @deepseek-ai/dsh、dsh-tool-cordis 等 manifest |
| 匹配源码 | dsh-v0.2.0-rc.2，`639ed015397290b3745d163aafe02ffee4aa3f84` | 固定 Git 对象；本机源码工作树停在 rc.1，未用其工作区冒充 rc.2 |
| 官方最新公开发布（当日查询） | **预发布** dsh-v0.2.1-alpha.3，`2fbf4359b82fb94c03dcce0b831660d87f12ea5c` | [Release][alpha3]，2026-10-14 21:32:15（Asia/Shanghai） |
| 官方滚动分支 | master，`571902028a75c64c1d767f4ae5fd099485f0ddf0` | [固定提交][master]；不是本机开发锚 |

GitHub releases/latest 当次返回404，release列表仍有预发布；不能推断“无发布”。npm channel、SDK/peer、源码与 Desktop 是分别核验的事实。官方源码要求 Node `^22.19.0 || >=24.0.0`；它不改变本 Skill 机械脚本 Node ≥18.6 的独立要求。

macOS 内嵌包根常为 `/Applications/DSH Desktop.app/Contents/Resources/app/node_modules/@deepseek-ai/`，下记 `<包根>`；其他系统按实际安装定位。剥离 .d.ts 不等于类型不存在，可查 dsh-tool-cordis/lib/types/api-catalog.js 与匹配源码。

## 当前合同与旧结论勘正

| 易混点 | 当前事实与依据 |
|---|---|
| 所有 @deepseek-ai 都 external | Host production dependency 与 Client 平台请求分别处理；有内联安全层、普通库、生成 remote 例外。[构建预设][build] |
| primitives 无 ./client 所以不可消费 | 它由静态共享模块表供给，完整链见下节；独立动态插件入口与模块值供给是两件事 |
| parse-only 可替代所有 schema | Config/settings 还消费 vendor/meta/type/dict/toJSON 与同步 standard-schema 校验；应优先使用正式 schema。[settings schema][settings-schema] |
| settings 只有原生配置编辑器 | 当前已有 dsh-client-ui-settings 及 account/agent-loop/general/models/plugin-inventory/plugins/session-log/shell/subagent/web-search 10 个分域包，schema 表单路径已存在；具体插件表单仍须实测 |
| 域名约束只涉及 domain | 当前 domain 和 table 都受 `^[a-z][a-z0-9_]*$` 限制；compatibleVersions 是小于当前 version 的非负整数。持久读 open parse，不代表 put/update 自动 parse |
| 同 key 投影注册会替代 | 同版本共享一个注册单元并引用计数；不同 stateVersion 拒绝，最后一份 disposer 才移除；见更新后的投影 Cookbook |
| client 工件必须 .js | 官方 registry 按 exports 路径读取；.cjs 后缀本身不构成违约，实际文件、factory 与加载语义才是检查对象 |

当前事实不自动代表“本版本新增”；声称变更须对照旧新 OID。storage/domain 事件是进程内通知，顺序为耐久写成功→内存更新→通知；伴生 invariant 可辅助验证，不能替代业务授权或跨进程同步。

## primitives 静态供给的证据链

1. [platform.ts][platform]列出九项基线，含 ui-primitives 与 ui-dockkit。
2. [seed.ts][seed]静态 import 并建立共享导出表；[boot.ts][boot]把该表传给模块系统。
3. [system.ts][system]的 require 先查 seed，没有按官方/第三方包名限制。
4. 安装产物 `<包根>/dsh-web-frontend/dist/assets/index-5SrrfWpU.js:126` 含两者表项；文件名只对本次安装有效。
5. `<包根>/dsh-client-ui-schedule/lib/client.js:8` 实际 require primitives。

仅搜索 client-modules 未找到字面量不足以否定供给。此链已证；具体第三方 bundle 的导出用法、加载、样式与交互仍须验证。框架所带内部组件也不因此自动成为公开可 import API。

## 上游观察项（不回写为本机已支持）

[alpha.3][alpha3]发布说明涉及插件更新/重装后仍执行旧代码，以及卸载会话存储时末次记录丢失的修复。升级验证应核实际代码身份、不可热替换时的重启提示、卸载前写链结算和重开读取；这不是本次已复现本机漏洞的声明。

同版还改变 headless 与 GUI 凭据来源优先序，并提示重建已有 profile 会替换其插件/设置。实验只使用明确隔离的新 profile，不能把旧启动配方不加核对地迁往 alpha。

[alpha.2][alpha2]提到实验 Session 状态记录 API 和应用内 Official 插件目录的 Claude Code/Codex bundle 入口。它们是后续匹配版本的研究候选，不构成安装版已支持的证明，也不同于官方自营公开市场网站。

## 验证边界与升级方式

本次六项真实安装库合成消费者确认了投影注册/拒绝/引用释放语义（runtime 0.2.0-rc.2，入口 SHA256 `022f1d13e25aeb3c18e10407d84c69e018c1c05a65c9ee36ed14d89b185a4fa8`）。这只使用内存 Context，未启动 DSH Host；可由 scripts/test-runtime-contract.mjs 重跑。

官方整套测试、第三方插件实际装载、GUI、HMR、真实模型、生产数据与二进制可复现构建均未验证。静态事实、合成消费者与宿主装配分别签署。

下次升级先读实物 manifest，再固定源码 OID；按本插件使用面重核 package/exports、平台表、构建规则、schema、服务、事件与 slots，抽验安装 lib/前端产物。相关行为用候选绑定的隔离装配补证。旧快照保留时点；源码锚点、SDK范围、实际安装与运行证据分别更新。

[build]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/tsdown.client.ts
[settings-schema]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/settings/settings/src/schema.ts
[platform]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/web/src/platform.ts
[seed]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/web/src/seed.ts
[boot]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/web/src/boot.ts
[system]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/client/modules/src/client/system.ts
[alpha3]: https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.2.1-alpha.3
[alpha2]: https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.2.1-alpha.2
[master]: https://github.com/deepseek-ai/deepseek-harness/commit/571902028a75c64c1d767f4ae5fd099485f0ddf0
