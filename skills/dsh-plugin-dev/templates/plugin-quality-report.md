# DSH 插件质量意见报告

**报告日期**：YYYY-MM-DD
**审查对象**：`<插件路径>`
**插件名称**：`<package-name>`
**审查范围**：设计预检 / 快速审查 / 正式验收（发布前）
**审查配置**：默认规则 / `config/harness-path.local.yaml`
**候选 commit**：`<git rev-parse HEAD>`（正式验收必填）
**受影响入口**：`<Host / Client / 组合 / 迁移 / 分发，列具体验收动作>`

## 一、总体意见

**结论**：可发布 / 需修复后复审 / 未验证（NOT_VERIFIED）

**一句话理由**：`<最关键的一条>`

## 二、harness 溯源（lint.mjs §0 输出）

| 项 | 值 |
|---|---|
| harness 根 | `<路径>`（解析来源：--harness-root / DSH_HARNESS_ROOT / config） |
| DSH 版本 | `<x.y.z-rc.n>`（官方 `dsh --version` 门 + 根 manifest 交叉） |
| harness git commit | `<rev-parse HEAD>` |
| 平台模块表 | `<N> 项（packages/client/web/src/platform.ts）` |

> 本报告全部对账结论只对该版本 + commit 有效；harness 升级后须重跑 §1。

## 三、§1 机械层（scripts/lint.mjs 输出摘要，退出码 = FAIL 数）

| 检查 | 结果 |
|---|---|
| 声明一致性（bundle/client/exports） | PASS / FAIL |
| DSH 依赖钉定版本 ↔ harness 版本 | PASS / WARN 清单 |
| client 工件契约（banner/footer/后缀） | PASS / FAIL / NA |
| 产物 bare require ↔ 模块表对账 | PASS / FAIL / WARN（builtin 待人工确认） |
| 构建配置 external ↔ 基线 ∪ dsh.client.external | PASS / FAIL / WARN（声明体未识别转人工） |
| dsh.client.inject 目标存在性 + devDep 双保险 | PASS / FAIL / WARN 清单 |
| dsh.client.external（自引用/基线冗余/死行） | PASS / FAIL / WARN 清单 |
| 主题变量声明集对账 | PASS / FAIL / NA |
| 硬编码文案与 zh/en 词典平价 | PASS / FAIL / WARN 清单 |
| 入口与脚本卫生 | PASS / WARN 清单 |
| 当前态文档版本声明 | PASS / WARN 清单 |

## 四、§2 事实层（引用 → 源码溯源）

| 引用（事件/slot/API） | harness 源码位置 | 判定 |
|---|---|---|
| `agent/pre-step` | `packages/core/agent/src/runtime-types.ts` | PASS / FAIL |

## 五、§3 契约层

| # | 契约项 | 结果 | 备注 |
|---|---|---|---|
| 1 | lossless JSON（无 undefined 泄漏） | PASS / FAIL / NA | |
| 2 | DSL 限制（无嵌套对象/as const） | | |
| 3 | client 工件契约（含 externals 推导） | | |
| 4 | client 纯度（无越界值导入） | | |
| 5 | 子进程异步 + signal | | |
| 6 | 显式传参（无静默默认依赖） | | |
| 7 | fail-loud / 可选服务降级明示 | | |
| 8 | 退码分类（域结果不 throw） | | |
| 9 | 构建管线不吞退出码 | | |
| 10 | HMR 边界已知（历史结论，按当前版本复核；更新需重启取证） | | |
| 11 | 主题变量仅引用 harness 声明集 | | |
| 12 | 产品文案走类型化 locale | | |

## 六、§4 文档层

CHANGELOG / DECISIONS / ROADMAP / ARCHITECTURE 与实际改动同步情况：`<逐项>`
当前态文档过期版本声明（lint.mjs §9 WARN 清单）：`<逐项>`

## 七、§5 候选绑定证据（正式验收）

| 证据 | 状态 |
|---|---|
| 候选、目标宿主、profile、夹具及工件身份 | |
| 本轮运行编号与输入摘要（旧回执不得代替本轮） | |
| 证据落点身份：显示路径、realpath、符号链接关系 | |
| 证据文件 mtime 与本轮时间窗 | |
| 隔离目录 containment：产物只落本轮隔离目录，未触生产路径 | |
| 失败 run：原始错误码、方法版本与输入摘要、首个驱动链失败 | |
| 域层、包构建和静态检查 | |
| Host 装载及受影响服务、落盘或卸载 | |
| 合成浏览器 / 真实 Web，各自注明实际或替代传输 | |
| 原生 Desktop renderer：归属、就绪、可观察操作与业务回执 | |
| 涉加载身份：实际响应/入口关联的字节和候选 | |
| 涉持久化：同 profile 重启与回读。隔离进程和监听退出 | |
| 系统界面、窗口或真实模型，按实际范围 | |

每项填 `PASS` / `FAIL` / `NA` / `NOT_VERIFIED` 和证据位置。观察到的失败、重试与耗时按阶段保留。

证据一致性门：证据文本、截图/产物与隔离边界三者必须指向同一轮——路径对不上（符号链接改指向）、mtime 落在本轮时间窗外、产物落在隔离目录外，均按 `FAIL` 记并说明矛盾点；只缺一项证据记 `NOT_VERIFIED`，不补写推测值。物理约束反例（链接改指向、父目录链接、FIFO）可参照 `dsh-plugins/plugins/dsh-media-pipeline/docs/MP-031-interaction-ranking.md` 的 15b/15d/23d 用例设计。

## 八、需修复清单

1. `<FAIL 项 + 修复建议>`

## 九、NOT_VERIFIED 项

`<无法确认的能力/未取得的证据，明示不推断>`
