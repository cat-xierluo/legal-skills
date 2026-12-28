---
name: dsh-plugin-dev
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "0.7.3"
license: MIT
description: 开发、迁移和审查 DeepSeek Harness（DSH）插件。用于核对目标宿主的 API、bundle 与客户端工件，排查真实装载，或用隔离 Desktop 和 CDP 回归插件页面。
---

# DSH Plugin Dev

## 开发路径

1. **固定目标宿主和本次改动。** 核应用身份、内嵌 DSH 版本及候选，按改动选择 Host、Client、组合、迁移或分发面。版本锚点取实际应用和包 manifest。核 API、事件、slot 或主题前，读同版本官方文档、安装版导出和官方消费者。查证入口和市场样本见[开发资料](references/development-sources.md)，本机官方安装观察见 [0.2.2-rc.5 快照](references/harness-facts-022rc5.md)。接手现有插件时，先从项目规则、插件入口和任务源找到现行任务、既有设计与验收脚本，再决定本轮改动；各插件的任务路径并不统一，未启用文档体系的项目不补建空文件。
2. **沿目标宿主接入。** 新 bundle 核 `dsh.bundle.patch`、插件行和实际入口。Host 接线读 [Host 要领](references/host-plugin-essentials.md) 与[官方能力目录](references/official-capabilities.md)，会话投影另读[投影 Cookbook](references/session-projection-cookbook.md)。迁移任务沿[移植语义](references/porting-semantics.md)保持业务行为。改现有插件时直接进入受影响模块，以现有入口和构建链为起点。
3. **Client 按实际工件对账。** `dsh.client.inject` 写模块依赖，插件的 `inject` 写服务键。用目标宿主模块表确定 external，分别检查构建工具、运行依赖、实际导出与安装包内容。可沿用 esbuild 或 tsdown。共享源码改动重建受影响消费者，打包结果验证通过后再替换旧工件。手工把共享 kit 内联进工件时，剥离 `import`/`export`，核所有导入符号都进入产物闭包，并比较连续两次构建的字节；无法静态确认的包装标 `NOT_VERIFIED`。UI 或交互改动读[工作台指南](references/ui-ux-workbench.md)。
4. **按验收目标选通道。** 接口、持久化和卸载走隔离 Host／官方 CLI，Web 界面走真实 Web 组合。固定步骤的原生 Desktop 插件页回归优先复用仓内 **CDP 脚本**，按 [CDP 指南](references/native-regression-cdp.md)核进程、页面就绪、实际载入、业务结果及退出。系统文件选择器、原生菜单、窗口焦点或整窗外观，用能定位该实例的 Computer Use 或由用户验收。启动方式和授权边界见[隔离装载](references/desktop-load-and-isolation.md)。
5. **按受影响行为验收。** 固定候选、宿主、夹具和依赖字节。写入场景断言确认前、确认后及其他对象的状态，涉及保存与恢复时重启回读。检查实际加载的工件与证据归属。选取[迭代与审查](references/iteration-review-lessons.md)中的相关检查项，按[踩坑日志](references/pitfalls-log.md)排查症状。

## 机械审查（`scripts/lint.mjs`）

```bash
node skills/dsh-plugin-dev/scripts/lint.mjs <插件目录> --harness-root <匹配的可信 DSH 源码检出> --harness-baseline <预期版本>
node skills/dsh-plugin-dev/scripts/lint.mjs <插件目录> --client-source lib/client.mjs --client-source lib/client
node skills/dsh-plugin-dev/scripts/test-lint.mjs
```

Node ≥ 18.6。完整构建结束后再跑。`--client-source` 可重复，显式指定即替换默认 `src/client` 范围。按构建入口选择插件内源码文件或目录，生成的 client 工件另行检查。共享源码超出插件目录时，在公共包及其消费者中补查。

源码根优先级为 `--harness-root` → `DSH_HARNESS_ROOT` → `config/harness-path.local.yaml`（参考[示例](config/harness-path.example.yaml)）。lint 可能运行该检出的已构建 CLI 探测版本，使用可信来源。`app.asar` 用于实物核对，`--harness-root` 需要的是源码树。缺失匹配事实源时把受影响项留为 `NOT_VERIFIED`。

用 `--harness-baseline <预期版本>` 显式指定对照版本。省略时，只有从本地声明选根才使用同一声明的 `harness_baseline`。实际版本优先取 CLI，回退到根清单，两者不一致会单独告警。

`--json` 追加机器可读结果。`harness` 中的 `baseline`、`baselineSource` 和 `baselineComparison` 分别记录预期值、来源和对照结果。缺基线记 `NOT_COMPARED`，有基线但缺实际版本记 `NOT_VERIFIED`，匹配记 `MATCH`，不符记 `MISMATCH` 并告警。退出码 0 表示未发现机械 FAIL，仍需检查 WARN 与 NOT_VERIFIED。受控失败（参数错误、清单损坏）也输出一条 JSON：`error` 记原因，`harness` 可能为 `null`，`NA` 单列在 `notApplicable`。patch 和工件包装是有限静态检查，locale 只比较可解析的词典叶路径。复杂 YAML、间接构建声明、运行时加载、主题效果和权限语义由相应的源码或运行证据核实。

## 审查与交付

- 设计预检查可用公共能力、包边界及目标宿主。第三方草稿先读源码和包声明。发布前按实际改动和既有门禁验证已构建、已装载的候选，必要时独立审查，用[质量报告模板](templates/plugin-quality-report.md)记录结果。
- 发行前在干净目录安装待发包，核包内入口、patch、client 与外部运行时；`engines.dsh`、图标与来源字段按目标市场索引核对。
- 域层、隔离 Host、合成浏览器、真实 Web、原生 Desktop 页面、系统界面和模型调用各自记结果。未涉及记 `NA`，适用但缺证据记 `NOT_VERIFIED`。纯 Host、纯 UI 和静态改动按实际接缝取证。
- 默认用合成材料、独立 profile、Electron 用户数据和工作区。保留日常实例，清理本轮拥有的进程和调试监听。生产凭据复用与安装按[隔离和授权边界](references/desktop-load-and-isolation.md)处理。
- 审查和回执绑定实际受测候选。合入、日常安装和实际载入分别核实。首个失败及复跑条件记回所属任务源。

旧版宿主排查可查 [0.2.0-rc.2](references/harness-facts-020rc2.md)、[0.1.7-rc.2](references/harness-facts-017rc2.md) 与 [0.1.2 开发规范](references/dsh-plugin-development-standards.md)。
