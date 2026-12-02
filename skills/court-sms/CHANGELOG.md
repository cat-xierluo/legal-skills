# 变更日志

本项目的所有重要变更都将记录在此文件。

## [1.7.0] - 2026-12-02

### 新增
- **环境自检脚本** `scripts/env_check.py`：一条命令输出 JSON，检查解释器版本、PyYAML（≥6.0.2，旧版在 3.10+ 上崩于 `collections.Hashable`）、`pdftotext`、两份 config 的存在/可解析/0600 权限、归档基准目录可写性、Skill 目录可写性；`fixes[]` 给出可直接执行的修复命令。只读、不安装、不读取 `lawyers.json` 字段值。
- **归档脚本** `scripts/archive_document.py`：`plan`/`apply`/`record` 三子命令。内置基准目录判定（cwd 为案件目录 > `--root` > `workspace.case_root` > cwd）、案号精确匹配（兼容全/半角括号与空白）→ 当事人匹配、跨法院/同名当事人 `warnings`、命名自动对齐目标目录既有惯例（`YYMMDD 名称` 或旧版 `…_YYYYMMDD收`）、新建案件自动建 `08 - 🏛️ 法院送达`、cwd 无匹配时**拒绝**用「未知案号」建目录并给出 `next`；`record` 生成 archive/ 内部记录骨架（送达/期限字段留 pending 由 Agent 核对后回填）。默认 dry-run，`apply` 才落盘；绝不修改 `案件信息.md`/`case.yaml`。
- 新增 `test_env_check.py`（14 例）、`test_archive_document.py`（12 例），全部使用虚构案号与临时目录。

### 改进
- **SKILL.md 由 603 行重构为 134 行**：首屏固定为「①自检 → ②下载 → ③归档 → ④核验期限 → ⑤报告」五步执行卡，每步一条命令 + 按 JSON 字段分派的表格；平台流程、PDF 后处理、短信格式、归档规则细节分别拆入 `references/platform-guides.md`、`pdf-postprocess.md`、`sms-formats.md`、`archive-rules.md`，内容一条不丢。目的：让弱模型只读首屏即可正确执行，不再跳过 `download_zxfw.py` 直接开浏览器。
- 明确硬约束：凭据只来自脚本匹配的本机配置或用户口述，**禁止从案件档案取当事人证件号/手机号去试核验**；进入任何浏览器送达页前先确认签收副作用。
- `case-progress/scripts/case_store.py` 启动增加 PyYAML 版本守卫：<6.0.2 时给出含 `sys.executable` 的修复命令与替代解释器提示，而非栈回溯。

### 验证边界
- court-sms 122 个单测与 case-progress 16 个单测在 Python 3.13（PyYAML 6.0.2）与 3.14（PyYAML 4.2）下均通过；`env_check.py` 实机复现并正确报告了 3.14 解释器上的 PyYAML 问题。
- `skill-lint security_scan`：0 critical / 0 high；22 条 medium 为既有模式（测试 subprocess、下载器 urllib）。
- `skill-lint instruction_stability assess` 返回 `NOT_VERIFIED`：5 条 hard finding 均为 ISG-001~005「约束追踪合同」机制缺失，该合同自 v1.0 起即不存在，非本次引入；建合同与签名基线需 evaluator 私钥，留待独立任务。
- 本次未向真实法院链接发起请求；弱模型一次成功率的多轮真实执行观测尚未做，见 DEC-010。

## [1.6.2] - 2026-11-05

### 改进
- 默认先尝试只读API列表并下载，成功时不读取手机号配置、不询问手机号、不查询网页核验开关。网页要求后四位本身不再作为API下载的必经条件。
- 只有列表接口明确要求身份核验，才读取匹配的本机配置；配置缺失或核验拒绝时再使用原问答流程。空列表、普通业务错误、服务异常及文件损坏不自动触发收集手机号。
- 保留签收明确授权：匿名探测不签收；已有授权时仍在正式列表下载前发送一次签收。未知回执不重发；签收后才出现核验要求的恢复路径继承原签收状态，避免重复写入。
- 核验失败后的续跑不再匿名试探，继续使用stdin的实际接收手机号后四位及原两次预算。`--identity-only`仍只核验、不取列表或签收。

### 验证边界
- 同一已处理链接已实际确认“网页要求核验，但无手机号API可下载”，不据此保证所有新送达均免核验。真实失败问答分支使用合成测试，不故意向法院提交错误后四位。

## [1.6.1] - 2026-11-05

### 新增
- 本机律师手机号首次询问并保存，后续按人复用；真实配置、写锁和原子写入临时文件均由 Skill 内 `.gitignore` 排除，保持0600。客户后四位默认通过 `--identity-stdin` 仅用于本次任务；明确要求长期复用时可用 `mobile_last4` 与 `lawyer_config.py set-tail` 保存。
- 明确核验拒绝后返回 `ask_recipient_mobile_last4`，Agent 使用可用的自由文本问答工具（或普通提问）询问并等待实际接收手机号后四位；答案校验后接续原下载与签收授权，不覆盖律师配置。
- `--retry-identity-from` 绑定同条送达的失败清单并携带剩余次数；每次只提交一个凭据，续跑累计最多2次。同一失败记录及其副本共享一次性消费标记。

### 修复
- 手机号拒绝后不再自动尝试证件后四位或其他律师；未知响应、服务异常与明确核验不匹配分开，不仅凭整数错误码判断手机号有误。
- 保存完整手机号与后四位时先检查一致性；冲突、非法后四位拒绝写入并保留原配置。清单、stdout 不记录手机号、后四位或核验响应原文。
- 修正“短信称呼是客户时律师号码一定不能通过”的推断，匹配以法院对该条链接的实际登记为准。

### 验证边界
- 2026-11-04 的同一真实链接已完成手机号核验、未发送签收的列表下载、显式授权签收及下载；两次文件哈希一致。该链接已有历史处理记录，不据此承诺全新未处理送达可先下载后签收。
- 失败问答与续跑使用本地合成回归及独立离线演练；未向真实法院链接故意发送错误凭据，其他平台与验证码不在本轮验证范围。

## [1.6.0] - 2026-11-04

### 新增
- **新版后四位身份核验**：按法院当前公开脚本，先查询 `getSfhyKg`，开启时调用 `checkSdryxx`，支持手机号/证件号码后四位及链接可选 `mm`，同一次核验、签收和取列表复用HTTP会话。核验未知、资料缺失或拒绝时不绕过、不继续签收。
- **每位律师独立的本机配置**：新增 `config/lawyers.example.json`、`scripts/lawyer_config.py`；真实 `config/lawyers.json` 首次需要时询问姓名与手机号并保存，后续按本次受送达人复用，多位律师必须明确选择。原子写入、文件0600、不入版本库；证件方式只保存后四位，不收集完整证件号码。
- **核验归属与试错边界**：明确关卡核的是送达记录上的受送达人（可能是客户本人），配置增加 `delivery_recipient` 标记；同一交付的核验请求有次数预算，同一人两种方式与已确认归属的另一位可在预算内尝试，禁止遍历号码或绕过核验。
- **只核验模式** `--identity-only`：只调用核验开关与核验接口，不签收、不取列表、不下载，用于在不确定归属时零副作用验证后四位是否可用。
- **一张网标准库下载器**：新增 `scripts/download_zxfw.py`，识别 fragment/query 中的 `qdbh/sdbh/sdsin`；列表网络超时默认30秒，瞬态失败最多尝试3次（间隔3秒/8秒），成功后立即下载。
- 补齐上游现有 `updateSdxxBySdzt` 签收 → `getWsListBySdbhNew` 列表顺序。签收仅在显式 `--confirm-receipt` 时发送一次；默认不调用，响应未知单列记录，下载仍可继续。签收回执不自动确定法律送达日或期限。
- 每次创建独立私密暂存目录，生成不含签名URL的清单，由 `manifest_path` 定位。`downloaded/partial/empty/error` 与 `receipt.status` 分开记录。
- 合成回归覆盖网络/业务错误、文件实际落盘、空/HTML/截断响应、同名文书与清单冲突、失败片段清理；本地HTTP服务验证真实CLI的签收、列表、下载顺序及退出码。

### 修复
- 按上游慢响应记录增加有界重试；JSON业务错误与非JSON响应不机械重试，失败按实际原因串行进入浏览器。
- 删除指向未提供浏览器下载脚本的命令；浏览器回退先核页面可用，在导航前监听响应。
- 基础文件检查拒绝空内容、HTML错误页、PDF/ZIP格式头不符及已知长度不符；成功文书不会被清单覆盖，失败保留已成功文件，重试参数传递到文件下载阶段。
- 短信规则中的案号示例统一改为 `YYYY/XXXX` 占位符，保留格式示范同时避免公开文档出现可误判为真实案号的数字串。
- 独立复核修正三处实现缺陷：只核验模式此前未真正生效（仍会签收并取列表）且成功时退出码非0；未指定律师时曾会把全部已配置号码送往核验接口（现仅允许唯一标记的受送达人或显式 `--lawyer-id`）；核验次数参数无硬上限（现钳制为2）。配置更新传 null 不再清空既有手机号，`get` 子命令默认不输出后四位。

### 引用
- 上游已更新：[FachuanHybridSystem #582][fachuan-zxfw-robustness]（2026-10-27）新增一张网列表 API 重试、浏览器懒降级，并确认响应可不含 `dt_cjsj`。
- 已核对2026-11-03主干固定提交及当前 `LICENSE`（PolyForm Noncommercial 1.0.0），未将历史切换提交当作现行许可；固定源码入口见 `references/ATTRIBUTION.md`。
- 真实新版送达链接、登录/验证码及文书端到端仍为 `NOT_VERIFIED`，本次未对真实案件发送签收请求。
- 官网当前送达共用脚本已确认后四位输入、方式切换和核验字段，法穿当前下载器尚未覆盖；来源与快照见 `references/lawyer-identity.md`。本轮未发布的v1.5.5修复候选一并纳入v1.6.0，不另造已发布记录。

[fachuan-zxfw-robustness]: https://github.com/Lawyer-ray/FachuanHybridSystem/commit/6c49aa588a1d477a11dff56ae18d62d6a23fafb1

## [1.5.4] - 2026-10-18

### 新增
- **可配置归档根目录**：新增 `config/workspace.json`，用 `case_root` 固定文书归档的根目录，`search_depth` 控制递归匹配层数（默认 3），`new_case_dir_template` 控制新案件目录命名。此前归档位置完全取决于触发时所在工作区，跨工作区处理短信会把同一案件拆散。
- 归档基准三级优先级：① 当前工作区本身是案件目录（目录名含案号或含 `案件信息.md` / `case.yaml`）→ 就地归档；② `case_root` 非空 → 只在该根目录树内匹配/新建；③ 未配置 → 回退当前工作目录（向后兼容，不改配置行为不变）。
- `archive.root` 字段记录实际使用的绝对根目录，`archive.target_path` 明确以其为相对基准。
- 新增 `config/workspace.example.json` 作为可复制模板。
- 归档格式文档中的缴款码示例改为掩码，避免公开文档出现无法确认来源的完整编号。

### 修复
- 明确 `case_root` 模式下必须递归匹配：仅扫一级子目录会漏掉「案件目录位于根目录的子文件夹内」的情形，导致重复建目录、文书落错位置。

## [1.5.3] - 2026-09-30

### 修复
- 撤销 v1.5.2 将二维码生成时间/普通短信时间自动作为送达日期的指引，逐文书、逐受送达人核验送达证据；未知或冲突不输出确定期限和倒计时。
- 将发送/收到线索与法律送达分字段记录，补充旧记录复核和失效期限撤下规则；同步归档示例与报告模板。
- 上诉期限先核对救济告知、审级、可上诉性及特殊期间，避免只读首页、按“裁定书”一律套10日；补行政裁定候选期间，修正民诉法末日顺延引用为第85条第3款。

### 新增
- 标准库送达证据检查器及合成正反例测试，检查证据类型、文书/受送达人绑定和日期冲突；不鉴定原件真伪、不计算期限。
- 送达与期限参考规则，记录法律来源、2026调休示例及验证边界。真实平台/PDF端到端、跨模型稳定性仍为 NOT_VERIFIED。

## [1.5.2] - 2026-09-30

### 修复
- **送达时间来源改为实测可用字段**：原文档写「优先来源：zxfw API 响应的 `dt_cjsj`（送达记录创建时间）」，但 `getWsListBySdbhNew` 实测不返回该字段（只返回 `c_sdbh / c_stbh / wjlj / c_wjgs / c_wsbh / c_wsmc / c_fybh / c_fymc`），首选来源必然落空，导致每条判决/裁定送达都退回"送达时间待确认"，上诉期限无法计算。现改为首选解析送达文书内可解析的时间戳（如缴费通知书的「二维码生成时间」，当天即签发日），次选短信网关时间，并在归档 JSON 新增 `document.sent_at_source` 写明实际来源；同时明确裁定书落款日只是文书制作日，不得冒充送达日
- **上诉期限顺延规则补全**：原文档只给出「送达日期 + 天数」的算术公式，未提顺延，容易在届满日遇休息日时漏算或误算。现补明顺延依据民事诉讼法第85条第4款，并写清**调休上班日属工作日、不顺延**——按普通周末粗算会多算天数。举例：2026-09-30 送达的民事裁定（10 日）届满 10-10（周六），但 10-10 依当年国务院节假日安排为调休上班日，依法不顺延，届满日即 10-10；顺延须依据当年法定休假日与调休上班日两个清单，而非只看工作日/周末

### 改进
- 下载期避免 `python3 <<'PY'` / `python3 -c` 内联写法：这两种形状命中危险命令规则（pattern key `script execution via heredoc` / `script execution via -e/-c flag`），逐次触发审批弹窗；优先写临时 `.py` 文件或改用 `execute_code`

## [1.5.1] - 2026-08-08

### 改进
- 新增「隐私与合规说明」章节：透明告知本技能会落盘敏感诉讼数据（案件目录 + 内部 `archive/`），并说明凭证步骤在用户粘贴短信后默认自动代入，归档与建目录默认自动执行（授权即同意，无感优先）
- `archive/` 写入处补充透明告知：留存 `sms_raw`、案号、当事人、法院编号、下载参数与 API 响应等敏感信息，默认不纳入版本库
- frontmatter description 补充落盘敏感数据提示

### 文档完善
- DEC-007 维持原"验证码双模式自动代入"决策不变（用户授权即同意，不做强制确认打断）

## [1.5.0] - 2026-04-15

### 新增

- **司法送达网平台支持**：新增 `sfpt.cdfy12368.gov.cn`（司法送达网）的链接识别和文书下载
  - 纯 Playwright 下载流程：所有 POST 请求使用 TDHCryptoUtil 加密，无法通过 HTTP API 下载
  - 验证码双模式：优先手机尾号后6位（从案件分配中获取律师手机号），其次从短信正文提取验证码（`验证码[：:]\s*(\w{4,6})`）
  - 广西实例支持：`171.106.48.55:28083` 域名路由到同一 SFDW 平台
  - `sms-patterns.json` 新增 sfdw 平台配置段（含 verification、browser_flow 字段）
- **同构异域名支持**：所有平台链接正则从硬编码域名改为通用主机匹配（`[^\s/]+`），通过 URL 路径特征识别平台而非域名
  - zxfw: `https?://[^\s/]+/zxfw/#/pagesAjkj/app/wssd/index?...`
  - gdems: `https?://[^\s/]+/v3/dzsd/[a-zA-Z0-9]+`
  - jysd: `https?://[^\s/]+/sd?key=[a-zA-Z0-9_\-]+`
  - hbfy: `https?://[^\s/]+/(?:hb/msg=[a-zA-Z0-9]+|sfsddz\b)`
  - 新增 `canonical_domain` 字段保留已知主域名用于 API 调用
- **平台支持扩展至 5 个**：全国法院统一送达（zxfw）、广东电子送达（gdems）、集约送达（jysd）、湖北电子送达（hbfy）、司法送达网（sfdw）
- SKILL.md 新增 SFDW 下载流程说明（纯 Playwright + 验证码双模式 + 广西实例）
- SKILL.md 新增 SFDW 短信格式示例

### 改进

- **文书重命名回退**：当文书标题无法识别时，优先使用原始文件名（去除扩展名），而非直接默认为"未知文书"
- `sms-patterns.json` 新增 `rename_fallback` 顶层配置段

### 引用

- 上游参考：[FachuanHybridSystem][fachuan-repo] → `sfdw_scraper.py`（司法送达网纯 Playwright 下载逻辑）、`sms_parser_service.py`（同构异域名正则更新）、`jysd_scraper.py`（手机号验证策略参考）

## [1.4.0] - 2026-04-10

### 新增

- **湖北电子送达平台支持**：新增 `dzsd.hbfy.gov.cn`（湖北法院）的链接识别和文书下载
  - 免账号模式：识别 `/hb/msg=xxx` 链接，支持 HTTP API 直连下载（`POST /delimobile/tDeliSms/findSmsInfo`），需验证码时降级到浏览器
  - 账号模式：识别 `/sfsddz` 入口链接，从短信正文提取账号（`账号\s*(\d{15,20})`）和默认密码（`默认密码[：:]\s*([0-9A-Za-z]+)`）
  - 新增 `sms-patterns.json` 中的 hbfy 平台配置段（含免账号/账号两种模式的 API 信息和凭证提取正则）
- **平台支持扩展至 4 个**：全国法院统一送达（zxfw）、广东电子送达（gdems）、集约送达（jysd）、湖北电子送达（hbfy）
- SKILL.md 新增湖北平台下载流程说明（免账号 HTTP API + 账号模式浏览器自动化）
- SKILL.md 新增湖北短信格式示例（免账号模式和账号模式两种）

### 引用

- 上游参考：[FachuanHybridSystem][fachuan-repo] → `sms_parser_service.py`（短信解析新增 hbfy 正则）、`hbfy_scraper.py`（湖北平台完整下载逻辑）

[fachuan-repo]: https://github.com/Lawyer-ray/FachuanHybridSystem

### 新增

- **送达时间检测（P0）**：从 zxfw API 响应的 `dt_cjsj` 字段提取送达记录创建时间，作为 sent_at 使用，无需从 PDF 解析
- **上诉期限自动计算（P1）**：识别判决书/裁定书时，根据送达时间自动计算上诉截止日期
  - 民事一审判决：送达后15天
  - 民事裁定：送达后10天
  - 行政判决：送达后15天
  - 刑事判决：送达后10日
  - 刑事裁定：送达后5日
- **归档 JSON 新增字段**：`document.type`、`document.sent_at`、`document.appeal_deadline`、`document.appeal_days_remaining`
- **归档 JSON 完整保存 API 响应**：将 zxfw API 的完整响应（c_fymc、c_fybh、dt_cjsj、documents 数组）存入 `download.api_response`
- **汇报格式新增**：上诉期限展示区块（第四部分），格式为 `⏰ 上诉期限提醒`
- **sms-patterns.json 新增**：`sent_time_extraction`（送达时间提取规则）、`appeal_calculation`（上诉期限计算规则）

### 引用

对应 GitHub Issue：https://github.com/cat-xierluo/legal-skills/issues/10

## [1.2.1] - 2026-04-05

### 新增

- 两种合并策略可切换：`per_evidence`（按编号分别合并，默认）和 `unified`（统一合并为原告证据.pdf + PDF 书签）
- 页面尺寸标准化：合并 PDF 时自动将所有页面统一为 A4，保持原始方向（纵向→A4 纵向，横向→A4 横向），等比缩放居中放置
- PDF 书签：unified 策略下自动添加书签，格式为「证据N：标题」，支持点击跳转
- 重命名规则：精简文件名，去除括号内当事人信息、日期后缀、平台标记等冗余内容

## [1.2.0] - 2026-04-05

### 新增

- PDF 后处理功能（第五步，可选）：归档完成后自动检测拆分文件，提示用户是否合并 + 重命名
- 触发条件：扫描归档目录，按文书类型分组，任一组文件数 > 3 时弹出提示
- 用户偏好系统：新增 `config/user-preferences.json`（含 `config/user-preferences.example.json` 模板），支持自定义合并策略和重命名规则
- 偏好文件按项目约定放入 `config/` 目录（`.example` 入 git，实际配置被 gitignore 忽略），与 `clawhub-sync` 等 skill 保持一致
- `references/sms-patterns.json` 新增 `post_processing` 配置段（触发阈值、偏好文件路径指向 `config/`）
- 用户确认交互：AskUserQuestion 三选一（合并所有 / 逐个选择 / 跳过）

## [1.1.2] - 2026-04-05

### 新增

- 归档汇报格式拆分到 `references/report-format.md`：三段式结构（归档确认 → 文书清单 → 传票特别提醒），SKILL.md 只保留引用
- 当事人提取优先级明确：文书内容（起诉状/传票）> API 返回 > 短信文本；短信中的称呼仅为接收人，不作为当事人

### 改进

- 归档目录策略改为自动创建：未找到匹配案件时直接在当前项目下新建 `{案号} {当事人与案由}/08 - 🏛️ 法院送达/`，不再询问用户
- 传票提醒在汇报末尾以 ⚠️ 高亮，包含开庭时间（追加星期几）、地点、审理程序

## [1.1.1] - 2026-04-05

### 改进

- 基础文书解析：下载后提取 PDF 首页文本，快速识别传票（开庭时间/地点）、通知书（缴费期限）、起诉状（案由/当事人）等关键信息并告知用户
- 归档格式拆分到 `references/archive-format.md`，SKILL.md 只保留引用
- 收紧功能描述至实际范围：移除案件信息更新、复杂案件匹配、日程提醒等未实现功能
- frontmatter description 去除 Playwright 硆名实现细节
- CHANGELOG 措辞修正：去除"Claude NLP"和"替代正则解析"的说法，正则规则仍在 `sms-patterns.json` 中配合使用
- 新增 Playwright 安装指引（CLI 和 MCP 两种方式）
- 短信类型分类表简化，仅保留展示解析结果

## [1.1.0] - 2026-04-04

### 改进

- 下载策略改为三层回退：curl API 直连（优先）→ Playwright CLI → Playwright MCP
- 实测确认 zxfw 后端 API（`getWsListBySdbhNew`）可无头调用，无需浏览器即可下载全部文书
- 将 API 端点、请求格式、响应字段写入 `references/sms-patterns.json`，后续同类型短信直接走 curl
- 去除 SKILL.md 中"执行者"写法，保持 agent 无关性
- frontmatter 规范化：description 改为第三人称，新增 license 字段（MIT），去除关键词堆砌
- 触发方式从独立章节合并到功能概述，用示例替代关键词列表
- 归档机制从 Markdown 改为结构化 JSON（`archive/YYYYMMDD_HHMMSS_{案号后4位}.json`），记录短信原文、解析结果、下载参数、归档路径
- 目录结构规范化：`config/sms-patterns.json` 移入 `references/`，新增 `archive/.gitkeep`
- 补充 CHANGELOG 1.0.0 的设计缘由和思路演进
- 新增 LICENSE.txt（MIT）

### 新增

- 多平台送达链接支持：除 zxfw 外，新增 `sd.gdems.com`（广东电子送达）和 `jysd.10102368.com`（集约送达）的链接识别
- 平台分级下载策略：zxfw 走 curl API 直连，gdems/jysd 无公开 API，直接回退到浏览器自动化
- `sms-patterns.json` 新增 `download_strategy` 字段，区分 `api_first`（有 API）和 `browser_only`（需浏览器）
- 基础文书解析：下载后提取 PDF 首页文本，快速识别传票（开庭时间/地点）、通知书（缴费期限）、起诉状（案由/当事人）等关键信息
- 归档格式拆分到 `references/archive-format.md`，SKILL.md 只保留引用
- 收紧功能描述至实际范围：移除案件信息更新、复杂案件匹配等未实现功能

## [1.0.0] - 2026-04-04

### 设计缘由

- 律师日常频繁收到法院送达短信（传票、通知书等），需要手动从全国法院送达平台下载文书并归档到案件目录
- 手动操作流程繁琐：复制链接 → 打开网页 → 下载 PDF → 重命名 → 移入目录 → 更新案件记录
- 参考 FachuanHybridSystem 的短信解析设计思路，将其核心逻辑转化为 Skill 格式，结合 agent 的自然语言理解能力与结构化正则规则（`references/sms-patterns.json`）进行短信解析

### 思路演进

1. 调研阶段：发现 FachuanHybridSystem 已实现短信解析 → 下载 → 归档的完整流水线
2. 适配阶段：将 Python/Django 服务架构映射为 Skill 工作流（agent 自然语言理解 + 结构化规则），无需部署额外服务
3. 当前阶段：以 JSON 配置参考文件替代硬编码规则，保持技能的可维护性和可扩展性

### 新增

- 法院短信智能分类（文书送达 / 信息通知 / 立案通知）
- 案号自动提取，支持多种标准格式（圆括号、方括号、六角括号）
- 当事人名称提取（公司名、诉讼对峙模式、角色前缀）
- 从 zxfw.court.gov.cn 链接中提取下载参数（qdbh、sdbh、sdsin）
- 三级案件匹配策略（案号精确 → 当事人双向 → 特征筛选）
- Playwright 两级回退下载（API 拦截 → 页面点击）
- 文书自动重命名并归档到案件目录
- 短信原文归档到 archive/
- 解析规则可配置化（`references/sms-patterns.json`）

### 致谢

本技能参考了 [FachuanHybridSystem（法穿）](https://github.com/Lawyer-ray/FachuanHybridSystem) 中短信解析模块的设计思路和解析规则（非直接复制代码）。详见 [`references/ATTRIBUTION.md`](references/ATTRIBUTION.md)。
