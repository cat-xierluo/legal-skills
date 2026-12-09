# pdf-processor 文字层对齐基线（v2.7）

2026 年 7 月 v2.7.0 研究的实验记录。研究比较了 4 种把 OCR 结果铺成 PDF 文字层的方案，在 3 份合成样本上测量关键词命中、字符错误率和文字层与页面图像的对齐度。

## 归档位置

PR #453 从 `skills/pdf-processor/references/` 移除了这批研究产物。Issue #454 将研究脚本和结果数据移至 `docs/benchmarks/`，供仓库维护者查阅。GitHub 单技能 ZIP、专家套件和 SkillHub 都从技能目录取成员文件。

## 内容

| 文件 | 说明 |
|---|---|
| `research_harness.py` | 研究脚本。读取样本，逐个方案生成双层 PDF，计算指标并输出 JSON |
| `baseline_results.json` | 改进前的原始结果，3 份样本 × 4 个方案 |
| `v27-improved_results.json` | v2.7 改进后的原始结果，3 份样本 × 4 个方案 |
| `v27-improved/v27_final_summary.json` | 改进前后的对比汇总 |

结论和对比表见 [pdf-processor 变更日志](../../../skills/pdf-processor/CHANGELOG.md)的 v2.7.0 段。三份 JSON 与提交 `1c357383b1520e22cc85dc9185293242075f6529` 中的原记录逐字节一致。本目录仅保存文本。

## 重跑条件

运行脚本需要以下环境与输入。

- 样本目录，含 `digital.pdf`、`scanned.pdf`、`skewed.pdf`、`reference.txt`、`keywords.txt`。原样本未在仓库中找到，使用自备样本时应将结果视为新实验。
- Python 依赖：`pymupdf`、`numpy`。
- 系统命令：`tesseract`（含 `chi_sim` 语言包）和 `ocrmypdf`。

```bash
python3 docs/benchmarks/pdf-processor-alignment-baseline/research_harness.py \
  --samples-dir "$SAMPLE_DIR" --results-dir "$RESULT_DIR"
```

将 `SAMPLE_DIR` 与 `RESULT_DIR` 设为样本和输出目录。默认评测同一检出下的 `skills/pdf-processor`，通过 `--skill-root` 可指定待测检出。脚本会将生成的结果和临时图像写入输出目录，建议使用 Git 检出之外的位置。

## 与技能测试的关系

本目录用于追溯 v2.7 的历史实验。自动回归从 `skills/pdf-processor/scripts/` 运行。
