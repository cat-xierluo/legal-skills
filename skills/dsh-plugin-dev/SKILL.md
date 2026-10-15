---
name: dsh-plugin-dev
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "0.7.0"
license: MIT
description: DeepSeek Harness（DSH）插件的设计、开发、装载验证、版本迁移与发布审查指引（版本感知）。在用户要为 DSH Desktop 开发插件、把 Pi/Hermes 插件迁移到 DSH、做隔离装载实验、排查插件在真实宿主的行为、跟进 DSH 版本升级适配，或在发布前做机械审查与验收（dsh.bundle / dsh.client 双面包工件契约、inject/external 对账、主题变量、类型化 locale）时使用。不要用于普通 npm 包审查或与 DSH 无关的 agent 项目。
---

# DSH Plugin Dev

用于 DSH 插件设计、实现、移植、版本升级与验收。先明确目标插件的业务对象、Host/client 形态和受影响行为，再选择需要的参考资料；不要每次加载全部历史文档。

当前核查基线为 **Desktop 2.0.17 / runtime 0.2.0-rc.2**。官方线上已到 **0.2.1-alpha.3 预发布版**（2026-10-15 查询），线上最新不等于本机可用。版本、源码 OID、安装产物与未验证项见 [当前事实快照](references/harness-facts-020rc2.md)。

## 从任务进入

| 任务 | 先读 | 要产出的判断 |
|---|---|---|
| 新插件、完整开发流程 | [官方开发路径与五个实现样本](references/official-development-workflow.md) | 插件/服务/静态库/组合包的边界，官方依赖与 schema 选择 |
| 调用模型、工具、存储、任务、设置 | [官方能力目录](references/official-capabilities.md) | 当前版本已有能力、真实调用入口与业务 owner |
| client 页面与公共视觉层 | [工作台设计](references/ui-ux-workbench.md) + 当前事实快照 | 真实用户路径、合法 slots、主题与静态模块供给 |
| Pi/Hermes 迁移 | [移植语义](references/porting-semantics.md) | 来源功能、偏离、外部 IO 与兼容边界 |
| Session 事件与投影 | [投影 Cookbook](references/session-projection-cookbook.md) | key/stateVersion、事件水位、owner、wire 与释放 |
| 装载失败、重载、Desktop 实验 | [隔离实验](references/desktop-load-and-isolation.md) + [按症状查坑](references/pitfalls-log.md) | 当前失败层、候选实际加载身份、隔离与恢复 |
| 调研社区插件或市场 | [社区样本与取舍](references/ecosystem-patterns.md) | 热度证据、固定候选、可借鉴规范与不能照搬的实现 |
| 审查或交付 | 本文机械审查 + [报告模板](templates/plugin-quality-report.md) | 适用项、实际证据、未验边界和下一步 |

## 开发流程

1. **固定事实。** 读取项目规则/任务/设计与实际安装 manifest；记录 Desktop、runtime、源码 tag/OID、插件 SDK/peer 声明。先确认源码与实物匹配。官方滚动文档、社区 README 与历史实验都不能覆盖当前运行契约；源码工作树不匹配时可用 `git show <OID>:<path>` 只读取证。
2. **确定形态与复用。** 从官方样本选择 function、service、Host-only、Host＋client 或组合包。区分代码 `inject` 服务键、manifest `dsh.client.inject` 包边和 `external` 模块请求。Host 共享实例依赖按 peer＋dev 规则；Client 按平台模块表和构建合同处理。不要把“全部 external”或“零依赖”作为默认约束。
3. **实现真实业务边界。** 状态归业务 owner；在写入口核对象、Session、修订和授权，迟到操作不得写入新对象。取消不能代替 revision/CAS。Config、projection、工具与持久记录分别选匹配的 schema；`parse: v => v` 不是数据验证。先复用官方服务，再补有当前消费者的能力。
4. **构建并核分发物。** 核 package、patch、Host exports、client factory id、资源及实际包内容。组合包可装配其他包，不能机械要求每个 row.name 都等于组合包名。对外使用自包含构建，不依赖旁边恰好有官方 monorepo。Git 安装的 prepare 会执行代码；按已授权安装范围选择可信固定提交或预构建包。
5. **按形态验证。** 先做定向单元/合成消费者，再通过真实 Loader 验证受影响能力。检查激活、停用、恢复、卸载与邻居不受影响；安装/重装后核实际执行代码，不能只看版本文案。Web 装配与 Desktop GUI 分别记录。界面改动执行代表性交互，不能用截图或编译成功替代。
6. **独立复核并回写。** 把候选 OID/产物摘要、宿主版本、命令退出码、实际结果和未验证项写回项目原任务源；方法更新才进入本 Skill。保留失败反例和有效对照，修复后重跑受影响验证。候选完成、本机采用和远端发布分别结算。

## 机械审查

将 `skill_dir` 设为本技能安装目录，命令可从目标项目执行：

```bash
node "$skill_dir/scripts/lint.mjs" <插件目录> --harness-root <匹配版本的官方源码目录> --expected-version <已核安装runtime版本> --json
node "$skill_dir/scripts/lint.mjs" <插件目录> --harness-root <官方源码目录> --client-root lib/client --json
node "$skill_dir/scripts/test-lint.mjs"
```

harness 根优先级：参数 → `DSH_HARNESS_ROOT` → `config/harness-path.local.yaml`（模板见 [配置示例](config/harness-path.example.yaml)）。`--client-root` 可重复，显式指定时替代默认 `src/client`，只接受目标目录内的相对目录；范围外符号链接不会跟随。

检查覆盖：版本来源、bundle patch 单文件/数组、可静态解析的 insert 行、Node ESM exports、client 声明与工件、平台模块/external 对账、指定源目录的主题和文案、有限词典键路径及常规卫生。JSON 总状态区分 `FAIL / NOT_VERIFIED / PASS`；退出码兼容硬错误数并封顶 255。**退出 0 可能仍有 NOT_VERIFIED；PASS 只覆盖本次可机械判断的范围，不能推出插件已运行或可发布。** WARN 仍须结合上下文处置。

解析器不执行候选插件或词典。复杂 YAML、动态/跨文件词典展开、对象修改或别名逃逸、Node 版本/标志相关条件导出（node-addons/module-sync）、无法确定的构建表达式等转人工或 NOT_VERIFIED；类型化官方词典、同一展开源在其他词典中的引用也可能合法但超出检查器能力。工件字面检查不能证明 factory 真能执行，必须补实际构建工件/宿主消费者。

## 验收按适用性组织

| 形态/变化 | 必需证据 | 可记 NA 的项 |
|---|---|---|
| Host 服务或组合包 | 真实 Loader 装配、实际消费者/贡献、依赖与释放；组合包核被装配者 | 无工具时工具调用；无 client 时 GUI |
| 模型工具或业务写面 | 真实 executor/业务入口的输入、owner、失败、取消、修订和无损 JSON 输出 | 未影响模型行为时无需重复付费调用 |
| client/UI | 真实候选工件进入相应装配链、用户交互/焦点/迟到响应/主题与窄容器 | 无模型能力时真实模型 |
| 持久化/生命周期 | 成功与失败写、关闭前结算、重开读取、dispose 后贡献消失、恢复不重复 | 不涉及持久化时重启恢复 |
| 分发或升级 | 包内容、干净隔离安装、旧→新实际代码身份、兼容性与卸载 | 未交付分发渠道时该渠道状态为未发布 |

NA 必须由插件形态支持；应做但没做的是 NOT_VERIFIED。真实库的内存消费者、mock、Host 装配、Web、Desktop GUI、模型和生产验证分开陈述。正式验收使用报告模板，不对 Host-only 插件强索浏览器截图。

## 依赖与执行边界

- 机械脚本：Node ≥18.6，无第三方依赖；Git 可选用于提交溯源，缺失会披露。DSH 官方源码/SDK/宿主的 Node 与包管理器要求另按对应版本核对。
- linter 会读取目标包及选定源码；若可信 harness 的 `apps/cli/lib/bin.js` 存在，会以限时 `--version` 调用核版本。第三方候选不应被冒充为受信 harness。不会自动安装、build 或 test 目标插件。
- 可选真实库消费者：`node "$skill_dir/scripts/test-runtime-contract.mjs" --runtime-root <内嵌node_modules/@deepseek-ai目录> --expected-version <runtime版本>`，导入明确选定的可信已安装 Cordis/projection 库，使用合成内存数据；不启动 DSH Host，也不证明 GUI 或生产可用。
- Desktop 实验优先独立 `DSH_HOME`、userData 和端口；生产 sessions、凭据、settings 不作测试数据。使用隔离实例的凭据也不进入报告。具体配方和历史失败见隔离指南。

## 历史资料

[Host 要领](references/host-plugin-essentials.md)保留 CJS/ESM 共存与类型查找经验；[0.1.7 快照](references/harness-facts-017rc2.md)、[0.1.2 规范](references/dsh-plugin-development-standards.md)只作有时点的历史输入。已有经验若与匹配版本官方源码冲突，先勘正结论与消费者，保留历史证据，不把历史局限推广为框架禁令。
