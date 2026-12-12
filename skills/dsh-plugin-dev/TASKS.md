# DSH Plugin Dev 任务

## 2026-12-12 Desktop 插件安装入口更正

- 范围：`dsh-plugin-dev` 的踩坑日志、隔离装载文档、0.2.2-rc.5 安装观察及源码版 README 索引。基线 `246f380e420e8a8346f4a15fd41f69e6d48d12c9`，单 writer 稀疏候选。
- 来源：dsh-plugins 日常 Desktop 采用时，Desktop 自带 CLI 启动器的 `plugin --profile desktop install` 在 0.2.2-rc.5 实际成功，与本技能「CLI 禁管 desktop profile」的说明相反。
- [x] 读应用包源码：`manageDesktopProfile` 仅由 `dsh-desktop-host/lib/cli.js` 传入；`plugin` 子命令按该标志放行，启动 profile 的入口无条件拒绝。
- [x] 实测通用 CLI 的拒绝报错；Desktop 启动器的放行与安装证据取自 dsh-plugins 的 SuitAgent 日常采用（`plugins/dsh-suitagent/TASKS.md` 的 035V）。
- [x] 更正两处过时说明并补启动器配方；把 atomic-write 锁错误改记为沙箱写权限被拒，保留官方内嵌 pnpm 直装作为备选。
- [x] 验证命令与结果：`node skills/dsh-plugin-dev/scripts/test-lint.mjs` 60 项断言通过；`python3 skills/skill-lint/scripts/security_scan.py audit --candidate-root skills/dsh-plugin-dev` 报告 total 0；`python3 skills/skill-lint/scripts/harness_failure_audit.py audit --candidate-root skills/dsh-plugin-dev` 返回 PASS（hard 0）。后两项对修改前基线结果相同；技能目录内改动的六个文件共 24 个相对链接在稀疏检出中可达，根 README 的 25 个链接目标在完整分支对象中存在。
- [x] 独立审查（只读，另一 Agent）核对源码陈述与通用入口的拒绝报错，两轮共提出五项修改，均已落实：README 最近更新表行序、`why` 无成功证据、全局 `dsh` 未实测、静态审查缺复跑命令、`runDesktopCli` 的源码位置。复核时另按建议收窄链接统计口径，并标明 GUI 安装路径与安装成功证据的出处。
- [ ] 发布与安装另行跟踪。

## 2026-12-09 插件迭代复盘与开发流程升级

- 范围：`dsh-plugin-dev` 及源码版 README 索引。基线 `274243264538802ddc96d858a6ab24f434807af2`，继续采用 12-08 的原生就绪和退出修订，单 writer 稀疏候选。完成线为可复用指引、机械回归、独立复演和本地提交。
- [x] 回看 SuitAgent 模块化与 Contract Copilot 迭代。以双基线原生回执和共享阅读组件的两侧验收为依据，记录可复用做法。
- [x] 核官方安装实物、同名标签的开发说明、内嵌官方插件及五个社区样本；安装包和公开标签分别绑定出处。
- [x] 把 CDP 回归选路、最小业务证据和真实产物检查接到 Skill 入口。独立前向复演区分固定 PDF 流程、原生文件选择器和 Host-only 改动。修正欢迎页与工作区的目标筛选、应答未知时的退出判定及生产界限措辞。
- [x] Node 24.14.0 下 lint 自测 59 项通过；skill-lint 安全与 Harness 静态审查通过，37 个本地 Markdown 链接可达。定向只读检查了 SuitAgent 的 `lib/client.mjs` 和合同客户端源码，两者均无机械 FAIL，宿主相关条目保留 `NOT_VERIFIED`。
- [x] 将迭代与审查参考缩为五条通用规则，核对正文、入口链接与 Harness 静态审查结果。
- [x] 合并预检复核符号链接布局，新增夹具分别覆盖默认和显式源码扫描。60 项自测及独立复审通过。
- 原生结果引用对应插件的历史或在途候选回执。本轮验证 Skill 的决策和检查器。生产实例、真实客户材料与模型流程不作为此次验证输入。
- 本地入口采用以固定提交快照和独立 `SOURCE.json` 记录。远端发布另行跟踪。

## 2026-12-08 官方 0.2.2-rc.5 登录页和退出检查

- [x] 原生复现登录页与预载工作区同时存在。官方「稍后」仅对当次进程生效，沿用测试 profile 重启仍会出现登录页。
- [x] 修订入口和可见工作区判据。在关模型合成回归中使用官方可见的「稍后」，正常退出先走已核 PID 的应用退出路径。
- [x] SuitAgent 同批两案、两个基线均跑通传票入库与重启回原页。四次均无需人工登录、退出码为 0，未复现渲染器被终止和 GPU 退出码 15。
- [x] 回写用户确认的验收分工：可重复原生页面操作用 CDP 脚本，系统和整窗体验用可定位的 Computer Use，接口层与页面层分别结算。
- [x] 47 项自测及安全、Harness 静态审查通过。独立 Agent 在无旧上下文的只读复演中正确选择 CDP 操作合成 PDF 和确认流程，把系统文件选择器交给可定位的 Computer Use，并在无法区分同名实例时保留未验证。
- [x] 补充可执行回归顺序、项目驱动入口、业务落盘断言和分段耗时。新增 macOS 默认工作区核对与失败阶段回执说明。
- [x] 官方内嵌 CLI 探针在合成目录创建默认工作区并返回同一路径，退出码 0。该证明覆盖工作区配置，原生组合冷启动仍有页面就绪超时。当前文档通过 47 项自测和安全、Harness 静态审查。
- [ ] 发布与安装另行跟踪。

## 2026-10-31 官方 rc.5 并行 Desktop 验收法回写

- [x] 核对既有并行实例配方：`--user-data-dir` 可与生产实例并存，但旧文缺少同 bundle 多进程下的实例定位与授权凭据边界。
- [x] 回写官方 `0.2.1-rc.5` 实测：独立 `DSH_HOME` + 独立 userData；原生 CUA 不用于同 bundle 多实例选择，改用测试实例独占 loopback DevTools 目标；只关闭本任务 PID 并等待 Host/端口消失。
- [x] 明确生产凭据默认零接触；用户明确授权免登录时才做最小账号/API/provider 快照，保留隔离 browser-session，不输出明文或写生产配置。
- [x] 登记 rc.5 `dsh-app://` shell 转发停滞的判别边界：先区分官方代理层与插件 fetch route，插件侧只做有界超时，不宣称修复上游。
- [x] 验证：skill-lint security/harness 静态审查均 PASS，`test-lint.mjs` 47 项自测 PASS；通用 quick_validate 不兼容本仓既有发布 frontmatter（author/homepage/version），该失败与本次候选无关，版本与 CHANGELOG 已人工对齐。
- [x] 独审返修：授权复用明确为“解析点名记录/引用/env 键后写等值快照，不整文件搬运”；DevTools 端口启动后用 lsof 复核 loopback 监听，并说明本机进程可达、验收后关闭。README 技能表版本按发布流程另行同步，不在本候选强行半更新。

## 2026-10-16 locale 展开与覆盖审计

- [x] 固定 main 201e31015d948c288d88a9945581197493bd5d9e 重现嵌套展开假 PASS 和浅覆盖假 FAIL。
- [x] 嵌套展开、重复键、属性重叠展开转 NOT_VERIFIED；保留不相交顶层展开。
- [x] Node 24.19.0 完整 CLI 自测 47 项通过，原基线对新增反例失败；原 41 项也独立通过。
- [ ] 精确候选独立审查与 CI；仅 Draft PR，不合并、不部署。

负责人：dot 限界审计修复；原解析器修复 PR #302 作者 cat-xierluo。

边界：静态近似解析仍不是一般 JavaScript AST/执行器；本次不宣称支持全部对象覆盖语义。宿主真实安装和 UI 不属此静态规则验收。
