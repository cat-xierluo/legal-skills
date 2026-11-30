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

以下任一变化都使旧 PNG 失效：

- 母版版本变化；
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
