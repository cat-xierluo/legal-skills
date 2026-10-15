# 官方能力复用目录

2026-10-15 按安装 runtime **0.2.0-rc.2** 与对应源码 `639ed015397290b3745d163aafe02ffee4aa3f84` 重核。先找官方能力及消费者，再补有当前业务需求的能力。方法与样本见[官方开发路径](official-development-workflow.md)，版本边界见[事实快照](harness-facts-020rc2.md)。

## 查证方法

1. 先读真实安装 manifest 和项目版本记录；npm channel、线上最新、SDK 与工作树 HEAD 分开记录。
2. 从匹配 OID 的包 README、subsystems、用户开发教程查合同，再核实现和官方消费者。可用 `git show <OID>:<path>`；需要检出时遵循项目隔离/范围规则，不修改共享源码树。
3. 类型可从匹配源码或内嵌 dsh-tool-cordis/lib/types/api-catalog.js 找到。包根导出不存在不等于整棵树没有类型；内部路径存在也不等于公开 API。
4. 按“声明→实际实现→消费者→安装产物→运行证据”核查，缺一层就保留该层未验。社区实践不能改写宿主合同。
5. 业务任务和原始证据归项目现有任务源；本目录只维护复用结论及出处，不要求使用者拥有某个私有项目或复制一套产品队列。

## #1 模型调用：ctx.llm

调用已有模型使用 `ctx.llm.stream(GenerateOptions)`；提供新 adapter 则依官方 adapter 合同。compaction-basic 是非会话一次性调用样本：传 provider/model/messages/purpose/signal，聚合流并检查唯一 terminal finish，区分成功/error/aborted。服务本身不重放请求，一次性调用的重试须另有预算与策略。

按 NO_ADAPTER、MISSING_CREDENTIAL、INVALID_CREDENTIAL、AUTH、RATE_LIMIT、QUOTA、ACCOUNT_QUOTA、CONTEXT_WINDOW_EXCEEDED 等稳定码处理，先 listProviders/listModels 核实际激活路由。DeepSeek key/account、pi-ai 是不同 provider 路径；手工网关的 baseURL/apiKeyEnv/retryPolicy 不等于真实连通，凭据由宿主 seam 解析。registerModelDiscovery 等目录面可供有需求的 adapter 评估，不在没有消费者时预建。

依据：[LLM README][llm]；安装 dsh-compaction-basic/lib/index.js:304–357；dsh-tool-cordis/lib/types/api-catalog.js 的 llm 服务目录。

## #2 会话内长任务：ctx.jobs

jobs 提供 owner=发起 agent Session 的任务注册、读取、等待与取消；任务结算可通过 tool-jobs 转为会话通知。jobs-local 的记录与有界输出在进程内，不保证跨重启或定时语义。启动所需 controller、输出消费游标和会话归档取消均按组合核验；进程在线不能当业务任务完成。

依据：[jobs-local][jobs]与 dsh-jobs/README.zh.md；api-catalog 的 jobs 服务目录。

## #3 持久调度：schedule

schedule 提供持久提醒、六种时序选择器、管理工具与 Remote catalog；依赖 agents/sessions/tools/storageDomain/sessionController/sessionPersistence。到期交付会向所属会话投递 follow-up 触发 agent turn，具有模型成本，不是零模型后台定时器。update 按 compare-and-set 防冲突；使用前核当前组合真的满足依赖，不把“headless”名称本身当成可用或不可用证明。

需要零模型、跨重启任务时先明确现有正式入口是否覆盖；进程内 timer 与持久调度不可互称。依据：[schedule 实现][schedule]；安装 dsh-schedule 的 README/lib。

## #4 工具注册与执行：ctx.tools

优先 `ctx.tools.register(defineTool(...))`，声明 tools 服务依赖。defineTool/JSON Schema 编译面、registry 结构检查、实际 executor 的参数/输出合同是不同环节；若手写编译后形态，必须证明与当前消费者等价。工具名明确所属插件，UI、传输和领域错误分别表达。

所属会话取实际 `exec.agent.session`；没有所需 owner 就拒绝。传递并响应 exec.signal，同时在真实写入口核对象与 revision；取消不替代业务并发控制。官方 executor 会做无损 JSON 快照，undefined 等不应悄悄进入 canonical 输出；根据字段业务含义修正输出形状。主体前取消 ABORTED_BEFORE_DISPATCH、主体后 ABORTED 的边界须经对应执行路径验证。

依据：[tool-todo][todo]、安装 dsh-tools/lib/index.js:2530、2575、3109–3116、3542；不要只测直接调用插件 execute 的捷径。

## #5 持久业务数据：ctx.storageDomain

域与表名均匹配 `^[a-z][a-z0-9_]*$`；version 为非负整数，compatibleVersions 的成员小于当前 version。open 的错误顺序包括 already-open、backend-not-found、facet-unsupported、version-mismatch/malformed-medium、invalid-record；按实际码保留诊断。

表记录的 valueSchema.parse 在 open 读回持久数据时调用；put/update 不自动重复 schema 校验。业务写入口校验字段和 revision，update 在写链中读改写；拒绝的后端写入不能提前改变内存。只有已核到确实仅需 parse 的接口才可采用 duck-typed 校验器；若声明 global，其 safeParse(null) 等合同也要满足。新增表或升 version 按真实后端迁移/兼容策略决定，不套用“升版本必坏”或“永不升版本”的历史经验。

关闭时先阻止新写并等待需完成的写链，再 close；不要把文件创建当记录已写。依据：[storage-domain][storage]；安装 dsh-storage/lib/index.js:80、dsh-storage-domain/lib/index.js:61–74、257–281、356–424。

## #6 Config 与 settings

模块 Config 经 standard-schema **同步** validate；异步结果不支持。正式 Schemastery 的 type/dict/meta/toJSON/volatile 合同会被 Loader 与 settings 继续消费，不能只补一个 parse 或虚假 vendor 字符串。volatile 路径有服务端校验，普通字段变化与 live 更新的重挂载行为分别测。

当前已有 schema 驱动的 settings 客户端及分域页面，旧“只有原生配置编辑器”的限制不再作为当前前提。设置页存在不等于本插件表单已正常渲染，仍核默认值、校验、脱敏、revision、修改结果与重开。依据：[settings schema][settings-schema]、[settings-controller][controller]；安装 dsh-client-ui-settings/lib/client.js:1302、1469。

## #7 存储变更：domain/changed

成功写入后按写序更新内存并发事件，载荷含 domain/table/key/operation 和适用的新 value；监听者异常不应伪造持久写失败。事件是**进程内**能力，第二进程不会因此自动同步。storage-domain 的 invariant 伴生插件可检查事件与内存一致性；启用需核其实际组合，不以“官方有 invariant”代替本业务验证。

依据：[storage-domain][storage]与同目录 src/invariant.ts；安装 dsh-storage-domain/lib/index.js:98、216–218、lib/invariant.js:19–32。

## 后续能力检索

页面、workspace、文件、预览与扩展点按当前需求从 api-catalog、slot catalog 与官方消费者寻找，不能仅据内嵌包名承诺可直接消费。读取回执、专业业务状态或跨产品结果仍归对应业务 owner；没有正式合同就保持未接入。当前静态能力重核不关闭任何项目的 Host/GUI/真实模型待验任务。

[llm]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/llm/llm/README.zh.md
[jobs]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/jobs/jobs-local/README.zh.md
[schedule]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/schedule/schedule/src/index.ts
[todo]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/todo/tool-todo/src/index.ts
[storage]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/storage/storage-domain/README.zh.md
[settings-schema]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/settings/settings/src/schema.ts
[controller]: https://github.com/deepseek-ai/deepseek-harness/blob/639ed015397290b3745d163aafe02ffee4aa3f84/packages/api/settings-controller/src/index.ts
