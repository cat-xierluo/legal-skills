# 法律检索 (legal-research)

从案情、文书和争点中发现应当检索的要素，使用当前可用的工具查法条、类案与主体信息，核验后按需形成规范报告。

## 快速开始

提供待判断的问题或供分析的材料。需要查证时，技能按任务发现当前会话已接入的法律检索 MCP，遵循用户指定和工具实际参数。现有依据已足够时直接复用。工具不可用时，可回查已提供的原文或官方来源，也可整理待核检索清单。[工具选择](references/05-tool-discovery.md)

## 从材料到检索

1. 读手头的起诉状、答辩、证据目录、庭审记录或既有分析，提炼待判断的问题、决定性事实、检索命题和所需法源。
2. 查法条时核对位阶和时效，查案例时核对决定性事实和裁判理由，查主体信息时核对登记与实际关系。多争点相互牵制时按需展开 [深度研究](references/07-research-middleware.md)。
3. 用[材料对照](references/12-material-questions.md)区分查法与补证。复核旧报告时，从原始问题反查遗漏，按[充分性标准](references/13-coverage-review.md)说明可用的结论和下一步。可选的 CSV 核对脚本检查漏项和记录一致性。

## 类案检索与法院报告

把争议拆成裁判命题，检索并取得裁判文书全文或公开文本核验，再用 [类案检索汇总表](templates/research-matrix.md) 记录各案的支持、限制或反向理由。需要提交法院时，用 [Word](templates/similar-case-report.docx) 或 [Markdown](templates/similar-case-report.md) 固定模板形成四栏报告，并按 [附件规则](references/11-court-bundle.md) 给裁判文书编号、回填页码、整段高亮裁判理由后合并为一个 PDF。详见 [类案检索](references/10-case-research.md)。

## 生成报告

[法律检索报告模板](templates/legal-research-report.md)按结论与前提、检索命题与分析、精选依据、检索范围及待核事项编排。保留可回查的出处和决定性依据。研究报告与法院用类案报告各自使用对应格式。[报告结构](references/03-report-consolidation.md)

## 版本迁移

`legal-research` 2.0.0 由 `yuandian-law-search` 演进，类案检索成为其中一个专项。集成方应改用 `legal-research` 入口和宿主已连接的 MCP。旧版 CLI 及其输入合同随历史发布包保留。
