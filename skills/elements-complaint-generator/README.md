# elements-complaint-generator · 要素式起诉状生成器

把律师已写好的**常规起诉状**（Markdown / docx / 对话口述）转换为最高法**法〔2025〕82 号**《部分案件起诉状、答辩状示范文本》（2025-07-14 全国推广）形态的**要素式 Word 候选文书**。产物默认经过 DOCX 结构与正式版 LibreOffice 真实渲染门禁；法律内容、签章位置和当地法院要求仍由律师复核。

## 快速使用

```bash
# 三段式：① 案由匹配 → ② Agent 抽要素（用户复核）→ ③ 渲染 docx
python scripts/fill_template.py \
  --case-type 09-private-lending \     # 或 05-divorce / 06-sale / 60-enforcement / 两位编号
  --elements 案件/elements.json \
  --output 案件/要素式起诉状.docx

# 批量模式（金融机构批量场景）
python scripts/fill_template.py --batch 目录/ --output 目录/
```

如云端 LibreOffice 预览确认窄是/否选项框发生彩色符号回退或标签与方框拆行，可明确选择 `--checkbox-symbol-compatibility`。仅更换已选狭窄表格单元格（含合并格）中两个框的本机验证符号字体，默认不启用；无可验证字体会拒绝生成，真实 Word/WPS 仍须复验。 24 专利惩罚性赔偿的两框与跨段公式原位填写，不再整段重写或由空值推定选项；实际赔偿资格、计算依据及最终版式仍须律师复核。

若 24 发明专利 / 25 外观设计民事起诉状的行政确权附件在 LibreOffice 预览中出现跨页只有数据、没有列标签，可显式试用 `--patent-admin-annex-compatibility`（默认不启用，批量模式也须显式传入）。仅定位该附件的既有横版节及三行表：前两行重复元数据和列标题，第三高数据行允许自然分页，输出该节底边距由400调整为1200 twips避免页码压线。原模板、其他表与节保持不动。独立检查器 `scripts/layout_gate.py` 也应传入同名参数。实测仅限 24/25 合成长短样本与 LibreOffice 开发版预览，不等于正式版门禁或 Word/WPS 原生验收；交付前须在目标编辑器确认全部15列、页脚与分页。

## 覆盖范围

| 层级 | 案由数 | 说明 |
|---|---|---|
| **精调级** | **26** | 上册 01-21 全覆盖（离婚/买卖/金融借款/民间借贷/信用卡/房屋买卖/租赁/融资租赁/建工/物业/劳动/证券/保险×4/交通）+ 中册知产 22-30 全覆盖 + 60 强制执行 |
| 通用级 | 42 | 当事人（自然人+法人）+ 标题填空 + 唯一标签 + 调解 + 具状 + **通用勾选** + 多当事人扩容 |
| 答辩/意见 | 45 | 通过 `NN-answer` 路由接入答辩状 / 第三人意见陈述书；按对应骨架抽取角色字段 |

模板源：法〔2025〕82 号完整版 113 棵 OOXML 源码树（上 42 + 中 28 + 下 43），git 可 diff。

## 技术架构

```
普通起诉状 → [Agent 按 Schema 抽要素] → elements.json（人复核）
          → [纯代码 lxml 填充 + 版式归一] → 候选 docx
          → [独立 DOCX/PDF 门禁] → 通过后原子发布
```

- **Agent 负责抽取**（语义理解）：按三层 reference（通用层/路由层/案由层）产出 elements.json
- **纯代码负责填充**（确定性）：lxml 编辑 OOXML XML 树，跨 run 精确替换，并按 policy 修复字体兼容、表格几何、分节、页码和语义表头
- **独立门禁负责验收**：正式版 LibreOffice 渲染 PDF 后检查中文字形、逐表居中、列位、跨页表头、页码、残留书册页码和空白页；失败不覆盖已有目标文件

## 三层 Reference

| 层 | 文档 | 用途 |
|---|---|---|
| 通用层 | `references/common-elements.md` | 当事人/代理人/调解意愿/落款跨案由定义 |
| 路由层 | `references/case-routing.md` | 113 棵树索引（案由/册/key/支持状态/关键词） |
| 案由层 | `references/case-types/NN-*.md` + `skeletons/` | 精调定稿 + 通用级骨架 |

09专用路径仅支持单个自然人原告/被告对象和最多一个代理人；组织、多主体、未知选项不得静默生成。详见 [09字段约定](references/case-types/09-private-lending.md) 和 [本轮验证边界](references/09-content-repair-validation.md)。

## 回归保障

`bash tests/run_e2e.sh` — 内容断言与失败关闭 + 68 编号冒烟 + 113 棵静态版式矩阵 + 21 类文书家族真实 PDF 渲染矩阵。

## 依赖

- Python 3.11+ / lxml（生成与 DOCX 门禁）
- PyMuPDF（PDF 页面几何、字体与文本存活检查）
- LibreOffice 正式版（默认交付路径的 DOCX→PDF 真实渲染；开发版/alpha 不作为验收依据）

## License

CC-BY-NC · [杨卫薪律师](https://github.com/cat-xierluo/legal-skills)

行政附件兼容模式对第二行15列按位置与标题核验，并检查续页列标题；渲染器及 Word/WPS 的实际分页仍须在目标环境验收。
