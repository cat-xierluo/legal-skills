# CHANGELOG

## [1.7.12] - 2027-01-02

### 修复

- 在马德里指定中国异议历史章的直读入口和指南索引补充 WIPO 公告日跨年分流：2027-01-01 前旧三个月、当日及以后新两个月；缺公告日时适用版本待核。具体首末日另行专业核对，避免沿用旧章或国内公告计算方式。
- 补充跨年合成对照，保留历史正文；不变更国内异议、申请分类或其他答辩期限，不增加国际申报能力。

## [1.7.11] - 2027-01-01

### 改进

- 补充修订商标法及国家知识产权局第 712、713 号公告下的国内动态标志和声音组合申请时点、材料及声明核对。
- 独立初筛非功能性、显著特征与官方检索覆盖，历史指南直接入口提示新规则，未核材料不标可申报。


## [1.7.10] - 2026-12-30

### 修复

- 补充国内商标异议跨期适用提示及官方衔接依据，在历史章节直接入口标明适用时点。
- 商品清单仅生成 `.xlsx`，禁止覆盖输入 JSON、原始模板及其路径别名、符号链接；`--force` 仅允许更换独立输出。
- 拒绝 Excel XML 非法字符，工作簿完整保存后原子发布；写入异常或并发同名文件均不会损坏原有文件。
- 增加真实模板的合成回归，覆盖输出边界、异常留存、并发冲突和正常覆盖，不改变商标分类或法律判断。

## [1.7.9] - 2026-12-28

### 修复

- 按商标局 2026 年 12 月 25 日通知，以申请日区分 2026 与 2027 年的分类依据。补充国内修订附件与 WIPO 对照示例。旧库只供检索，申请日待定或项目未核实时保留为待核规划。
- Excel 脚本保留四列和原有接口，帮助及成功提示说明写表不代表分类核验或官方导入成功，新增相应回归检查。

## [1.7.8] - 2026-12-27

### 修复

- 修复检查器在 Markdown 尖括号路径中遇到右括号就截断的问题。`<c(1).txt>` 与 `<c%281%29.txt>` 现在按同一路径计数，避免误报新增缺失和引用减少，或漏报路径恢复。
- 普通路径中的 `![` 和成对圆括号可作为文件名的一部分。`c![1].txt` 与对应的尖括号、百分号编码写法按同一目标计数。前一条引用未闭合时，后续引用仍单独检查。
- 单引号、双引号和圆括号标题可在非空行间折行，也可转义定界符。目标或标题边界无法确认时，检查器按文档列为关注项，继续检查后续引用，不再误报全部可达。

## [1.7.7] - 2026-12-26

### 改进

- 按文档、规范化目标路径和出现次数记录已接受的 300 处缺失引用（13 份文件）。既有缺口仅提示，新增缺口列为关注项，路径恢复与引用减少分开列出。只核对路径，不读取图片内容。

## [1.7.6] - 2026-12-15

### 修复

- 商品清单类似群校验收紧为 4 位 ASCII 数字，拒绝全角数字、上标数字和阿拉伯-印度数字等非标准字符；报错保留行号，混有无效行时不写工作簿，`--force` 下也不覆盖已有输出。
- 同步既有输入校验回归的错误文案断言。

### 验证

- 真实模板/CLI 回归 11 项通过，含四种非 ASCII 输入、禁止覆盖、前导零和四列版式。

## [1.7.5] - 2026-12-01

### 改进

- 报价和制表前确认独立证书需求，明确申请件、逐类项目、十项收费档和实际业务选择的关系；补充广告、金融服务及执照的判断边界。
- 图文组合按实际图样分别初筛主要文字和图形，明确颜色类型和黑白稿口径；CNIPA 交接逐件绑定图样、颜色及逐类清单。
- 商品清单 CLI 增加可选 `--expected-class`，指定时拒绝错类或混类；默认多类和四列模板保持不变，交接 JSON 可附商品编码。

### 待办事项

- 全量官方分类及审查指南基线、真实 Agent 前向试用、官方导入及候选绑定验证未完成，质量状态仍为 `NOT_VERIFIED`。

## [1.7.4] - 2026-11-30

### 改进

- **服务入口中立化**：删除输出中导向特定个人的咨询入口。初筛指南、交付模板与 `SKILL.md` 输出要求统一改为"建议咨询专业律师或备案商标代理机构"，不再指定个人及联系方式；"升级建议"结构、免责声明与风险分级规则保持不变。
- **服务主体表述中性化**：`SKILL.md` 的"服务主体"改为"本技能由执业律师维护"，保留初步研判定位、不替代正式法律意见与不当然形成委托关系的边界声明。
- **README 去除导流段**：删除"关于作者 / 咨询与交流"中的微信引导与二维码图片，改为中性的作者与使用边界说明；许可证段落保留且不重复。
- **交付模板口径统一**："升级动作"行补"或备案商标代理机构"，与"咨询主体"行及 `SKILL.md`、初筛指南三处用词一致。
- **署名不得复述约束**：明确 frontmatter `author` 仅为 CC BY-NC 署名元数据，不得作为咨询入口或联系方式出现在输出中。
- 同步更新 `skills/legal-skill-evaluation` 的商标评测基准，使字段名与字段值与新交付模板一致。

### 说明

- 作者署名（`SKILL.md` frontmatter `author`、`LICENSE.txt` 版权行与商用授权附文）按项目发布配置的既有口径保留不变，属 CC BY-NC 署名要求，不属服务入口自荐。

### 待办事项

- NCL13-2026 全量 transfer/delete/change 自洽核对、正式 benchmark/约束合同及三轮候选绑定验证尚未完成，质量状态仍为 `NOT_VERIFIED`。

## [1.7.3] - 2026-09-30

### 修复

- 商品名称始终以明确文字单元格写入，保留 `=` 等前缀，避免原名称被 openpyxl 解释为公式。
- 名称保留首尾空白和所有合法原始字符，不再静默 strip；纯空白名称仍拒绝。超过 Excel 单元格 32767 字符上限时先拒绝，避免库静默截断。

### 验证

- 新增真实模板 CLI 出件与 XLSX/XML 回读回归：名称值/单元格类型、无公式/外链/宏、原四列表头/样式/宽度、前导零、超长/空白拒绝、已有输出不变。
- 测试不计算公式，不调用官方商标系统；分类正确性和官方导入接受情况不在本次验证范围。

## [1.7.2] - 2026-07-30

### 修复

- **NCL13 消防车迁移闭环**：删除 `class-12.md` 注释中已声明删除却仍残留的“消防车（第九类）”，并在 `class-09.md`“本类尤其不包括”补入应急和救援用运载工具（含消防车）归第 12 类，消除分类数据自相矛盾。
- **风险等级合成规则**：明确绝对理由、相对理由分别评价；任一维度已确认高风险时总体仍为高，无高风险但存在未检索/待补充时总体待补充，只有两个维度均可评价时才允许总体中/低。低风险动作改为复核已有官方检索后进入申请准备，不再重复建议“进入正式检索”。
- **商标说明法律口径**：按《商标法实施条例》第十三条区分三维、颜色组合、声音、外文等具体说明义务与普通商标；删除“具有显著性”“需保护独特字形”“保护范围更广”及自动放弃专用权等误导话术，字段长度改为服从提交系统当次限制。
- **Excel 输入校验**：拒绝 `9.5`、`9.0`、布尔值等被 `int()` 隐式接受的类别；要求类似群为保留前导零的 4 位字符串并与类别一致，商品名称必须为非空字符串。脚本内部用法同步到 `scripts/script.py`。
- **客户材料保存边界**：取消默认写入 Skill 安装目录 `archive/` 的行为，只允许写入用户明确指定或确认的目录；留档前需确认脱敏、访问权限和保存期限。
- **版本同步**：SKILL frontmatter、根 README 最近更新区/技能表及 Marketplace 统一到 v1.7.2，修复 v1.7.1 已记入 CHANGELOG 而发布元数据仍停在 v1.7.0 的漂移。

### 技术优化

- `scripts/check_legal_basis_integrity.py` 新增 NCL13 已知迁移不变量检查，覆盖消防车、普通眼镜及第 3 类标题内容/注释，并支持 `--candidate-root` 检查候选目录。
- 新增 `scripts/test_script.py`，用标准库 `unittest` 覆盖合法输入、小数/布尔类别、类别与类似群不一致、前导零丢失和非字符串商品名称。
- 商标说明指南的图像分析策略同步改为能力导向，不再硬编码 `Read` 或特定 MCP 工具名称。
- 增加 2026 年修订《商标法》于 2027-01-01 生效的时点门禁；生效前不得把新法当作现行依据，跨时点任务需重新核对国知局法源与审查指南。
- 清除 Skill 根目录与 `references/` 中被 Git 忽略但可能混入手工压缩包的 `.DS_Store`。

### 待办事项

- NCL13-2026 全量 transfer/delete/change 自洽核对、正式 benchmark/约束合同及三轮候选绑定验证尚未完成，质量状态仍为 `NOT_VERIFIED`。

### 设计说明

- 法源资料继续按 `nice-classification-v13-2026/`、`trademark-examination-and-adjudication-guidelines/`、`laws-regulations/` 分组，通过索引按需下钻；这是大型结构化资料集的渐进式披露设计，不再作为扁平目录缺陷。
- 原始法源材料有 300 个图片引用未附对应资产（13 份文件）。用户确认这是原始材料的已知限制，不纳入修复范围；checker 仅输出信息提示，不计为关注项。

## [1.7.1] - 2026-07-28

### 技术优化

- **references/ 顺序编号**：5 份流程文件加 `NN-` 前缀，按执行顺序排列（01 输入 → 02 类别规划 → 03 初筛 → 04 交付 → 05 商标说明），AI 与读者可凭编号判断执行步骤；用 `git mv` 保留历史。
- **法条/法规独立子目录**：将 `trademark-infringement-criteria.md`（14K）与 `trademark-infringement-criteria-interpretation-and-application.md`（162K）迁入新建的 `references/laws-regulations/`，与流程文件区分；两文件保留原名（不带编号），体现"法律法规合集"性质而非流程节点。
- **脚本归位**：`script.py` 从技能根目录迁移到 `scripts/` 目录，与 `scripts/check_legal_basis_integrity.py` 保持一致，遵循 AGENTS.md 中"脚本存放于 `scripts/`"的目录约定；脚本内 `SKILL_DIR` 由 `Path(__file__).resolve().parent` 调整为 `.parent.parent`，模板路径 `templates/导入商品信息.xlsx` 保持解析不变；SKILL.md 中"使用仓库根目录的 `script.py`"描述与三处 `python script.py` 用法示例同步更新为 `scripts/script.py`；行为不变，纯结构整理。
- **同步引用更新**：SKILL.md（6 处：输入收集、阶段一 4 条、输出要求、关键参考资料 5 行、商标说明指引）、README.md（5 条关键文件列表）、`01-service-intake-checklist.md` 与 `03-registrability-prescreen-guide.md` 互相引用的相对路径同步更新。
- **保留历史引用**：CHANGELOG.md / DECISIONS.md / TASKS.md 中的历史记录**不追溯修改**——文件名变动属于已沉淀事实，追溯改写会破坏 git blame 与决策溯源（遵循 AGENTS.md "保留证据"原则）。
- **精简冗余索引**：`references/legal-basis-index.md` 仅是 19 行的索引型清单，作用完全可被 SKILL.md "关键参考资料" 章节替代，且与审查指南/尼斯分类两个独立子索引存在"索引的索引"重复。删除该文件，将其涵盖的"侵权判断标准"引用和"检索建议"（默认先读 NCL/审查指南总索引、按需下钻、35-45 类优先）合并到 SKILL.md 关键参考资料列表后的引用块；行为不变，引用入口更直接。
- **图像理解工具去硬编码**：原"可用的图像理解工具"表格把 `Read` 工具和 `mcp__zai-mcp-server__analyze_image` 两个具体名称写死，导致 skill 跨环境迁移时（模型换为 GPT-4V/Gemini 等多模态模型、MCP 工具集不同）失效。改为"工具选择策略"：(1) 首选模型内置视觉能力（不指明具体模型）；(2) 备选通用图像理解 MCP/插件（按当前运行环境实际配置选用，不写死 MCP 名称）；(3) 兜底人工描述。撰写流程第 1 步同步改为引用此策略。

## [1.7.0] - 2026-07-28

### 修复

- **尼斯分类 NCL13-2026 内容差别补齐**：对照 WIPO 现行 NCL13-2026（香港知识产权署中文讲义印证）补齐 v1.6.0 遗漏的 v12→v13 变更同步：
  - `class-09.md`“尤其包括”删除残留的**消防车**（应迁第 12 类，与眼镜同性质；class-12 已正确收入）
  - `class-03.md` 标题“香料，香精油”→“**香水**”（修订摘要已声明、正文未执行）
  - `class-03.md` 注释“防腐剂和抗氧化剂”→“防腐剂，**香精油**和抗氧化剂”

### 备注

- NCL13-2026 其余跨类转移（电热服装、刮舌器、浇水软管喷嘴、奶油霜、离合器垫、矫正镜片等）经核对本地均已正确同步（正文不残留 + 修订摘要有记录）。
- 内容级复核方法论沉淀：A 类（本地修订摘要自洽）+ B 类（外部讲义补跨类）；机械检查脚本 `scripts/check_legal_basis_integrity.py` 已落盘可复用。
- 100% 全量自洽核对（A 类脚本系统扫“修订摘要 vs 正文”）留作后续。

## [1.6.0] - 2026-07-28

### 修复

- **商品清单生成脚本落地（P0-7）**：新增仓库根目录 `script.py`，替换此前 README 与 SKILL.md 中调用但不存在的脚本；内置 openpyxl 缺失提示、模板表头校验、类别（1-45）/类似群（4 位数字）/商品名称非空校验、禁止静默覆盖（需 `--force` 显式覆盖）；同步更新 SKILL.md 代码示例与 README 安装说明，消除对未定义 `goods_list` 的依赖。
- **尼斯分类 NCL13 眼镜迁移残留（P0-5）**：清除 `class-09.md` 顶部“本类尤其包括”中残留的“眼镜，隐形眼镜”“眼镜套”，与 `class-10.md` 已收入的 1011 眼镜及附件类似群对齐；其余类的全量 transfer/delete 复核留作后续。
- **输入清单补官方检索证据字段（P0-4）**：`service-intake-checklist.md` 新增“官方在先商标检索证据”段（检索来源、时间、检索式、覆盖类别、申请主体、Vienna 图形要素、检索结论）；缺失时显式标注“未检索/不可评级”，为相对理由门禁留接口。
- **发布版本同步（P0-8）**：根 `.claude-plugin/marketplace.json` 与根 `README.md` 的 trademark-assistant 版本 1.5.4 → 1.6.0；下载标“待发布”，不提前写入未构建的 zip 链接；最近更新区补 v1.6.0 记录。
- **商标说明口径修正（P0-1）**：删除“所有商标申请均需撰写商标说明”的错误口径，改为按商标类型判断，并补充外文商标、三维标志、颜色组合、声音标志等特殊类型填写要求；明确“显著性属需举证的法律判断，不在商标说明中认定”；删除指南中“通过长期使用已具备显著性”“两部分均需保护”等易误导模板。
- **服务主体表述弱化（P0-2）**：由“由中国执业律师提供法律服务支持”改为“由杨卫薪律师维护（作者为中国执业律师）”，明确输出为初步研判、不替代律师/代理机构正式意见、不当然形成律师委托关系。
- **可注册性拆分与未检索门禁（P0-3）**：相对理由评估明确为“须以官方在先商标检索证据为前提”，未检索时标“未检索/不可评级”且总体不得评低风险；output-contract 风险等级拆为绝对/相对/总体三行；低风险定义收紧为“绝对无碍 + 相对有检索证据”两者缺一不可。

### 备注

- 本轮覆盖 P0 的硬缺陷（P0-7/5/4/8）与法律口径（P0-1/2/3）；仅余 P0-6（法源治理与 2027 法律切换）留作后续里程碑。
- NCL13 全量迁移复核、benchmark 与领域 checker 仍未完成，质量标记维持 `NOT_VERIFIED`。

## [1.5.5] - 2026-07-27

### 文档完善

- 2026-07-28：完成一轮 skill-lint 快速审计，将法律口径、在先检索证据门禁、NCL13 数据迁移残留、Excel 可执行性、2027 法律切换、法源治理、隐私归档、发布同步与可评估性升级路线记录到 `TASKS.md` 和 `DECISIONS.md`；本次未修改运行行为，质量状态为 `NOT_VERIFIED`

### 修复

- **核心流程索引路径断裂**：修正 `references/classification-planning-guide.md` 与 `references/registrability-prescreen-guide.md` 中残留的 `legal-basis/` 路径前缀，恢复对尼斯分类索引与商标审查审理指南索引的可达性
- **README 微信二维码 URL**：补回 `docs/` 前缀，修正 raw.githubusercontent 链接 404

### 改进

- **商标说明图像分析工具表**：移除环境专属的 `mcp__MiniMax__understand_image`，改为 `Read` 首选 + `mcp__zai-mcp-server__analyze_image` 备选，降低对特定 MCP 的硬依赖
- **依赖说明统一**：openpyxl 统一为 `uv run --with openpyxl` 按需运行，消除 SKILL.md 与 README.md 之间 pip/uv 不一致；同步修正"系统依赖"表自相矛盾表述
- **订正历史 license 措辞**：1.5.1 条目由 CC BY-NC-SA 4.0 更正为实际的 CC BY-NC 4.0

### 移除

- 删除过时的尼斯分类 NCL12-2025 旧版目录（约 1.1M）及 SKILL.md / README.md / legal-basis-index.md 中的关联引用，避免双版本并行带来的检索歧义

## [1.5.4] - 2026-04-10

### 修复

- **无效引用移除**：从 `SKILL.md` 的关键参考资料中移除不存在的 `README.md` 引用，避免误导执行路径

### 文档完善

- `SKILL.md` 当前关键参考资料统一收敛到 `references/` 与 `templates/` 下的实际存在文件
- 2026-04-22：按独立仓库 README 新规范重写首页，补充中国商标申请定位、典型咨询场景、申请材料产物、安装依赖、使用边界、核心设计、关键文件、Legal Skills 关联项目导流、作者联系入口和微信二维码

## [1.5.3] - 2026-03-24

### 新增

- 新增"适用范围"章节，明确本技能的适用边界：
  - 主要适用于中国大陆商标注册申请
  - 法律依据均为中国国内法律法规
  - 类别规划部分可适用于国际商标申请（尼斯分类为国际标准）
  - 可注册性初筛等法律判断内容仅适用于中国商标申请
  - 服务主体为中国执业律师，仅具备中国大陆法律服务资质

### 改进

- 更新 description 字段，明确"面向中国商标申请"和"基于尼斯分类（国际商标分类），引用中国法律法规"

## [1.5.2] - 2026-03-24

### 修正

- 版本号更新，用于重新发布到 ClawHub

## [1.5.1] - 2026-03-24

### 修正

- 更新 license 为 CC BY-NC 4.0（非商业用途授权）

## [1.5.0] - 2026-03-24

### 新增

- **商标说明撰写功能**：新增商标说明输出模块，支持申请材料准备阶段
- **图形商标分析流程**：对于图形/组合商标，集成图像理解工具（MCP）分析商标设计特征
- **商品清单生成**：基于官方模板 `templates/导入商品信息.xlsx` 生成可导入商标系统的 Excel 文件
- **申请材料归档**：新增 `archive/` 目录结构，支持申请方案、商品清单、商标说明的归档

### 改进

- **执行流程重构**：分为两阶段
  - 阶段一：咨询与规划（类别规划、可注册性初筛）
  - 阶段二：申请材料准备（商品清单、商标说明、归档）
- **触发条件扩展**：新增"客户已确定设计方案，需要撰写商标说明"和"需要准备商标申请材料"两个触发场景

### 文档完善

- 更新 `SKILL.md`：新增商标说明撰写、图形商标分析流程、商品清单输出格式等章节
- 更新 `references/trademark-description-guide.md`：
  - 新增"图形/组合商标分析流程"专节
  - 新增图像理解工具使用说明（`mcp__zai-mcp-server__analyze_image` 等）
  - 新增分析提示词模板和设计特征描述技巧
- 新增 `templates/导入商品信息.xlsx`：官方商品清单导入模板

### 依赖

- 新增 Python 包依赖：`openpyxl`（用于生成 Excel 商品清单）

## [1.4.6] - 2026-02-08

### 修复

- 修复 `references/legal-basis/trademark-infringement-criteria-interpretation-and-application.md` 案例21中的明显 OCR 错句，恢复段落可读性
- 修复“信息不足时风险等级输出”规则冲突：统一使用“待补充（信息不足，暂不评级）”

### 文档完善

- 同步更新 `SKILL.md`、`references/output-contract.md`、`references/service-intake-checklist.md`、`references/registrability-prescreen-guide.md` 的风险口径
- 在 `DECISIONS.md` 新增本轮决策（D018），在 `TASKS.md` 新增并勾选本轮任务

## [1.4.5] - 2026-02-08

### 改进

- 取消“双轨交付”，统一为单一 Markdown 结构化报告
- `references/output-contract.md` 删除结构化 JSON 交付块，避免执行分叉

### 文档完善

- `SKILL.md`、`README.md` 同步更新为“仅输出一个版本”
- 在 `DECISIONS.md` 新增本轮决策（D017），在 `TASKS.md` 新增并勾选本轮任务

## [1.4.4] - 2026-02-08

### 改进

- 明确交付采用“双轨”：客户正式版仅输出 Markdown，内部留档/系统对接版可附加结构化 JSON
- 将 `references/output-contract.md` 的结构化区块调整为“仅内部版，可选”，避免正式文档出现 JSON

### 文档完善

- `SKILL.md`、`README.md` 同步补充“正式版不含 JSON”的约束说明
- 在 `DECISIONS.md` 新增本轮决策（D016），在 `TASKS.md` 新增并勾选本轮任务

## [1.4.3] - 2026-02-08

### 改进

- 将“免责声明 + 升级建议”从可选提示升级为每次交付的强制输出要求
- 在高风险与复杂争议场景中新增律师咨询引导：杨卫薪律师（微信 `ywxlaw`）

### 技术优化

- 在 `references/output-contract.md` 的结构化 JSON 中新增 `escalation` 字段组，支持自动化流程识别升级动作

### 文档完善

- `SKILL.md`、`references/registrability-prescreen-guide.md`、`README.md` 同步补充升级建议与律师咨询入口说明
- 在 `DECISIONS.md` 新增本轮决策（D015），在 `TASKS.md` 新增并勾选本轮任务

## [1.4.2] - 2026-02-08

### 改进

- 修复 `references/classification-planning-guide.md` 与 `references/registrability-prescreen-guide.md` 的索引路径写法，统一为相对 `references/` 目录可点击路径
- `SKILL.md` 精简为“索引入口优先”，不再展开审查指南与尼斯分类分文件范围

### 技术优化

- 在 `references/output-contract.md` 新增结构化 JSON 交付块，固定字段键名与风险等级枚举，便于自动化复用

### 文档完善

- `README.md` 明确承接 chapter/class 分文件范围说明
- 在 `DECISIONS.md` 新增本轮优化决策（D014），在 `TASKS.md` 新增并勾选本轮优化任务

## [1.4.1] - 2026-02-08

### 改进

- Skill 英文标识由 `trademark-intelligent-assistant` 调整为 `trademark-registration-assistant`
- 技能目录同步更名为 `skills/trademark-registration-assistant`

### 文档完善

- `SKILL.md` 的 `name` 字段同步改为 `trademark-registration-assistant`
- `README.md` 标题与目录树名称同步更新
- 在 `DECISIONS.md` 新增更名决策（D013），在 `TASKS.md` 新增并勾选本次更名任务

## [1.4.0] - 2026-02-08

### 新增

- 新增尼斯分类 2026 版本目录：`references/legal-basis/nice-classification-v13-2026/`
- 新增 2026 版本总索引：`references/legal-basis/nice-classification-v13-2026/nice-classification-v13-2026-index.md`

### 改进

- 基于国家知识产权局 NCL13-2026 官方对照表完成批量迁移，覆盖编码项改名、编号调整、删项与增项
- 在对应类似群补充 `2026 增加项（NCL13）` 与 `2026 修订备注（NCL13）`，增强可追溯性与检索性

### 技术优化

- 迁移流程改为直接解析官方 PDF 文本，降低本地 OCR 断行噪声对更新准确性的影响
- 保留 `nice-classification-v12-2025/` 作为历史回溯版本，形成双版本并行结构

### 文档完善

- 默认引用路径切换到 `v13-2026`：`SKILL.md`、`README.md`、`references/classification-planning-guide.md`、`references/legal-basis/legal-basis-index.md`
- 在 `DECISIONS.md` 新增迁移决策（D012），在 `TASKS.md` 新增并勾选本次迁移任务

## [1.3.4] - 2026-02-08

### 改进

- 将 3 个通用 `index.md` 重命名为语义化索引文件，便于快速区分与检索：
  - `references/legal-basis/index.md` → `references/legal-basis/legal-basis-index.md`
  - `references/legal-basis/trademark-examination-and-adjudication-guidelines/index.md` → `references/legal-basis/trademark-examination-and-adjudication-guidelines/trademark-examination-and-adjudication-guidelines-index.md`
  - `references/legal-basis/nice-classification-v12-2025/index.md` → `references/legal-basis/nice-classification-v12-2025/nice-classification-v12-2025-index.md`

### 文档完善

- 同步更新 `SKILL.md`、`README.md`、`references/legal-basis/legal-basis-index.md`、`references/classification-planning-guide.md`、`references/registrability-prescreen-guide.md` 的索引引用路径
- 在 `DECISIONS.md` 新增索引语义化命名决策（D011）
- 在 `TASKS.md` 新增并勾选本次索引命名优化任务

## [1.3.3] - 2026-02-08

### 改进

- 将审查指南目录由 `references/legal-basis/trademark-examination-and-adjudication-guidelines-20220101/` 重命名为 `references/legal-basis/trademark-examination-and-adjudication-guidelines/`
- 同步移除审查指南索引与章节标题中的 `(20220101)` 后缀，统一命名风格

### 文档完善

- 同步更新 `SKILL.md`、`README.md`、`references/legal-basis/legal-basis-index.md`、`references/registrability-prescreen-guide.md` 的引用路径
- 在 `DECISIONS.md` 新增目录去日期后缀决策（D010）
- 在 `TASKS.md` 新增并勾选本次命名精简任务

## [1.3.2] - 2026-02-08

### 改进

- 对尼斯分类与审查指南分文件执行第二轮排版精修，统一标题空格、注释块结构与段落断句风格
- 将超长注释行改为分条呈现（重点优化 `class-37.md` 的跨类似群注释），提升可读性与检索定位效率

### 修复

- 修复 OCR 导致的数字断裂（如 6 位编码被拆为 `5+1`）及个别标题/正文粘连问题（如 `chapter-27.md`）
- 清理残留的孤立 `##`/`###` 标记行，避免 Markdown 结构噪音

### 技术优化

- 完成二次质量校验：`class-01.md` 至 `class-45.md`、`chapter-01.md` 至 `chapter-43.md` 文件完整，类号标题一致
- 将尼斯分类与审查指南分文件的 `long_lines_gt260` 降为 `0`，降低上下文加载与人工复核成本

### 文档完善

- 在 `DECISIONS.md` 新增排版精修决策（D009）
- 在 `TASKS.md` 新增并勾选“第二轮精修排版”任务

## [1.3.1] - 2026-02-08

### 修复

- 完成尼斯分类分文件完整性校验：`class-01.md` 至 `class-45.md` 均存在且类号一致，无跨类串档
- 修复尼斯分类分文件中 OCR 导致的中文词内断行与空白行断词问题，提升检索与阅读连贯性

### 技术优化

- 对审查指南分章节文件执行同一套保守断行清洗策略，降低跨行断词噪声
- 保留分章节/分类目录结构与原有索引路径，不改变调用入口

### 文档完善

- 在 `DECISIONS.md` 增补 OCR 清洗与完整性校验决策（D008）
- 在 `TASKS.md` 增补并勾选本次质量校验任务

## [1.3.0] - 2026-02-08

### 新增

- 新增审查指南分文件目录：`references/legal-basis/trademark-examination-and-adjudication-guidelines/`
- 新增审查指南总索引：`references/legal-basis/trademark-examination-and-adjudication-guidelines/trademark-examination-and-adjudication-guidelines-index.md`

### 改进

- 将审查指南总表拆分为 43 个章节文件（`chapter-01.md` 至 `chapter-43.md`），支持按章按需读取
- 依据检索流程改为“先索引、再定向读取章节文件”，减少上下文消耗

### 文档完善

- 更新 `SKILL.md`、`README.md`、`references/legal-basis/legal-basis-index.md` 的新路径和使用说明
- 在 `DECISIONS.md` 追加拆分决策记录（D007）

### 技术优化

- 删除原始超长审查指南文件，降低单文件读取成本，提高检索效率

### 待办事项

- 视高频咨询场景补充“审查指南章节到风险类型”的映射索引

## [1.2.0] - 2026-02-08

### 新增

- 新增尼斯分类分文件目录：`references/legal-basis/nice-classification-v12-2025/`
- 新增尼斯分类总索引：`references/legal-basis/nice-classification-v12-2025/nice-classification-v12-2025-index.md`
- 新增法律依据总索引：`references/legal-basis/legal-basis-index.md`

### 改进

- 将尼斯分类总表拆分为 45 个类别文件（`class-01.md` 至 `class-45.md`），支持按类按需读取
- 类别规划流程改为“先索引、再定向读取类别文件”，减少上下文消耗

### 文档完善

- 更新 `SKILL.md`、`README.md`、`references/classification-planning-guide.md` 的新路径和使用说明
- 在 `DECISIONS.md` 追加拆分决策记录（D006）

### 技术优化

- 删除原始超长总表文件，降低单文件读取成本，提高检索效率

### 待办事项

- 视使用频率补充服务类（35-45）快捷索引模板
- 评估是否对侵权判断标准补充“情形到条款”反向索引

## [1.1.2] - 2026-02-08

### 改进

- 将 `references/legal-basis/` 下的法律依据文件名统一改为英文语义命名，提升跨平台与跨终端兼容性

### 文档完善

- 更新 `SKILL.md` 中法律依据示例引用为英文文件名
- 在 `DECISIONS.md` 追加依据文件命名规范化决策记录（D005）

### 技术优化

- 通过统一英文文件名减少编码与路径转义问题，便于自动化脚本和插件市场消费

## [1.1.1] - 2026-02-08

### 改进

- 删除 `archive/` 下的历史资料与本地环境残留文件，简化技能目录结构

### 文档完善

- 更新 `README.md` 的目录结构与说明，移除对 `archive/` 的引用
- 在 `DECISIONS.md` 追加目录清理决策记录（D004）

### 技术优化

- 保留服务化主路径：`SKILL.md` + `references/` + 协作文档，减少非必要上下文噪音

## [1.1.0] - 2026-02-07

### 新增

- 新增服务化参考文档：
  - `references/service-intake-checklist.md`
  - `references/classification-planning-guide.md`
  - `references/registrability-prescreen-guide.md`
  - `references/output-contract.md`

### 改进

- 将 Skill 核心能力从 Coze 部署导向改为通用服务导向，支持直接执行商标类别规划与可注册性初筛
- 将知识依据目录统一为 `references/legal-basis/`，与服务规则分离

### 文档完善

- 重写 `SKILL.md`，明确触发条件、输入要求、执行流程、输出要求和服务边界
- 重写 `README.md`，明确“非 Coze 依赖”的使用方式
- 在 `DECISIONS.md` 追加去 Coze 化决策记录（D003）

### 技术优化

- 将 Coze 历史资料归档到 `archive/legacy-coze/`，减少主流程上下文噪音
- 将本地环境残留文件归档到 `archive/local-artifacts/`，清理技能根目录结构

### 待办事项

- 增补脚本化工具以支持标准化输出
- 建立案例回归测试与版本验收机制

## [1.0.1] - 2026-02-07

### 改进

- 统一 Skill 英文标识：目录名由 `skills/商标智能助手` 调整为 `skills/trademark-intelligent-assistant`
- `SKILL.md` 的 `name` 字段同步改为 `trademark-intelligent-assistant`，保持与目录名一致

### 文档完善

- 同步修正 `README.md`、`TASKS.md` 的路径与命名引用
- 在 `DECISIONS.md` 追加命名标准化决策记录（D002）

## [1.0.0] - 2026-02-07

### 新增

- 新增 `SKILL.md`，定义技能触发场景、输入要求、工作流、输出模板与合规边界
- 新增协作文档：`DECISIONS.md`、`TASKS.md`、`CHANGELOG.md`
- 新增 `LICENSE.txt`，补充技能许可说明

### 改进

- 将原资料目录重构为 `references/knowledge-base/`、`references/coze-config/`、`references/implementation/` 三层结构

### 文档完善

- 重写 `README.md` 为 Skill 入口文档，提供使用路径与资料索引

### 技术优化

- 保留原始资料内容，仅做目录重排，降低迁移风险并提升可追溯性

### 待办事项

- 增补脚本化工具以支持标准化输出
- 建立案例回归测试与版本验收机制
