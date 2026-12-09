# 插件迭代与审查教训（SuitAgent / Contract Copilot 实证，2026-10 → 2026-12）

来源：dsh-plugins 的 SuitAgent 与 Contract Copilot 任务、回执、独立审查及 2026-12-08 至 09 的迭代。用这些案例选择当前改动所需的断言。

## 最近两次可直接复用的做法

- **SuitAgent 组合回归**：正式线和日常线从不同 OID 打包，使用同批两案合成材料。先验预处理，确认归案后查入库字节，再登记待办、从日历开同版原页，重启复核。回执把冷启动、页面、业务和退出分开。另一个修复复演了登记成功但回执丢失的情形：重启读回原记录，重复提交仍只有一条，结束后拒绝迟到请求。证据：dsh-plugins `8fc1e611` 的 `scripts/verify-suitagent-native-parity.py`、`2483c471` 的模块化累计验收及 `d9a1f909` 的恢复场景。
- **合同审查工作台**：页面注册、焦点返回、分栏和阅读容器复用 UI kit。Word 风险项定位保留文档、条款和焦点，重复引文有人工核对提示；PDF 原页定位绑定案卷、版本和页码。同名换版后再开旧引证，且重启后复核页图摘要。fixture 的 OCR 失败另列。带真实构建产物的 Word 浏览器验收和 SuitAgent 的原生 PDF 验收各有证据。见 dsh-plugins `9b0db761` 下 `plugins/dsh-contract-copilot/docs/acceptance/2026-12-09-shared-document-reader/`。
- **共享组件交付**：主仓直接引用公共源码。独立镜像如无法引用同一目录，用脚本生成与源码摘要绑定的快照，分别构建，核实际包内容与差异。公共组件负责界面交互；业务 owner 检查权限、对象、原件版本和写入。两个消费者各跑自己的入口和退出场景。

## 1. 先核真实加载版本，再读源码

- 症状：源码已是新版，Desktop 仍加载旧包，报 `cannot get property "webServer" without inject`、页面 HTTP 405。处置是用安装版的真实 Cordis/Connection/WebServer 复现旧错误；更新后用官方 CLI、固定发行目录和逐文件哈希核对真实加载，再做页面交互。
- 源码合并不等于桌面已加载。界面验收要覆盖宿主里的实际载体（如 `sidebar.panellist` 与同 key 的 `main`）、关闭、焦点、切换和窗口宽度；旧模态层可能在合并后仍出现在桌面上。
- 证据：`plugins/dsh-contract-copilot/docs/acceptance/2026-10-08-workbench-host.md`、`2026-10-08-global-panel.md`、`2026-10-09-page-audit.md`。

## 2. 按实际验收入口记证据

按实际路径分别记域层与 mock、隔离 Host、合成浏览器、官方 Web、原生 Desktop renderer、系统界面和模型。记录用到的真实接口与替身。例：合同 10-08 的真 Host probe 覆盖 17 项接口，10-09 另有实际 UI 取证；合成导航外壳可用于验证具体交互。

## 3. 证据自身也接受审查

SuitAgent 016 A2 初审被 BLOCK：截图显示 `/tmp` 路径，文档却写 `.runtime`，且没有证明两者关系。补上符号链接解析目标和早于截图的 mtime 后才通过。驱动要记录已脱敏的 realpath 包含检查。证据：`docs/evidence/suitagent-016-pageform-20261030/a2-independent-review.md`。

## 4. 对真实接缝写正反例

- **回退证明**：把修复单独回退，目标测试应变红，正常对照仍绿。它不能替代全分支盘点——回退后 14 例里 12 红、2 绿有解释，仍漏了 md2word 分支。
- **核验对象绑定实际执行对象**：曾校验固定 `skillRoot` 下的 8 个文件，却允许另传一个未钉值的 `scriptPath` 被 spawn。按执行分支逐一核路径、哈希、子进程 argv、环境和 cwd。
- **守卫作用域等于副作用范围**：「唯一 running」只查本案，而 `reconcileRuns()` 扫全表，会把他案 run 置为 unknown。改为逐 run 隔离，并加跨案并发与旧存储的反例。
- **失败路径保留原始错误**：视频错误曾被失败 manifest 的二次校验掩盖。为 `execute → buildFailureManifest` 写多类失败用例，同时保留硬校验。
- 证据：`docs/evidence/suitagent-013b-rework-review-20261006/review.md`、`suitagent-012-r3-review-20261007/review.md`、`suitagent-w6a-fix-20261012/REPORT.md`。

## 5. 宿主升级时实测传输与清理

rc.3 上 `/suitagent` 注册访问因未注入 `webServer` 失败；A2 改走 `POST /api/suitagent-rpc` 和 `connection.rpc.call('/api','suitagent-rpc',…)`，并验证流大小、状态码、超时、abort 与卸载清理。rc.5 通过不能自动证明 rc.3。证据：`docs/evidence/suitagent-016-pageform-20261030/a2-verification.md`。

## 6. client 构建看实际产物

SuitAgent 早期手工构建内联 `pluginPage.mjs` 并输出 `window.__ModuleLoader__.load` 工件。后续日历的 esbuild 切片在官方隔离宿主定向验证（`77592fb6`）。原子替换切片先校验生成内容，再写同文件系统的临时文件并替换目标（`834a9f66`）。构建迁移用实际工件和消费路径证明功能等价，失败时查上一份可用工件是否保留。旧版装载契约见 [0.2.0-rc.2 快照](harness-facts-020rc2.md)。

## 7. 界面验证覆盖状态与真实交互

切案后的迟到响应、同案刷新、关闭面板后业务 run 仍在、轮询、窄屏 scroll width、Tab 顺序、console 错误。看到 Bot 工作区行只证明可见共存。证据：`docs/evidence/suitagent-016-pageform-20261030/a2-verification.md`。

## 8. lint 在完整构建后、用匹配的宿主版本跑

指向缺文件的旧 harness 会带出成片误报；换成与目标宿主匹配的版本后是 0 FAIL、3 WARN。lint 与 build 清理并行会缺工件，完整 build 后复验，失败输入原样保留。lint 的用法与边界见 SKILL.md「机械审查」。

## 9. 可恢复操作测生命周期与边界规模

Host 重启水位、迟到恢复、删除旧记录的投影上限都要有反例；Contract Copilot 用 202 条合成归档验证最旧对象仍可见、可恢复，候选绑定独审与工件哈希。证据：`plugins/dsh-contract-copilot/docs/acceptance/2026-10-09-record-controls.md`。

## 10. 任务、证据、合并分别记账

任务卡登记基线、owner、范围、依赖、独审和遗留；证据按 `docs/evidence/<插件>-<任务>-<日期>/` 聚合；squash 合入后核对候选与合入树一致。仓内普通 merge 与 squash 并存，合并方式以实际记录为准，不要概括成一种。

多仓同步（dsh-plugins 的 subtree 派发镜像、hermes-plugins 上游漂移）是项目级合同，见该仓 `docs/CONTRACT-COPILOT.md` 与 `docs/UPSTREAM-SYNC.md`。两条可迁移的教训：管道里的检测脚本要消费完整输入，`grep -q` 提前退出配 `pipefail` 会让上游进程吃 SIGPIPE 而静默漏报；默认只比较 `HEAD~1..HEAD` 的检测，跨多个合并要显式传范围。

其他平台、完整模型流程、非目标业务和部署，按各记录自己的 `NOT_VERIFIED` 范围保留。用已复查的具体场景说明覆盖。
