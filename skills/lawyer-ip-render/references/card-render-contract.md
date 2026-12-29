# 静态卡片渲染契约

## 1. 权威产物

- HTML 是可编辑、可追溯、可重复导出的规范中间产物。
- PNG 是用户直接查看和上传平台的正式视觉产物。
- `卡片_manifest.json` 绑定母版版本、HTML 哈希、每张 PNG 哈希、页码、角色和验证状态。
- `视觉质检报告.md` 记录机械检查结果，不代替律师专业判断或发布批准。
- `publisher_profile` 是发布身份唯一来源；HTML 与每张 PNG 必须逐页可见姓名和专业标签。

## 2. 画布契约

| 竖屏比例 | 逻辑画布（CSS / 审计） | 默认 PNG（`png_scale=2`） | 旧基准（`--png-scale 1`） |
|---|---:|---:|---:|
| `3:4` | `1080×1440` | `2160×2880` | `1080×1440` |
| `9:16` | `1080×1920` | `2160×3840` | `1080×1920` |

比例按“宽:高”书写，因此 `16:9` 是横屏，不属于本 Skill 的竖屏规格。manifest、HTML 默认预览比例和浏览器审计使用同一逻辑画布；PNG 物理尺寸等于逻辑画布乘以 `rendering.png_scale`，任一不一致即失败。

导出脚本默认 `--png-scale 2`，并把实际倍率写入 `rendering.png_scale`。独立验证器按倍率校验 PNG；兼容旧包时，缺少该字段按 1 处理。只有明确需要旧 1080 基准时才传 `--png-scale 1`。

### 旧包追加高清

仅对 0.7.0 之前已经验证的 1x 任务包，可用同一 HTML 和 `--force-device-scale-factor=2` 追加 `04-高清2x-PNG/`。这不会改变旧包的 1x 验证状态；HTML 后续变化时，1x 与 2x 都必须重导。新包的 `01-可直接发布PNG/` 已默认是 2x，无需再建补充目录。

## 3. 输出路由

按以下优先级：

1. 用户显式给出的 `--output-dir`。
2. 当前项目绝对路径下的 `律师IP内容产出/`。
3. 当前用户桌面的 `律师IP内容产出/`。

项目路径由调用 Agent 明确传给 `--project-dir`。脚本不猜测案件归属，不读取用户其他目录寻找项目，也不写入 Skill 安装目录。

## 4. 状态

```text
content_brief.status=master_approved + approvals.master_approved=true
  + render_handoff.ready=true + 对外稿 approvals.publisher_identity_approved=true
  → 卡片_manifest.rendering.status=rendered_needs_verification
  → 卡片_manifest.rendering.status=verified_needs_publish_approval
  → content_brief.status=publish_approved（仅律师可置）
```

交接 manifest 的顶层 `master_version` 必须为 `v1`、`v2` 等正整数版本。`render_handoff.evidence` 必须包含相同的 `master_version` 和 `files` 对象；后者以三个规定文件名为键，值为各自文件原始字节的 64 位小写 SHA-256。摘要由准备交接的一方在材料和律师复核确定后填写，导出器只核对，不替上游生成或补齐批准。

可在已授权的本地审核目录计算 `files` 对象，再由交接方填写到当前 manifest；此命令不设置任何批准：

```bash
python3 -c 'import hashlib,json,pathlib,sys; p=pathlib.Path(sys.argv[1]); names=["卡片文案与排版.md","主张台账.json","律师复核记录.md"]; print(json.dumps({n:hashlib.sha256((p/n).read_bytes()).hexdigest() for n in names},ensure_ascii=False,indent=2))' "<本地审核目录>"
```

在本技能目录运行 `python3 scripts/card_evidence.py --folder "<本机复核目录>" --master-version v1` 获取 `render_handoff.evidence` 对象。只输出版本和三份文件的摘要，不会修改源文件、清单或批准状态。替换版本号前确认所指向的母版。三份文件的版本声明和复核标记采用以下格式。

- `卡片文案与排版.md` 含唯一独立行 `master_version: v1`（替换为当前版本）。
- `主张台账.json` 为对象，含相同的 `master_version` 和非空的 `claims` 数组；每项至少含 `C-001` 形式的 `id` 和非空 `claim`，其余仍按上游主张台账契约填写。
- `律师复核记录.md` 含唯一独立行 `master_version: v1` 和 `master_approved: true`；记录正文仍由律师逐项完成。manifest 的 `approvals.review_record` 必须为 `律师复核记录.md`。

### 旧版 Draft 交接补齐

旧版 Draft 可能已给出文案、台账和复核记录，但未按上述格式声明版本或提供摘要。先暂停导出并交回 Draft/交接方，确认当前母版版本、三份材料内容和律师对该版本的实际复核；版本或批准无法确认时不得推断、代签或置就绪。由交接方按上面的格式补齐版本、台账和复核记录，保留原有主张及复核正文；仅律师实际完成复核后才能写 `master_approved: true`。将确认的版本写入 manifest 顶层，`approvals.review_record` 写 `律师复核记录.md`。

在 Render 技能目录使用上述 `scripts/card_evidence.py` 命令，对本地三份已核材料生成完整的 `render_handoff.evidence` 对象并填入 manifest。生成失败就修正材料并重算；任何材料变化都须重新核对、重新计算摘要。交接方核对其余布局、身份和批准条件后才可重新设 `render_handoff.ready=true`；对外展示仍须律师批准。旧交付包不能直接继承验证状态，须重新导出和独立验证。

三项文件必须以 `--supporting` 显式提供，复制到本地任务目录 `02-卡片文案与审核/`。导出前检查版本、摘要和必需文件，并对复制结果复检；导出记录把当前版本与证据快照写入 `rendering`。独立验证重新读取本地材料，逐项复算摘要并比对交接和渲染快照。旧交付包缺这些记录时必须补齐当前交接材料并重新导出，不得继承旧通过状态。校验只证明所记录材料与版本的一致性，不能证明内容与 HTML 的语义一致、律师身份或签核真实性，也不能防止同时篡改所有材料和清单；这些仍须由律师和可信交接过程复核。审核目录可能含敏感信息，只保留本机受控副本，不随 PNG 分享或上传。

以下任一变化都使旧 PNG 失效：

- 母版版本、卡片文案、主张台账、律师复核记录或其交接摘要变化；
- HTML 内容变化；
- 页数或页面角色变化；
- 页面骨架、密度策略或下半屏承载物变化；
- `publisher_profile` 的姓名、专业标签或分享范围变化；
- PNG 文件变化、缺失或尺寸变化。

验证器重新计算真实文件哈希，不采信 manifest 里的自报 `passed`。

导出和独立验证均要求当前审批信号为 JSON 布尔值 `true`：`approvals.master_approved`、`render_handoff.ready`，以及对外稿的 `approvals.publisher_identity_approved`。字符串 `"true"` / `"false"`、数字、数组、对象、`null` 和缺失值不代表批准；`approvals` 与 `render_handoff` 本身必须是对象。验证时审批已撤回或状态不再是 `master_approved` / `publish_approved`，即使 HTML / PNG 哈希未变化也不能重新签发通过状态。此检查只核对现有信号，不代替律师签核；内部稿仍不要求对外身份批准。

## 5. 失败语义

| 情况 | 行为 |
|---|---|
| manifest 未获律师母版签核或未准备视觉交接 | 停止正式 PNG 导出，提示补全 `律师复核记录.md` 与 `render_handoff.ready` |
| 必需材料缺失、内容摘要或母版版本不一致 | 逐项指出问题并停止导出或独立验证；补齐并核实后重新交接 |
| 画布不是 `3:4` 或 `9:16` | 停止导出；若写成 `16:9`，提示改为竖屏 `9:16` |
| CLI 比例与 manifest 不一致 | 停止导出，不猜测、不拉伸、不裁切 |
| 找不到浏览器 | 保留输入 HTML，报告“PNG 未生成”，退出非零 |
| 输出目录已有文件 | 不覆盖，要求使用新目录或新时间戳 |
| 文本装不下 | 退回 `lawyer-ip-draft` 缩短，不改法律含义 |
| 缺少逐页布局计划 | 停止导出；要求 `lawyer-ip-draft` 补齐角色、骨架、密度和下半屏承载物 |
| 骨架连续重复或模块层级不足 | 停止导出或独立验证失败；不得用空白和等大盒子凑版 |
| 身份缺失、占位或未获对外批准 | 停止导出，退回律师确认 |
| 任一页姓名或标签漂移、缺失或裁切 | 独立验证失败；不得只保留封面署名 |
| 某张截图失败 | 保留诊断信息，整个任务不标完成 |
| 独立验证失败 | manifest 保持待验证或失败状态，不打开成品目录 |
| HTML 正文出现字面 `\n` 转义符 | 生成缺陷；多行标题改用 `<br>`，导出器与独立验证器均阻断 |

## 6. 权限与隐私

- 只读取用户明确提供的 HTML、manifest 和支持文件。
- 只写入解析后的单个任务目录。
- 不联网、不上传、不安装依赖、不自动发布。
- 只展示律师明确批准的姓名和专业标签；不从素材中追加手机号、微信、地址或律所信息。
- 自动打开目录只在独立验证成功后执行；使用 `--no-open` 可关闭。
