# PDF 单项工具参数参考

本文档收纳 `SKILL.md` 中不需要常驻加载的命令细节。默认一键流程仍以 `scripts/pdf-preprocess-ocr.py` 为入口。

## 输出命名规则

- 输出文件不覆盖原始文件。
- 原文件名已有日期前缀时原样保留。
- 输出路径冲突时在文件名末尾追加 `_1`、`_2` 等序号。
- 示例：`合同.pdf` -> `合同_已处理.pdf`；若同名文件已存在，则为 `合同_已处理_1.pdf`。

## 预处理参数

```bash
# 一键预处理 + OCR
python3 scripts/pdf-preprocess-ocr.py --input input.pdf --output output.pdf

# 只预处理，不 OCR
python3 scripts/pdf-preprocess-ocr.py --input input.pdf --output output.pdf --preprocess-only

# 只页面矫正，不压缩、不 OCR
python3 scripts/pdf-preprocess-ocr.py --input input.pdf --output output.pdf \
  --preprocess-only --no-compress

# 页面方向已正确的大文件提速
python3 scripts/pdf-preprocess-ocr.py --input input.pdf --output output.pdf \
  --skip-coarse-rotation --preprocess-jobs 6 --preprocess-chunk-pages 80

# 需要裁剪白边时显式启用
python3 scripts/pdf-preprocess-ocr.py --input input.pdf --output output.pdf --enable-crop

# 确需处理超大栅格时调高单页像素上限；0 表示关闭保护（高内存风险）
python3 scripts/pdf-preprocess-ocr.py --input input.pdf --output output.pdf \
  --max-preprocess-megapixels 40
```

默认 `medium` 合并输出参数：

| 档位 | 预处理 DPI | JPEG 质量 | 色度子采样 | 适用场景 |
| --- | ---: | ---: | ---: | --- |
| `low` | 300 | 85 | 0 | 打印或高清保留 |
| `medium` | 200 | 72 | 1 | 默认，兼顾法院上传与放大阅读 |
| `high` | 130 | 45 | 2 | 文件大小限制严格 |

表中 DPI 是目标值。默认单页像素上限为 25MP；当手机图片 PDF 把 2305×3310 像素直接写成 2305×3310 point 等异常物理页面尺寸时，统一入口会自动降低实际 DPI，避免预处理生成超大位图后又被 OCR 的 `--skip-big` 跳过。普通 A4、Letter 页面通常不会触发。

## 拍照件规整参数

```bash
# 默认流程包含纸边透视、无纸边内容主体识别、表框精校、去阴影和 A4 排版
python3 scripts/pdf-photo-normalize.py \
  --input photo.jpg --output photo.pdf \
  --report /tmp/photo-report.json --debug-image /tmp/photo-debug.jpg

# 按校正后的纸面比例设置 PDF 页框
python3 scripts/pdf-photo-normalize.py \
  --input photo.jpg --output photo.pdf --page-size original

# 淡墨材料可减轻附加对比度增强
python3 scripts/pdf-photo-normalize.py \
  --input photo.jpg --output photo.pdf --contrast-strength 0.3

# 明确指定方向，跳过 Tesseract OSD
python3 scripts/pdf-photo-normalize.py \
  --input photo.jpg --output photo.pdf --rotate 90

# 多张照片逐页规整后合并；目录内按自然文件名排序
python3 scripts/pdf-photo-batch.py \
  --input /path/to/photo-dir --output merged.pdf \
  --report /tmp/photo-batch-report.json

# 纸边检测不可靠时手动指定四角，并输出黑白页面
python3 scripts/pdf-photo-normalize.py \
  --input photo.jpg --output photo.pdf \
  --quad "0.100,0.094,0.897,0.105,0.940,0.976,0.086,0.966" --bw

# 批量入口按文件名覆盖四角，其余照片继续自动检测
python3 scripts/pdf-photo-batch.py \
  --input /path/to/photo-dir --output merged.pdf \
  --quad-file /tmp/quads.json --bw
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--document-type` | `paper` | 直接拍摄的中国居民身份证用 `id-card`，据卡边校正透视并保留卡面色彩 |
| `--page-size` | `a4` | A4 页框为 210 × 297 mm，横纵随纸面方向。纸边通过检测时，校正后的纸面铺满 A4。`auto` 按纸面比例选页，选中 A4 时采用同样规则。`letter` 等比居中，`original` 保留校正后的纸面估计比例 |
| `--rotate` | `auto` | 应用 EXIF 方向后，使用可用的 Tesseract OSD 检查 90° 倍数方向。也可指定顺时针角度 |
| `--illumination-strength` | `0.78` | 亮度阴影归一强度，取值 0–1 |
| `--contrast-strength` | `0.7` | 附加亮度曲线强度，取值 0–1。设 `0` 保留基础去阴影与局部对比度处理 |
| `--quad` | 无 | 手动指定纸面四角，`x1,y1,x2,y2,x3,y3,x4,y4`，0–1 归一化坐标（相对 EXIF 转正后的画面），顺序任意；传入后跳过纸边检测与内容主体 fallback，仍执行表框与正文纠斜，选用 A4 时铺满页框 |
| `--bw` | 关闭 | 输出黑白页面。用形态学闭运算估计纸面背景并做除法归一，再按上下阈值柔和二值化，跳过阴影归一与对比度曲线 |
| `--bw-high` | 自动 | 黑白化上阈值，高于该值视为纸面。与 `--bw-low` 同时填写时使用手动值，两者都留空则按页自动估计。须满足 `0 <= --bw-low < --bw-high <= 255` |
| `--bw-low` | 自动 | 黑白化下阈值，低于该值视为墨迹。阈值之间的像素保留灰阶过渡。与 `--bw-high` 同时填写时使用手动值，两者都留空则按页自动估计 |
| `--dpi` | `300` | 输出栅格分辨率。标准页框的物理尺寸固定 |
| `--jpeg-quality` | `90` | PDF 内嵌 JPEG 质量 |
| `--report` | 无 | 输出 JSON 报告，记录纸面四角及其来源、方向、表框精校状态和校正前的角度、亮度离散指标、页面和内容尺寸 |
| `--debug-image` | 无 | 在原图上标出检测到的纸面四边 |

批量入口另有 `--quad-file`：JSON 对象，键为照片文件名，值为 4 个 `[x, y]` 归一化坐标点；文件名不匹配任何输入照片时报错，未列出的照片沿用自动检测。手动四角的报告 `quad.source` 为 `manual`，调试图沿用红色框。

四角顺序任意：内部按质心极角排成环，再取 `x + y` 最小（最靠近画面左上方）的角作为左上角起点；两个角在该值上几乎并列时，取上边为短边的那一个，使竖版页面保持竖直。该规则在照片相对正放约 45° 以内成立，且不受透视造成的对边倾斜差异影响。侧拍超过约 45° 时上方向存在几何歧义，成品可能横竖颠倒，用 `--rotate 90` 或 `--rotate 270` 纠正。

表框精校适用于纸面或主体区域可定位且有连贯横竖边和多个单元格的平面表格。估计变形较大、表框残缺或纸面弯曲明显时，检查报告中的 `table_alignment.status`，并以实际渲染复核。自动裁纸边需要至少三条候选边能将纸面与较暗的外部区域区分开。纸边证据不足，或候选框外有成片中性的深色痕迹（墨迹、电线、深色打印）时，进入内容主体 fallback；深色木桌、上漆桌面在灯光下的有色反光不再单独触发拒绝。

2.18.3 起，如果只有一条纸边完全出画、另外三条边有足够长的可见纸边支持，可按近似平行的对边和 A 系列矩形比例外推。两处可见角须在画面内，补全的整条边须落在同一画面边界之外，投影到画面内的轮廓须和可见纸面高度重合。缺失过多、多个相邻边出画、明显侧拍或轮廓不吻合时按内容主体规则回退。报告 `quad.source` 为 `paper_edges_extrapolated`，`quad.completed_edges` 给出估计边的方位，四角像素坐标可以超出原图。画外区域留白，A4 与普通纸边使用相同的铺满规则，`original` 使用补全后的纸面估计比例。

有色桌面的反光与纸面粘连时，脚本还可从轮廓重新定位四条可见长边。可见纸边裁切贴合局部明暗或饱和度变化，折角处与纸外连通的小块高饱和背景补白。

内容主体 fallback 使用本地自适应墨迹和形态学文本行检测，按横向重叠和纵向邻近聚簇，选择墨迹面积最大的主文书簇，并纳入邻近的印章、签名等非文本痕迹。至少需要 5 个文本行、主体墨迹覆盖率不低于 55%、主体面积在 15%–92% 且比例合理。重叠页中未被选择的文本行记为 `secondary_component_count`，纳入的非文本痕迹记为 `artifact_component_count`。证据不足或纳入痕迹后候选框过宽时不裁剪，不把半页主体补成完整 A4。报告 `quad.source` 为 `content_subject`，调试图使用绿色框；完整纸边仍为红色框。

主体框生成后，还需在原检测图中估算框外可能丢弃的文字行墨迹。框外面积按每个文字行连通域的包围框与实际墨迹面积估算上界，占检测到的文字行墨迹面积达到 5% 时保留整幅照片。另检测稀疏横竖线网，当可靠表格明显越出候选框时也保留整图。该估算是保守的图像指标，不能换算为 OCR 字符丢失比例。文字和表格识别可能漏检，仍需逐页查看成品。

裁切风险回退时，`quad.source=full_image`，`quad.content_subject.status=rejected_crop`，`reason` 为 `outside_text` 或 `outside_table`，同时记录检测图大小、候选框 `candidate_bbox`（检测图像素坐标）和 `outside_text_fraction`。批量入口在终端提示相关页码，并在指定报告中写入 `review_pages`。检查这些页的方向、正文和签章，必要时指定 `--rotate` 或手动四角后重跑。此检查用于纸边检测失败后的内容主体裁切。

2.16.1 起，“非文本痕迹”仅指通过归属检验的高饱和彩色印章/签章；存在可靠旁页文本行证据时，只有明显更近主文书的印章会保留。底缘仅剔除宽而稀疏的深色地面条带，并用延续到底的暗区识别纸张与桌面边界；密实贴底正文、页脚和签名日期行保留，主体框底部只保留较小排版余量。

2.16.2 起，带长竖线支持的稀疏线网会作为空白表格参与主体边界；表框轮廓不完整时，至少三条稀疏规则线按去重覆盖率恢复上下边界，左右端点范围内的竖线区间合并后须覆盖上下边界才触发空间校正。仅两条轮廓线、孤立横线、错位端点加远端竖线、稠密正文行、布纹或阴影不触发。

2.17.0 起，表框证据不可用时继续用字符级墨迹做整页和三段投影倾角检测。至少两段方向一致、中位角超过 0.3° 且不超过 5° 时旋正并扩展画布；角度冲突、证据不足或超过安全角时保留原方向。连贯表框优先；横线簇候选若使多段正文明显变斜则拒绝，报告记录 `text_deskew` 的检测角、分段角和决策状态。

2.17.1 起，所有可用分段角必须与选中中位角同向，且至少两段差值不超过 1.2°；任一反向段或中位数支持不足都会使页面保持原方向。同向但跨度较大的分段可对应页面弯曲，仍允许用中位角纠偏。线簇校正后若正文残余倾角仍超过 0.3°，也拒绝该候选并回到正文投影决策。

2.17.2 起，检测到栏间空隙，且空隙两侧在至少两个对应分段均有足够字符时，正文旋正改用两栏各自的倾角。两栏角差超过 0.6° 或在需要旋正时方向冲突，保留原方向。可用时在 `text_deskew.column_angles_deg` 记录两栏角度。未检测到可靠栏间空隙的页面沿用上中下分段决策。

单张入口一次处理一张单帧照片。多页 TIFF 或其他多帧图像须先拆为单页再处理。批量入口可传多个文件或目录，目录内按自然文件名排序；每张生成一页，全部成功后才写出合并 PDF。PDF 和报告均须指向尚不存在的新文件，已有文件请另选文件名重试。

### 身份证拍照件

`--document-type id-card` 适用于每张照片里有一张中国居民身份证的实物卡面。用正面、反面的顺序传入两个文件，可得到各占一页的 PDF。

- 先把独立的可见边缘片段拟合为四条边，并复核精调后的边缘支持。允许一条卡边局部被反光打断。边缘证据不足、多个候选难以区分，或候选外另有三条可见边支持更大的出画轮廓时，保留整张照片并记为 `quad.source: full_image`。定位成功记为 `id_card_edges`。
- `--page-size original` 和 `auto` 输出 85.60 × 53.98 mm 的矩形卡片页，四角保留投影后的照片像素。指定 A4 或 Letter 时卡片等比居中。卡片模式默认保留原有色彩，跳过纸张用的表框、正文纠斜和亮度增强。
- `--rotate auto` 使用本机 Tesseract 的简体中文语言包（`chi_sim`）和 Python `pytesseract`，按卡片比例预览两种长短轴及各自的正反方向，依据身份证固定字段决定最终的透视映射。成功记为 `rotation_reason: id_card_labels`。OCR 不可用或字段证据不足时保留几何对齐后的方向，报告记为 `id_card_orientation_unverified:…`。也可指定顺时针角度，90° 或 270° 会在透视校正时交换长短轴，成品仍是横向卡片比例。

## OCR 参数

```bash
# 默认 auto
python3 scripts/pdf-ocr.py -i input.pdf -o output.pdf

# 仅对无文字层页面做 OCR
python3 scripts/pdf-ocr.py -i input.pdf -o output.pdf --mode skip

# 强制全量重建 OCR 层，高风险
python3 scripts/pdf-ocr.py -i input.pdf -o output.pdf --mode force

# 已预处理文件，不重复 rotate/deskew
python3 scripts/pdf-ocr.py -i preprocessed.pdf -o output.pdf --preprocessed

# 兼容旧参数；auto 已全程本地，不再读取 API 顺序
python3 scripts/pdf-ocr.py -i input.pdf -o output.pdf \
  --backend auto --api-order paddle,mineru

# 兼容旧参数；auto 默认不上传
python3 scripts/pdf-ocr.py -i input.pdf -o output.pdf --local-only

# 电子/混合 PDF 只有在明确接受矢量、文字和批注层被栅格化的风险时才强制预处理
python3 scripts/pdf-preprocess-ocr.py -i input.pdf -o output.pdf --force-raster-preprocess
```

## 压缩参数

单独压缩只在用户明确要求“压缩 PDF”时执行。

```bash
# 默认中等压缩
python3 scripts/pdf-compress.py -i input.pdf -o output.pdf

# 指定压缩级别
python3 scripts/pdf-compress.py -i input.pdf -o output.pdf --level high

# 移除元数据
python3 scripts/pdf-compress.py -i input.pdf -o output.pdf --remove-metadata
```

独立压缩脚本的参数与统一入口的合并输出参数不是同一套实现；统一入口的 `medium` 默认更偏扫描件文字清晰度。

| 级别 | JPEG 质量 | 等效 DPI | 适用场景 |
| --- | ---: | --- | --- |
| `low` | 85 | 300 DPI | 打印 |
| `medium` | 65 | 200 DPI | 屏幕阅读 |
| `high` | 45 | 150 DPI | 小体积归档 |

## 页码参数

```bash
# 默认：底端右边，Helvetica 15pt，上10mm/下5mm/左右15mm
python3 scripts/pdf-add-page-numbers.py -i input.pdf -o output.pdf

# 自定义位置和字体大小
python3 scripts/pdf-add-page-numbers.py -i input.pdf -o output.pdf \
  --position bottom-center --font-size 12

# 自定义边距
python3 scripts/pdf-add-page-numbers.py -i input.pdf -o output.pdf \
  --margin-top 15 --margin-bottom 10

# 从第 5 页开始编号
python3 scripts/pdf-add-page-numbers.py -i input.pdf -o output.pdf --start 5

# 使用 Times 字体
python3 scripts/pdf-add-page-numbers.py -i input.pdf -o output.pdf --font times
```

页码位置：`bottom-right`、`bottom-center`、`bottom-left`、`top-right`、`top-center`、`top-left`。

字体：`helv`、`times`、`cour`。

## 合并参数

```bash
# 基本合并
python3 scripts/pdf-merge.py -i file1.pdf file2.pdf file3.pdf -o merged.pdf

# 合并并为每个文件独立编号
python3 scripts/pdf-merge.py -i file1.pdf file2.pdf -o merged.pdf --add-numbers

# 合并并全局连续编号
python3 scripts/pdf-merge.py -i file1.pdf file2.pdf -o merged.pdf --add-numbers --continuous

# 自定义页码位置和字体
python3 scripts/pdf-merge.py -i file1.pdf file2.pdf -o merged.pdf \
  --add-numbers --position bottom-center --font-size 12
```

合并只做合并和可选编号，不自动预处理输入文件。所有指定输入必需存在且为可读非空 PDF，任一输入或页数核对不通过即整批拒绝。候选 PDF 完整写入同目录临时文件并核对页数后排他发布，输出重名自动加序号，以实际输出路径为准，失败不覆盖原件或输出半成品。
