# case.yaml v4.0 字段字典（唯一权威契约）

> **版本**: 4.0（2026-08-14 定稿）
> **权威声明**：本文件是 case.yaml 的唯一字段契约。new-case 模板生成、case_store 引擎校验、M4 存量迁移、case-dashboard 渲染，一律以本文为准；其他 skill 引用版本号，不复制内容。
> **上位设计**：消费项目 SuitAgent《case-dashboard 与数据真值统一方案》v1.6（§3 数据真值规范，决策 #045/#046）。

---

## 0. 设计原则

1. **状态与叙事分离**：case.yaml 只存可计算状态；案情细节在 `<案件ID>案件信息.md`（叙事文档），经 `上下文.叙事文档` 指针关联。
2. **字段准入**：每个字段必须标注消费者（dashboard / agent / lawyer / new-case / case_store），无消费者不收录。
3. **人工覆盖保护**：行级 `source: user|ai`；AI 永不覆写 source=user 的行；`生命周期状态=已结案` 仅手工标记；`程序阶段锁定=true` 时 AI 不得改写程序阶段。
4. **数据卫生**：
   - 日期一律 `YYYY-MM-DD`（模糊年份允许 `YYYY-MM`）；禁止 `2025年10月`、`待定` 等混排
   - 占位符统一 `null`，说明写进对应 `备注` 字段；禁止 `[待确认]`、`__________`、空串冒充（旧台账已存在的空串只读容忍，须用 `migrate-null-dates` 迁为 `null`）
   - 枚举值纯净不带 emoji（⭐/✅ 等由展示层添加）
   - 金额为数值（默认 CNY），不带单位、不带千分位
   - 禁止绝对路径；所有路径相对 case.yaml 所在目录
5. **行键（稳定身份）**：列表行的身份用业务键，不用数组下标——AI 重排后人工修改不错位。

| 列表 | 行键 |
| --- | --- |
| 任务 | 存储字段 `id`（task_001 递增，创建后不变） |
| 法定期限 | `类型\|名称` 复合键（不存储，派生） |
| 案件时间线 | `日期\|事件类型` 复合键 |
| 当事人（我方/对方） | `姓名\|角色` 复合键 |
| 证据索引 | `名称` |
| 摘录笔记 | 存储字段 `id`（excerpt_001 递增，创建后不变） |
| 事实主张 | 存储字段 `id`（fact_001 递增，创建后不变） |
| 邮寄跟踪 | `单号` |
| 索赔与评估 | `项目` |
| 更新历史 | 追加式，无行键 |

**状态三态**（全库统一，替代各格式旧值）：`todo` / `in_progress` / `done`。

---

## 1. 顶层结构总览（16 节 × 层级 × 消费者）

层级说明：**core** = 一切业务领域通用；**对抗性** = 诉讼及商标异议/专利无效等对抗性非诉通用；**litigation** = 诉讼专用（非诉项目这些节为空或省略）。

| 顶层节 | 类型 | 层级 | 消费者 |
| --- | --- | --- | --- |
| meta | map | core | 全部 |
| 案件基本信息 | map（含 关联案件[]） | core | dashboard、lawyer |
| 当事人与代理 | map（含三个列表） | core | agent、lawyer |
| 法定期限 | list | 对抗性 | dashboard、agent |
| 任务 | list（**唯一任务真源**） | core | 全部 |
| 案件时间线 | list | core | dashboard、lawyer |
| 开庭与听证 | list | litigation | dashboard、lawyer |
| 邮寄跟踪 | list（行键=单号） | core | dashboard、agent |
| 摘录笔记 | list（行键=id） | core | agent、lawyer |
| 事实主张 | list（行键=id） | core | agent、lawyer |
| 证据索引 | list | 对抗性 | agent |
| 费用信息 | map（支出 + 索赔列表） | core | lawyer |
| 争议焦点与法律研究 | map（两个索引列表） | litigation | agent、dashboard |
| 审级记录 | list | litigation | dashboard、lawyer |
| 工时统计 | map（仅聚合） | core | lawyer |
| 上下文 | map（相对路径指针） | core | agent |
| 扩展信息 | map（类型档案插件容器） | core | 按 profile |
| 同步 | map | core | case_store |
| 更新历史 | list（追加式） | core | 审计 |

---

## 2. 字段字典

### 2.1 meta

| 字段 | 类型 | 必填 | 说明 / 枚举 | 消费者 |
| --- | --- | --- | --- | --- |
| 模板版本 | str | ✅ | 固定 `"4.0"` | case_store |
| 业务领域 | enum | ✅ | `诉讼\|商标\|专利\|咨询\|其他非诉`——类型档案路由键（§7），决定哪些节生效、扩展信息里挂哪个 profile | 全部 |
| 案件短码 | str | ✅ | 6 位 `YYMMNN` + 可选 `-后缀`（同日多案/一案拆分用，如 `260101`、`250609-A`），与目录名前缀一致——终结"案件标识/编号/案号"三词踩踏（DEC-009：日期前缀是建档日期非唯一 ID，撞车时加字母后缀） | 全部 |
| 目录标识 | str | ✅ | 案件目录名全称 | new-case、case_store |
| 律所案号 | str\|null | | 律所内部编号 | lawyer |
| 法院案号 | str\|null | | `(2026)苏XXXX民初XXXX号` 格式；立案前为 null | dashboard、lawyer |
| 创建日期 | date | ✅ | 律所建档日 | lawyer |

### 2.2 案件基本信息

| 字段 | 类型 | 必填 | 说明 / 枚举 | 消费者 |
| --- | --- | --- | --- | --- |
| 案件名称 | str | ✅ | 全称（如"张三与李四民间借贷纠纷案"） | 全部 |
| 案由 | str | ✅ | 如"共有纠纷" | dashboard、agent |
| 案件类型 | enum | ✅ | `民事\|刑事\|行政\|执行\|仲裁` | dashboard |
| 管辖法院 | str\|null | | | lawyer |
| 生命周期状态 | enum | ✅ | `委托洽谈\|进行中\|已结案`；**已结案仅手工标记，任何自动写回不得设置或清除** | dashboard、lawyer |
| 程序阶段 | enum | ✅ | 诉讼：`诉前准备\|一审\|二审\|再审\|执行\|仲裁`，刑事加 `侦查\|审查起诉`；非诉领域的阶段枚举由其类型档案定义（§7）；解析顺序：锁定值 > 手填值 > 规则推断（由时间线事件推断） | dashboard、agent |
| 程序阶段锁定 | bool | ✅ | 默认 false；true 时 AI 不得改写程序阶段 | case_store |
| 律所立案日期 | date | ✅ | | lawyer |
| 法院立案日期 | date\|null | | | dashboard |
| 预计结案 | date\|null | | | lawyer |
| 标的额 | number\|null | | 数值 CNY | dashboard、lawyer |
| 标的额备注 | str\|null | | 计算口径等说明 | lawyer |
| 关联案件[] | list | | 跨案关联（行键=案号或目录）：`{关系: 前置案件\|后续案件\|子案件\|平行程序, 案号或目录: str, 说明: str, source}`（材料盘点确认：前置案件判决作证据、撤诉后另诉、并行调解子程序均为真实形态） | agent、dashboard |

### 2.3 当事人与代理

我方当事人[] / 对方当事人[]，行键 `姓名|角色`：

| 字段 | 类型 | 必填 | 说明 | 消费者 |
| --- | --- | --- | --- | --- |
| 姓名 | str | ✅ | | agent、lawyer |
| 角色 | str | ✅ | 原告/被告/第三人/申请人/被申请人… | agent |
| 类型 | enum | ✅ | `自然人\|法人\|非法人组织` | agent |
| 证件号码 | str\|null | | 本地档案持有；**绝不入 skill/仓库** | lawyer |
| 联系方式 | str\|null | | | lawyer |
| 住址 | str\|null | | | lawyer |
| 法定代表人 / 职务 | str\|null | | 法人时用 | lawyer |
| 扩展信息 | map | | 领域自由扩展：`与死者关系`、`与患者关系`、`继承人顺序` 等 | agent |
| source | enum | ✅ | `user\|ai` | case_store |

律师[]：姓名（✅）、角色（`主办律师|协办律师`）、执业证号、所属律所、source。

其他诉讼参与人[]（行键 `姓名|角色`）：`{姓名: str✅, 角色: str✅（第三人/对方代理人/鉴定人/证人等）, 备注: str|null, source}`——覆盖材料盘点中真实出现的追加第三人、对方代理律师（判决书/传票所载）。

### 2.4 法定期限（list，v3.0 按名索引 dict → 列表化）

| 字段 | 类型 | 必填 | 说明 | 消费者 |
| --- | --- | --- | --- | --- |
| 类型 | enum | ✅ | `应诉\|举证\|上诉\|执行\|诉讼时效\|其他` | dashboard |
| 名称 | str | ✅ | 展示名（如"上诉期限"；同类型多审级用名称区分，如"二审举证期限"） | dashboard |
| 天数 | number\|null | | 法定天数；跨年期限换算为天（不再 days/years 并存） | agent |
| 起算日期 | date\|null | | Scheduler 计算后落盘 | agent |
| 截止日期 | date | ✅ | 告警基准 | dashboard |
| 状态 | enum | ✅ | 三态 | dashboard |
| 法律依据 | str\|null | | 条文与起算规则原文（如"民诉法第171条，判决送达之日起15日"） | agent |
| 来源文件 | str\|null | | 相对路径——期限所依据的文书（传票/判决书等），看板可一键打开（M6-2，可选） | dashboard |
| 抵消标记 | str\|null | | 后续文书使本期限失效时填写原因（如"已由某解除裁定抵消"）；**非 null 时告警不再显示** | dashboard |
| source | enum | ✅ | | case_store |

新登记期限的截止日期与非空起算日期必须为实际存在的 `YYYY-MM-DD`；合法的存量月级日期仅保留并警示待核，不自动补日。通用写入和校验拒绝无效日历日期。`show` 的派生字段 `日期待核` 表示活动期限不能计算剩余天数，此时 `告警=null`，不是已无期限或正常；`list` 单列 `待核期限`。法定天数、送达事实及法律依据仍需人工核验。

旧台账把日期占位符写成空串（`起算日期: ""`）时按占位符对待：`起算日期` 空串只读容忍并告警待迁移，`set-fields` 只改备注等写入照常可用，写入路径则拒绝新空串（占位符写 `null`）；`截止日期` 是必填字段，空串仍报错并须人工补录，不自动迁移。迁移命令 `migrate-null-dates` 只改占位符，并在 `更新历史` 留审计记录。

### 2.5 任务（list，唯一任务真源）

| 字段 | 类型 | 必填 | 说明 | 消费者 |
| --- | --- | --- | --- | --- |
| id | str | ✅ | 新行 `task_NNN` 递增；合法旧台账可保留既有非 `task_NNN` ID，创建后不变（行键） | 全部 |
| 名称 | str | ✅ | | 全部 |
| 状态 | enum | ✅ | 三态 | dashboard |
| 优先级 | enum | ✅ | `high\|medium\|low` | dashboard |
| 截止日期 | date\|null | | | dashboard |
| 负责人 | str\|null | | 律师名或 agent 名（DocAnalyzer 等） | agent |
| 描述 | str | ✅ | 一句话；长说明进叙事文档 | 全部 |
| 关联文件 | str\|null | | 相对案件根目录的路径（如 `06 - 📝 法律文书/xxx.docx`）——看板/待办流 📄 一键打开对应文书（M6-2，可选） | dashboard |
| 关联摘录 | str\|null | | 经 `add-excerpt-task` 登记时记录来源摘录编号（如 `excerpt_001`）；其余任务为空或不出现 | agent |
| 导入来源 | object\|null | | 经人工确认的材料任务可选记录：`key`（64 位小写十六进制幂等键）、`fingerprint`（确认的来源与任务字段规范化摘要）、`path`（案件根相对来源路径）、`sha256`（来源文件字节摘要）、`page`（原文页码正整数或 null）；从摘录登记时另含 `excerptId`，手工主张无来源时不含 `path`/`sha256`/`page`。同键同摘要重试返回原任务；不同摘要拒绝。不得据此覆盖律师后续修改。 | case_store |
| source | enum | ✅ | | case_store |

**材料任务登记接口。** 仅在用户已核对原件与任务时向 `case_store.py import-material-task --root <绝对案库>` 的标准输入发送一个 JSON 对象，包含：

- `directory` 为案库下的案卷目录名。 `expectedRevision` 为案件台账原始字节的 SHA-256。
- `source` 包含 `relativePath`、`sha256`，可选正整数 `page`。台账及随写入刷新的视图不可作为原件。
- `task` 包含 `title`，可选 `owner`、`deadline`。日期用 `YYYY-MM-DD`，未确认则留空。
- `importKey` 是 64 位小写十六进制稳定键。 `confirmed` 须为 `true`。

成功经标准输出返回 `status`（`created` 或 `existing`）、`taskId` 和当前 `contentRevision`。失败经标准错误返回 `code`，例如 `SOURCE_CHANGED`、`REVISION_CONFLICT`、`IMPORT_CONFLICT`。收到 `WRITE_MISMATCH` 时先读取台账对账，确认实际是否已写入。同键同内容重试可跨台账修订读回已有任务。

**任务完成确认接口。** 仅在用户已确认完成后向 `case_store.py complete-task --root <绝对案库>` 的标准输入发送一个 JSON 对象，字段固定为：

- `directory` 为案库下的案卷目录名。 `expectedRevision` 为案件台账原始字节的 SHA-256。
- `taskId` 为任务行现有 ID；不按标题匹配，合法旧台账可使用非 `task_NNN` ID。 `confirmed` 须为 `true`。

成功经标准输出只返回 `status`（`completed` 或 `existing`）、`taskId` 和当前 `contentRevision`。原状态为 `todo` 或 `in_progress` 时改为 `done`，来源、导入位置和其余行不变；匹配修订下的 `done` 无写返回 `existing`。未知状态或同号重复返回 `TASK_NOT_WRITABLE`，缺行返回 `TASK_NOT_FOUND`，旧修订返回 `REVISION_CONFLICT`，闭案返回 `CASE_CLOSED`。错误经标准错误返回 `code`。收到未知回执时先重扫同一台账确认状态；旧修订不得盲重试。

**庭期变更确认接口。** 仅在用户已对照传票或通知原件并确认后，向 `case_store.py change-hearing --root <绝对案库>` 的标准输入发送一个 JSON 对象，字段固定为：

- `directory`、`expectedRevision`、`confirmed` 的含义同上。`changeKey` 为调用方生成的 64 位十六进制幂等键。
- `action` 为 `reschedule`（改期）、`add`（另排一场）或 `cancel`（取消本场）。`locator` 为现有行键 `日期|类型|次序`，改期和取消必填；另排须为空。
- `hearing` 为要写入的 `日期`、`时间`、`类型`、`地点`、`法庭`、`事项`、`来源文件` 子集，取消时须为空对象。改期不得改变类型，次序保持不变；另排在同类型内取下一个次序。
- `basis` 可为空，或为 `{relativePath, sha256, page?}`，指向案内经核对的依据原件。写入确认前在锁内核对原件摘要。改期或另排的来源文件取自本次依据；没有依据时清空来源路径，之前的来源路径保留在历史中。

成功只返回 `status`（`changed` 或 `existing`）、`action`、变更后的 `locator` 和当前 `contentRevision`，另以 `viewsSynced` 表示已有派生视图的刷新结果。同键同内容重试返回 `existing`，不改台账并重试视图刷新。同键不同内容返回 `IMPORT_CONFLICT`，另排的同内容不同键返回 `DUPLICATE_CANDIDATE`。缺行返回 `HEARING_NOT_FOUND`，重号或改到已有行键返回 `HEARING_AMBIGUOUS`，已进行、已取消或未知非空状态的行返回 `HEARING_NOT_WRITABLE`，旧卷缺状态的行须经用户明确确认才可变更，改类型返回 `HEARING_TYPE_LOCKED`，依据原件变化返回 `SOURCE_CHANGED`。待办、期限与时间线一律不动。

**庭期变更后的逐项待办复核。** 用户逐条确认后，向 `case_store.py review-hearing-task --root <绝对案库>` 发送 stdin JSON；字段必须且只能为 `directory`、`expectedRevision`、`changeKey`、`taskId`、`taskFingerprint`、`reviewKey`、`decision`、`note`、`confirmed`。其中 `expectedRevision`、`changeKey`、`taskFingerprint`、`reviewKey` 均为 64 位小写十六进制；`changeKey` 指向唯一、由用户确认的该庭期最新一条 `reschedule` 或 `cancel` 历史，`taskId` 精确指向唯一 `todo` 或 `in_progress` 任务。`decision` 为 `keep` 或 `needs-adjustment`，`note` 为 0–500 个 Unicode 字符的字符串，需调整时须含非空白字符；`confirmed` 必须为 true。律师可选择任何符合条件的待办，不按标题或日期推断关联。

`taskFingerprint` 是以下数组紧凑 JSON（UTF-8，Unicode 原样输出，无额外空格）的 SHA-256：`[id, 名称, 状态, 截止日期, 负责人, 关联文件, 描述, 优先级, source, 导入来源.key, 导入来源.path, 导入来源.fingerprint, 导入来源.sha256, 导入来源.page]`。前 13 项字符串逐字保留，日期或日期时间转 ISO 字符串，其他类型为 null；最后一项仅为 1 至 9007199254740991 的安全整数（含值相同的整数型浮点数，如 YAML 的 2.0），统一按整数编码，否则为 null。调用方应基于读取台账时得到的相同日期语义先转 ISO 字符串。如任务已有合法的 `任务版本`（64 位小写十六进制），在数组末尾追加该字符串；已进入庭期复核或调整历史的任务实际字段变化时，共用写入路径推进该版本，含旧版状态命令及允许的整表写入。未变更的任务不推进版本。JavaScript 使用 `JSON.stringify` 和 UTF-8 SHA-256；以下对已将日期转换为 ISO 字符串的任务同构：

```js
const src = task['导入来源'] && typeof task['导入来源'] === 'object' && !Array.isArray(task['导入来源']) ? task['导入来源'] : {};
const fields = ['id','名称','状态','截止日期','负责人','关联文件','描述','优先级','source'];
const values = [...fields.map(k => task[k]), src.key, src.path, src.fingerprint, src.sha256].map(v => typeof v === 'string' ? v : null);
values.push(Number.isSafeInteger(src.page) && src.page > 0 ? src.page : null);
if (typeof task['任务版本'] === 'string' && /^[a-f0-9]{64}$/.test(task['任务版本'])) values.push(task['任务版本']);
const fingerprint = createHash('sha256').update(JSON.stringify(values), 'utf8').digest('hex');
```

复核以 `{reviewKey, taskId, taskFingerprint, decision, note, confirmedBy: 'user', date, previousRevision, taskAdjustmentKey}` 追加到该变更的 `taskReviews`；保留旧记录，**不更改任务、任务状态或期限**。任务变化后旧指纹不代表当前确认，可用新键和新指纹重新确认。taskAdjustmentKey 固定复核时的最近调整键（没有调整时为 null）；复核须与当前最近调整键一致，即使字段改回原值也必须重新复核。旧复核缺该字段按 null 解释。同一 `reviewKey` 与同一变更、任务、指纹、决定和备注重试返回 `existing` 且不写台账；内容冲突返回 `IMPORT_CONFLICT`。成功返回 `status`（`recorded` 或 `existing`）、`changeKey`、`taskId`、`taskFingerprint`、`reviewKey`、`contentRevision`、`viewsSynced`；重试会尝试恢复派生视图。旧修订或指纹不匹配返回 `REVISION_CONFLICT`，不存在的变更或任务返回 `HEARING_NOT_FOUND` 或 `TASK_NOT_FOUND`，旧变更/不适用变更返回 `HEARING_NOT_WRITABLE`，重复任务 ID 或不可复核状态返回 `TASK_NOT_WRITABLE`，其他错误沿用现有接口。收到 `WRITE_MISMATCH` 时先对账，不盲目重试不同键。

**人工确认调整待办字段。** 向 `case_store.py update-task-details --root <绝对案库>` 的标准输入发送 JSON，必须且只能包含 `directory`、`expectedRevision`、`taskId`、`taskFingerprint`、`adjustmentKey`、`fields`、`note`、`hearingReview`、`confirmed`。修订、指纹和幂等键为 64 位小写十六进制；指纹算法同上；`confirmed` 必须为 true。`fields` 非空，只能包含 `deadline` 和 `owner`：截止日期为有效 `YYYY-MM-DD` 或 null，负责人为 1–80 字符、无首尾空白或控制字符的字符串或 null；不传字段保留原值，显式 null 清空，至少一项实际变化。`note` 为 0–500 字符字符串。旧的月级日期在未选择时保持原值。

`hearingReview` 可以为 null；如提供则必须是 `{changeKey, reviewKey}`，两个键均为 64 位小写十六进制，须指向当前该庭期最新的用户确认改期或取消记录，以及该变更下此任务最新的、唯一键对应的 `needs-adjustment` 用户复核；复核指纹必须与当前任务一致。普通待办可不关联复核；不得据名称或日期推断关联。

目标任务行追加 `调整历史`，每项包括 `{adjustmentKey, fields, previous, next, taskFingerprint, resultingFingerprint, hearingReview, note, confirmedBy, date, previousRevision}`。`previous` 和 `next` 均为 `{deadline, owner}`，日期按 ISO 字符串记录，未选择字段保留实际原值；`confirmedBy` 为 `user`。不改变任务状态、材料、其他行、法定期限或时间线。存在调整历史时禁止 `set-fields` 整体替换任务列表，旧专用命令仍可操作并保留历史。

成功返回 `status`（`changed` 或 `existing`）、`taskId`、`adjustmentKey`、`previousFingerprint`、`resultingFingerprint`、`contentRevision`、`viewsSynced`。同键、同任务、字段、备注、指纹和复核关系重试返回 `existing`，不写台账并尝试修复已有视图；同键不同内容返回 `IMPORT_CONFLICT`。旧版本或指纹返回 `REVISION_CONFLICT`；任务不存在返回 `TASK_NOT_FOUND`，重复 ID 或不可操作状态返回 `TASK_NOT_WRITABLE`；闭案返回 `CASE_CLOSED`；缺失庭期变更返回 `HEARING_NOT_FOUND`，失效复核关系返回 `HEARING_NOT_WRITABLE`，重复复核键返回 `IMPORT_CONFLICT`。非法输入或无实际变化返回 `INVALID_REQUEST`。其他安全路径及写后回读错误沿用已有接口。接到未知回执可用原键和原请求重试；`WRITE_MISMATCH` 先对账。

### 2.6 案件时间线（list）

| 字段 | 类型 | 必填 | 说明 | 消费者 |
| --- | --- | --- | --- | --- |
| 日期 | date | ✅ | 精确到日；仅知年份用 `YYYY-MM` | dashboard |
| 事件类型 | enum | ✅ | `律所立案\|法院立案\|起诉\|送达\|答辩\|举证\|开庭\|判决\|调解\|执行\|鉴定\|其他` | dashboard、agent（阶段推断依据） |
| 事项 | str | ✅ | 一句话描述 | lawyer |
| 重要程度 | int | ✅ | 1–3（3 最高；展示层转 ⭐） | dashboard |
| 来源文件 | str\|null | | 相对路径（如 `08 - 🏛️ 法院送达/xxx.pdf`） | agent |
| 状态 | enum | ✅ | 三态（未发生已登记的预期节点用 todo） | dashboard |
| source | enum | ✅ | | case_store |

### 2.7 证据索引（list，明细留 05 目录）

| 字段 | 类型 | 必填 | 说明 | 消费者 |
| --- | --- | --- | --- | --- |
| 名称 | str | ✅ | 行键 | agent |
| 类型 | enum | ✅ | `书证\|物证\|视听资料\|电子数据\|证人证言\|鉴定意见\|勘验笔录` | agent |
| 来源 | str\|null | | 原告提供/法院调取/被告提交… | agent |
| 证明目的 | str | ✅ | | agent |
| 状态 | enum | ✅ | todo=待收集 / done=已收集 | dashboard |
| 目录位置 | str\|null | | 相对路径 | agent |
| 取证方式 | str\|null | | 时间戳/录屏/公证/公证码等（可信时间戳 .tsa、批量取证截图为真实形态） | agent |
| source | enum | ✅ | | case_store |

### 2.8 费用信息（二域：支出成本 + 索赔评估）

**支出**（map）：`律师费 / 诉讼费 / 鉴定费 / 其他费用`，每项 `{金额: number|null, 状态: 已确定|待确定}`；律师费另含 `计费方式: 固定|风险|阶段`（风险代理、分阶段收费为真实形态）——终结对象/扁平串/markdown 表三种结构并存。

**索赔与评估**（list，医疗损害等索赔导向案件用，行键 `项目`）：项目（✅）、金额（number|null）、计算方式（str|null）、备注（str|null）。

### 2.9 争议焦点与法律研究（仅索引，叙事留案件信息.md）

- **争议焦点**[]：名称（✅，行键）、状态（三态：todo 待识别 / in_progress 分析中 / done 已分析）
- **法律研究**[]：主题（✅，行键）、状态（三态）

### 2.10 工时统计（聚合 + 工作记录明细）

| 字段 | 类型 | 说明 | 消费者 |
| --- | --- | --- | --- |
| 总工时 | number | 全部工作记录时长之和（小时；由 log-work 维护，勿手改） | lawyer、dashboard |
| 工作记录[] | list | **结构化工时真值**：`{日期: date✅, 时长: number\|null✅（小时；`null`=待律师补录，AI 不得臆造时长，总工时不计入）, 内容: str✅, 律师: str\|null, 关联任务: task_id\|null, 关联文件: str\|null, source}`——计费依据与"何时做了什么"的机器可读落点；**AI 协作完成的工作在收尾时经 log-work 自动记录**（内容/产出文书/关联任务自动携带）；`工时记录.md` 仅为手工便签/打印件，不承担真值 | lawyer、dashboard |

> 工作记录行键 = `日期|内容`；新增经 `log-work` 命令（自动重算总工时）。

### 2.11 上下文（指针，全部相对路径）

| 字段 | 类型 | 说明 | 消费者 |
| --- | --- | --- | --- |
| 叙事文档 | str | `../案件信息.md`（DEC-011/012：固定名无编号前缀，案件根目录） | agent |
| 工时记录 | str\|null | `工时记录.md`（与 case.yaml 同在 00 目录） | agent |
| 关键报告 | list[str] | 02/10 目录代表产出相对路径 | agent |

### 2.12 同步

| 字段 | 类型 | 说明 | 消费者 |
| --- | --- | --- | --- |
| 最后同步时间 | datetime | case_store 最后一次写入时间 | case_store |
| 材料指纹 | str\|null | 案件目录 mtime:size 聚合指纹（M6 审计用；Phase 1 可为 null） | case_store |
| 状态过期 | bool | 材料变更而状态未更新时置 true（看板黄点提示；不强制改值） | dashboard |

### 2.14 审级记录（litigation，行键 = 审级）

一案跨多审级时每审级一行（借鉴 CaseBoard case_instances 的简化）：`{审级: enum✅（一审|二审|再审|执行|仲裁）, 法院案号: str|null, 承办法官: str|null, 法院联系方式: str|null, 立案日期: date|null, 结案日期: date|null, 结案方式: str|null（判决|调解|撤诉|裁定）, source}`。meta.法院案号 为**当前审级案号**的快捷方式，二者不一致时以本表为准；法官/助理/书记员、法院电话（判决书与传票中的真实信息）落此表。

### 2.15 开庭与听证（litigation，行键 = 日期|类型|次序）

`{日期: date✅, 时间: str|null（HH:MM）, 类型: enum✅（开庭|听证|谈话|质证）, 地点: str|null, 法庭: str|null, 事项: str✅, 次序: int|null（第几次）, 来源文件: str|null, 状态: enum✅（todo=已排期未开|done=已进行|cancelled=已取消）, 变更历史: list|null, source}`——材料盘点确认：多轮庭审跨月进行、听证传票含完整时间/地点/法庭号为真实形态；M5 月历视图的直接数据源。时间线仍记一条对应事件（事件类型=开庭），明细在本表。

改期后行键随日期变化，旧行键不能再定位。经确认接口写入的变更在该行 `变更历史` 追加一条 `{key, fingerprint, action, previousLocator, previous, basis, previousRevision, confirmedBy, nextLocator, date}`，`previous` 保存变更前的日期、时间、地点、法庭、事项、次序、状态和来源文件。已有变更历史的庭期表不得用 set-fields 整表覆盖。`cancelled` 只表示本场取消，不完成任何待办，也不再接受改期或取消。

### 2.16 扩展信息（core，类型档案插件容器）

```yaml
扩展信息: {}        # 非诉/领域插件的命名空间，如：{商标: {申请号: ..., 类别: [...], 续展截止: ...}, 专利: {...}}
```

规则见 §7：容器机制现在定型，具体字段**惰性定义**（某类非诉项目实际接入时才立档案，遵循字段准入原则）。litigation 案件此节保持空 map 或省略。

### 2.17 邮寄跟踪（list，行键 = 单号）

寄件交割的结构化真值（EMS/顺丰等庭审材料邮寄）；轨迹查询凭证 PDF 落 08 目录，本表只存状态与指针。`{单号: str✅（行键，案件内唯一）, 承运商: enum✅（ems|sf|other）, 内容: str|null（内装材料）, 寄出日期: date|null, 寄件人: str|null, 收件方: str|null, 状态: enum✅（pending 已下单待揽收 | in_transit 在途 | signed 签收 | abnormal 退回/滞留等异常）, 最新轨迹: str|null（最近一条轨迹摘要）, 签收日期: date|null, 凭证文件: list[str]（下单截图/轨迹水印 PDF 相对路径，追加式）, source}`。

- `签收日期` 保存已记录的历史签收节点；后续状态纠正（如签收后退回为 abnormal）不自动删除该日期。它不单独证明当前状态，调用方仍须核对最新轨迹。
- 日期须为有效的 `YYYY-MM-DD`；单号保留字符串（含前导零）。凭证路径不得为绝对路径、上级目录或经符号链接逃逸案件目录。
- `source=user` 仅允许 `--actor user` 更新。`set-fields` 拒绝邮寄跟踪整表替换，避免误清空或绕过行保护。
- 登记经 `add-mailing`，更新经 `set-mailing`（单号定位；`--signed` 自动置状态 signed）；勿用 set-fields 整体替换本表。
- 时间线仍记一条对应事件（事件类型=举证/送达），明细在本表；两处由 agent 收尾流程同步维护。
- 查询留痕流程见 express-tracking skill（浏览器自动化官网查询 → 带时间戳+URL 水印 PDF）。

### 2.18 更新历史（追加式）

`{日期: date, 操作者: str（case_store/律师名/agent 名）, 动作: str, 细节: str}`——统一五种旧字段集（action/更新原因/备注/版本 语义并入 动作/细节）。

### 2.19 摘录笔记（list，行键 = id）

阅卷时框选或手工录入的引句，连同原件摘要、页码和可核位置随卷保存。本节只存引句与指针，是索引而非叙事：`{id: str✅（excerpt_001 递增）, 引句: str✅（≤2000 字，无首尾空白，可含换行/制表）, 来源: map|null✅, 笔记: list✅（追加式）, source: enum✅, 创建日期: date✅, 导入来源: {key, fingerprint}✅}`。

- `来源` 为 `{path: str（案件内相对路径）, sha256: str（原件 SHA-256）, page: int|null（PDF 必填）, offset: int|null（引句在该页文字层中的字符位置）, textSha256: str|null（该页文字层摘要，与 offset 同有同无）}`。手工录入的引句带 path/sha256/page 但 offset/textSha256 为 null；没有任何来源的手工主张 `来源` 为 null，由消费方标明**来源待补**。
- `笔记` 行为 `{key: str（64 位十六进制幂等键）, 日期: date, 内容: str（≤2000 字）}`，只追加，不改原文。`source=user` 由律师确认接口写入。
- 本节只由 `save-excerpt`（保存）与 `note-excerpt`（追加笔记）写入（均为 stdin JSON，带修订与幂等键），原件摘要在锁内与实际文件核对。同一来源位置的同一引句只保留一条；同键重试无写回读，内容不同报冲突。`set-fields` 一律拒绝本节（含空表），旧卷没有本节时视为空，无需迁移。
- `offset` 的字符计数以消费方的文字层为准，脚本只校验范围不解释；读回时由消费方用同版原件的该页文字重新核对位置。

### 2.20 事实主张（list，行键 = id）

从摘录归纳的一条主张及其与摘录的关联：`{id: str✅（fact_001 递增）, 主张: str✅（≤2000 字）, 关联摘录: list[str]✅（不重复的摘录编号，与关联历史一致）, 关联历史: list✅（{key, excerptId, 日期}，key 为 64 位十六进制幂等键、全节唯一）, source: enum✅, 创建日期: date✅, 导入来源: {key, fingerprint}✅}`。陈述方、时间精度、是否争议与修订历史另行约定；本节不替代叙事文档。

- 保存经 `save-fact`（主张 + 已存在的摘录编号，同一主张关联同一组摘录只保留一条；`save-fact` 落库时摘录按编号排序，指纹对顺序不敏感；关联历史键由事实键与摘录编号派生），追加关联经 `link-fact`（一次一条，尾部追加，不重排；`linkKey` 为调用方自选的稳定键；追加关联不更改原保存请求的 `导入来源.fingerprint`，同键同原请求可无写回读；另按当前主张与完整摘录集合判断异键重复，因此扩链后再以同主张同全量摘录保存仍判重复）。两条路径在「同键重放」或「该摘录已关联」时不写入，因而不受 `CASE_CLOSED` 与 `REVISION_CONFLICT` 约束；已关联时回 `existing` 并回显台账持有的键且附 `alreadyLinked: true`，消费方不得把 `existing` 当作自己见过该键的证明。两者只动本节，摘录、待办、期限与庭期不变。`set-fields` 一律拒绝本节，旧卷没有本节时视为空。
旧实现已在扩链时覆盖的原始保存指纹不自动恢复或猜测；此类旧请求若与已存指纹不一致仍报 `IMPORT_CONFLICT`，需基于原确认回执另行核对。本次修复不改既有案卷。

- 从摘录登记待办经 `add-excerpt-task`：新增一条 `todo` 任务，`关联摘录` 记摘录编号，`关联文件` 与 `导入来源`（含 `excerptId`）指向摘录的原件，手工主张无来源时两者为空；不改摘录，不完成任何任务。同一摘录同一组任务字段只登记一条。

---

## 3. v3.0 → v4.0 章节处置表（模板升级与 B 类直迁依据）

| v3.0 章节 | v4.0 处置 |
| --- | --- |
| 案件基本信息（含当事人信息、费用信息） | 拆分为 案件基本信息 / 当事人与代理 / 费用信息；标识四分、状态二分 |
| 案件时间线.关键节点 | 案件时间线（字段统一，日期规范化） |
| 法定期限管理（按名 dict） | 法定期限 list（补起算日期/天数/法律依据/抵消） |
| （无） | **新增 任务**（吸收独立 待办事项.md，其降级为视图说明） |
| 争议焦点与法律研究 | 保留为索引（争议焦点列表/法律研究摘要/法条检索/判例研究 → 状态归并三态；细节留叙事文档） |
| 工时统计（目标制/分类统计） | 精简为 总工时 聚合；明细留工时记录.md |
| 工作记录摘要 / 进展摘要 | **删除**（派生视图，由 dashboard 聚合生成，不落库） |
| 风险预警 | **删除**（由期限数据实时派生：逾期红/临期橙） |
| 案件文档状态 | **删除**（由文件系统扫描派生） |
| 项目管理（里程碑/预算跟踪） | 里程碑→任务+时间线；预算跟踪→费用信息 |
| 更新历史 | 保留，字段统一四元组 |
| 说明块 | **删除**（元信息由 meta + 本契约承担） |

---

## 4. 存量格式 → v4.0 映射要点（M4 迁移依据）

| 来源 | 关键映射 |
| --- | --- |
| A（v2.1.0 英文） | case_name→案件名称；case_status→生命周期状态；current_stage→程序阶段；tasks[]→任务（id 直接沿用）；legal_deadlines→法定期限（补类型归类）；important_dates→案件时间线（category→事件类型尽力映射）；双 yaml 案件（A 类特有）先合并再映射 |
| B（v3.0 中文） | 按 §3 处置表直迁；时间线节点 执行状态→任务/时间线状态（优先映射已有状态） |
| C（自创中文） | 工作进度三列表→任务（列表归属即状态）；诉讼时效→法定期限（类型=诉讼时效）；证据清单→证据索引；费用评估.预计赔偿/律师费方案→索赔与评估；案件关键事实→叙事文档（不进 yaml） |
| D（markdown） | 任务清单 checkbox→任务；时间线表→案件时间线（日期规范化）；诉讼请求/主要证据→叙事文档/证据索引 |
| none | 仅生成 meta + 案件基本信息 骨架，basic_info 标"待律师/AI 补充" |

迁移安全：`--dry-run` 输出前后 diff；原文件改 `.legacy` 归档不删；迁移前 git tag。

---

## 5. 校验规则（case_store validate 依据）

1. 必填字段齐全且类型正确；枚举值在 §2 定义范围内
2. 所有日期匹配 `^\d{4}-\d{2}(-\d{2})?$`；任务截止日期、案件时间线日期、庭期及法定期限的截止日期与非空起算日期还须为实际日历日期；任务与时间线可保留合法月级日期，庭期须为日级日期；`add-task --deadline` 若传值须为日级日期；合法月级存量日期提示待核；旧台账 `起算日期` 空串按占位符容忍并告警待迁移，非法日历日期仍拒绝。金额为数值
3. 每个列表行含合法 source；任务 id 全局唯一
4. `程序阶段锁定=true` 时记录最后修改者为 user
5. 无绝对路径（`^/` 或盘符开头即报错）
6. 生命周期状态=已结案 的案件：提示确认（只应经手工操作产生）
7. 摘录笔记：id 格式且唯一、引句非空、来源结构合法（PDF 带页码、offset 与 textSha256 同有同无）、笔记 key 全节唯一、导入来源完整
8. 事实主张：id 格式且唯一、主张非空、关联摘录为不重复的摘录编号且与关联历史一致、关联历史 key 全节唯一、导入来源完整

---

## 6. 最小完整示例

```yaml
模板版本: "4.0"
meta:
  案件短码: "260101"
  目录标识: "260101 张三与李四民间借贷纠纷"
  律所案号: null
  法院案号: null
  创建日期: "2026-01-01"
案件基本信息:
  案件名称: "张三与李四民间借贷纠纷案"
  案由: "民间借贷纠纷"
  案件类型: "民事"
  管辖法院: "某某市某某区人民法院"
  生命周期状态: "进行中"
  程序阶段: "诉前准备"
  程序阶段锁定: false
  律所立案日期: "2026-01-01"
  法院立案日期: null
  预计结案: null
  标的额: 500000
  标的额备注: "借款本金及利息"
当事人与代理:
  我方当事人:
    - 姓名: "张三"
      角色: "原告"
      类型: "自然人"
      证件号码: null
      联系方式: null
      住址: null
      法定代表人: null
      扩展信息: {}
      source: "user"
  对方当事人:
    - 姓名: "李四"
      角色: "被告"
      类型: "自然人"
      证件号码: null
      联系方式: null
      住址: null
      法定代表人: null
      扩展信息: {}
      source: "user"
  律师:
    - {姓名: "杨卫薪", 角色: "主办律师", 执业证号: null, 所属律所: null}
法定期限: []
任务:
  - id: "task_001"
    名称: "起草起诉状"
    状态: "in_progress"
    优先级: "high"
    截止日期: null
    负责人: "Writer"
    描述: "借款返还之诉"
    source: "ai"
案件时间线:
  - {日期: "2026-01-01", 事件类型: "律所立案", 事项: "接受委托建档", 重要程度: 2, 来源文件: null, 状态: "done", source: "user"}
证据索引:
  - {名称: "借款合同", 类型: "书证", 来源: "原告提供", 证明目的: "借贷关系成立", 状态: "done", 目录位置: "05 - 📎 证据材料/", source: "user"}
费用信息:
  支出:
    律师费: {金额: null, 状态: "待确定"}
    诉讼费: {金额: null, 状态: "待确定"}
    鉴定费: {金额: null, 状态: "待确定"}
    其他费用: {金额: null, 状态: "待确定"}
  索赔与评估:
    - {项目: "借款本金", 金额: 500000, 计算方式: null, 备注: null}
争议焦点与法律研究:
  争议焦点:
    - {名称: "利息约定效力", 状态: "in_progress"}
  法律研究: []
工时统计: {总工时: 0}
上下文:
  叙事文档: "../案件信息.md"
  工时记录: null
  关键报告: []
同步: {最后同步时间: "2026-08-14T22:00:00", 材料指纹: null, 状态过期: false}
更新历史:
  - {日期: "2026-08-14", 操作者: "new-case", 动作: "创建档案", 细节: "v4.0 模板生成"}
```

> 注：示例中顶层 `模板版本` 与 `meta` 分立仅为示意——实现时 `模板版本` 归入 meta 首字段（见 §2.1），yaml 键序以 new-case 模板为准。

---

## 7. 类型档案（Profile）与非诉扩展机制

**问题**：律师业务不止诉讼（new-case 已有 商标/专利/咨询 预设），但各领域字段差异大（商标要申请号/类别/续展，专利要年费/审查阶段），诉讼核心字段（审级/开庭/争议焦点）对非诉无意义。

**机制**（三层，借鉴 CaseBoard 的 case_type 二分 + 我们的字段准入原则）：

1. **core 层**（§1 表标注 core/对抗性的节）：一切案件必填——meta（含 业务领域 路由键）、案件基本信息（生命周期状态通用；程序阶段按档案取枚举）、当事人与代理（我方=客户方）、任务、时间线、费用、上下文、扩展信息、同步、更新历史。
2. **类型档案**：每个非诉领域的专属字段定义为其档案，落 `case-progress/references/profiles/<领域>.md`（如 `trademark.md`），内容 = 该领域的 扩展信息.命名空间 字段表 + 程序阶段枚举 + 额外节定义；**惰性立项**——某领域第一个真实项目接入 case.yaml 时才创建档案，字段必须逐一过字段准入原则（有消费者才收录），不做投机设计。
3. **配套演进**：new-case 对应预设升级为生成 core + `扩展信息.<领域>` 骨架；case_store 的 validate 按业务领域加载对应档案校验；dashboard 对未知领域节做通用渲染（key-value 表格降级）。

**接入流程**（以商标为例）：新建商标项目（new-case trademark 预设）→ 发现无 trademark 档案 → 按该项目真实材料起草 profiles/trademark.md（走本 schema 的评审）→ new-case 模板补骨架 → 完成。存量诉讼案件不受影响（业务领域=诉讼，litigation 节生效）。

## 8. 材料盘点驱动的增补记录（2026-08-14，v4.0 同日未发布增补）

对 8 个真实案件目录全量盘点（逐案证据与案号留消费项目私有仓库，不入本公开契约）+ CaseBoard 字段对照后的增补：**新增节**：关联案件[]（前置案件作证据/撤诉后另诉/并行调解子程序）、审级记录[]（多审级多案号）、开庭与听证[]（多轮庭审/听证传票含时间地点法庭号）、扩展信息（非诉容器）、其他诉讼参与人[]（追加第三人/对方代理人）；**字段增补**：meta.业务领域、程序阶段加 侦查/审查起诉（刑事案件）、律师费.计费方式（风险代理/分阶段）、证据索引.取证方式（可信时间戳）。**刻意不入库**（保持状态/叙事/文件三分离）：鉴定材料与音视频文件的组织（目录治理）、送达与邮寄凭证（文件级）、IDLE_HANDOFF 自动化状态（idle-task-runner 运行时）、执行追踪与邮寄记录（CaseBoard 有，当前无真实材料需求，留给 profile 惰性定义）。

---

## 变更记录

| 日期 | 版本 | 变更 |
| --- | --- | --- |
| 2026-12-23 | 4.0（增补，可选节向后兼容） | 事实主张：从摘录归纳主张并保存关联；`save-fact` / `link-fact` / `add-excerpt-task` 确认接口 |
| 2026-12-22 | 4.0（增补，可选节向后兼容） | 摘录笔记：引句随原件摘要、页码与可核位置入卷，手工主张来源待补；`save-excerpt` / `note-excerpt` 确认接口 |
| 2026-08-14 | 4.0 | 初版定稿：13 顶层节字段字典、行键/source 规则、v3.0→v4.0 章节处置、存量映射、校验规则、最小示例 |
| 2026-08-14 | 4.0（增补，未发布不另立版） | 8 案件材料盘点 + CaseBoard 对照：新增 关联案件/审级记录/开庭与听证/其他诉讼参与人/扩展信息 五节与 业务领域/计费方式/取证方式/刑事阶段 字段；§7 类型档案与非诉扩展机制；§1 表加层级列（16 节） |
| 2026-08-16 | 4.0（增补二，可选字段向后兼容） | M6-2 文书关联：任务.关联文件、法定期限.来源文件（均可选，相对路径，看板 📄 打开） |
| 2026-08-16 | 4.0（增补三，可选列表向后兼容） | 工时：工时统计新增 工作记录[]（日期/时长/内容/律师/关联任务/关联文件/source）为结构化真值，md 降为便签；log-work 命令维护并重算总工时 |
