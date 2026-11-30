# 系列卡片布局与填充系统

本文件把 `visual-card` 中适合静态法律卡片的页面规划、模块层级和下半屏填充方法固化为 renderer 自身规则。只迁移静态方法，不依赖外部 Skill，不引入动画、Live Photo、Node 或在线资源。

## 1. 先写逐页布局计划

生成 HTML 前，为每页确定五项：

```text
Page N / role / content signal / skeleton / density / lower-fill
```

其中 `role` 回答“这一页完成什么理解任务”，`skeleton` 回答“用什么构图”，`density` 回答“信息铺多满”，`lower-fill` 回答“下半屏由什么承担功能”。没有写出下半屏承载物，不得开始 HTML。

manifest 的 `render_handoff.layout_plan` 必须逐页提交：

```json
{
  "index": 2,
  "role": "context",
  "skeleton": "editorial-hybrid",
  "density": "layered",
  "lower_fill": "feature-stack"
}
```

## 2. 允许的骨架与适用角色

| skeleton | 主要用途 | 典型模块 |
|---|---|---|
| `accent-cover` | `cover` | 大标题、唯一关键数字、价值钩子、至多两个看点 |
| `editorial-hybrid` | `context` / `comparison` | 引导条、非对称主模块、侧栏或边注、底部判断 |
| `tall-ledger` | `ledger` | 4–6 行高清单、动作与结果、底部结论 |
| `vertical-pipeline` | `workflow` | 3–5 步纵向链路、阶段标记、结果条 |
| `split-comparison` | `comparison` | 主次不等宽对比、结论条 |
| `evidence-feature` | `evidence` | 45%–65% 页面高度的证据块、说明与来源 |
| `pull-quote` | `quote` | 大字判断、上下文、来源或边界 |
| `takeaway-ledger` | `closing` | 核心判断、三条 takeaway、边界或下一步 |

密度只允许：`big-character`、`balanced`、`saturated`、`layered`。下半屏承载物只允许：`bottom-judgment`、`feature-stack`、`tall-ledger`、`caption-band`、`takeaway-stack`、`source-cta`。

4–5 页卡组至少使用 3 种不同骨架；同一骨架不得连续出现，整套最多重复两次。风格预设、颜色和字体保持一致，变化来自骨架而不是每页换皮肤。

## 3. 五区结构与纵向填充

每页按五区组织：

1. Header / meta；
2. Title / lead；
3. Evidence / body；
4. Bottom strip；
5. Footer。

硬约束：

- 卡片根使用 `justify-content: space-between` 和一致 `gap`；不得用空 flex 元素或 `margin-top:auto` 撑开页面。
- 3:4 的活跃构图覆盖至少 78%，正文/证据区原则上承担至少 36% 页面高度。
- 9:16 必须在上、中、下三个位置形成视觉锚点，底部 18%–24% 必须承担结论、边界、来源或 CTA，不得只是空白背景。
- 将页面横向切成四段时，不得有连续两段低填充；自动审计会检查。
- 内容不足时切换为 `quote`、`closing` 或减少页数，不允许靠放大空容器伪造密度。

## 4. 模块层级

除克制封面外，每个内容页必须同时有：

- `primary`：本页主要证据、清单、流程或核心判断；
- `secondary`：解释、引导、takeaway 或对比；
- `support`：边注、标签、来源、边界或行动提示。

HTML 分别标记 `data-vc-module-weight="primary|secondary|support"`。不要把所有模块做成等宽、等高、等颜色的“盒子墙”；主模块应明显更强，辅助模块只负责支撑阅读路径。

高度超过 220px 的大模块必须至少包含两类内部信息，例如“动作 + 结果”“判断 + 边界”“截图 + 说明”。在大模块上标记 `data-vc-module-large`，在内部元素上标记不同的 `data-vc-info-type`，由浏览器审计阻断空壳大框。

## 5. 封面克制

封面只允许：

- 一个 H1，字号不低于 100px；
- 恰好一个 `data-vc-key-number`；
- 恰好一句 `data-vc-value-hook`；
- 至多两个 `data-vc-highlight`。

封面不得放流程矩阵、证据墙或多组正文。封面“填满”依靠标题尺度、关键数字、上下呼应和底部判断，不靠信息堆积。

## 6. 自动验收标记

每页根节点至少包含：

```html
data-vc-card="2"
data-vc-role="context"
data-vc-skeleton="editorial-hybrid"
data-vc-density="layered"
```

对实际承担视觉面积的标题、模块、判断条和页脚使用 `data-vc-density-box`。内置浏览器审计同时检查：画布、溢出、最小字号、五区顺序、下半屏锚点、四段密度、模块层级、大模块内部信息类型、封面克制和整套骨架多样性。
