# 发布身份契约（publisher_profile）

`publisher_profile` 让整套内容生产稳定携带“谁在发布、以什么专业标签发布”。它是发布元数据，不是法律主张；任何节点不得从内容、文件名或历史输出自行猜测或改写。

## 一、最小字段

```yaml
publisher_profile:
  display_name: 示例律师
  professional_tag: 法律 AI · 企业合规
  share_scope: external
```

| 字段 | 规则 |
|---|---|
| `display_name` | 律师明确确认的公开展示名，2–24 个字符；不得使用“某某律师”“律师姓名”“待补充”等占位符。 |
| `professional_tag` | 一条简短专业标签，2–24 个字符；不得含电话、微信、网址、胜诉承诺或“第一/顶级/最好”等绝对化表述。 |
| `share_scope` | `external`（对外分享）或 `internal`（内部审阅）。 |

对外发布画面即使取得授权，也不得放入手机号、微信、二维码、完整 URL 等站外引流要素。平台规则允许时，这类信息只能放在正文、评论区或主页简介，并在 `律师复核记录.md` 中留痕。内部审阅材料确有必要展示联系方式或地址时，须另行取得明确授权，标记 `share_scope: internal`，且不得流入任何对外派生稿。

## 二、权威来源与变更

- `publisher_profile` 由律师明确输入或已批准的项目配置建立；`lawyer-ip-position` 可以记录稳定的人设锚点，但不替律师填写发布身份。
- `lawyer-ip-planner`、`lawyer-ip-draft`、`lawyer-ip-render`、`lawyer-ip-reflux` 只能原样透传。
- 姓名或标签变化视为发布主体变化：所有对外派生稿回到人工复核，律师重新确认后才能正式渲染。
- 标签与本次选题明显冲突时，标记问题并请律师确认；中间节点不得静默“优化”标签。

## 三、对外展示与签核

当 `share_scope=external` 时：

1. 律师在 manifest 的 `approvals.publisher_identity_approved` 置为 `true`，Render 才能导出正式 PNG。
2. 图片卡每页页眉显示 `professional_tag`，页脚显示 `display_name`。
3. 朋友圈短文、公众号长文和海报应有可见署名或作者栏，同时展示姓名与专业标签。
4. brief、manifest、HTML 根节点和最终可见文字必须一致。
5. 空间不足时调整版式或退回 Draft 缩短其他文案；不得隐藏身份、缩成不可读字号或自行缩写。
6. 发布画面不得包含手机号、微信、二维码、完整 URL 或其他站外引流提示；律师授权不能豁免此项平台画面门禁。

## 四、五项能力的职责

| 能力 | 职责 |
|---|---|
| `lawyer-ip-position` | 可以提供人设语境；不代替律师确认发布身份。 |
| `lawyer-ip-planner` | 原样带入内容计划；不从素材补充未批准信息。 |
| `lawyer-ip-draft` | 在平台稿和 manifest 预留署名，生成供律师确认的复核记录。 |
| 律师人工复核 | 检查授权、占位符、绝对化标签、站外引流和跨文件一致性；签发身份批准。 |
| `lawyer-ip-render` / `lawyer-ip-reflux` | 前者逐页核对展示；后者保留发布主体，并在变化时标记重新复核。 |

## 五、失败语义

以下任一情况均 fail-closed：缺少姓名、标签或分享范围；对外稿未获律师身份签核；身份仍为占位符；标签含联系方式、结果承诺或绝对化宣传；对外发布画面含手机号、微信、二维码、完整 URL 或其他站外引流提示；内部审阅材料被带入对外派生稿；brief、manifest、HTML 或任一页可见署名不一致；只在封面展示身份。

## 六、首次使用必问

`publisher_profile` 的三个字段（`display_name` / `professional_tag` / `share_scope`）不得默认，也不得从历史输出、作者简介或文件名推断。`lawyer-ip-position` 首次在某个项目工作区运行时，若没有律师已确认的身份档案，必须先逐项询问并取得明确确认，才能向 Planner 交接。

- 身份确认后，将 `publisher_profile.yaml` 写到 `<项目>/lawyer-ip/state/publisher_profile.yaml`（或律师明确指定的项目状态目录），作为该项目的身份源；不得写入 Skill 安装目录。该目录与 Position / Planning 共用，形成同一项目的状态边界。
- `lawyer-ip-planner` 只把已确认身份原样带入 v2 `content_brief.md`，不得补写或优化标签。
- 换人使用视为发布主体变化：先更新身份源，并重新走 `律师复核记录.md` 人工确认；不得沿用上一人的姓名与标签。
- 首次询问获得的身份只用于当前项目生产链，不构成跨项目的永久授权。
- 内部审阅授权与对外发布授权相互独立；从 `internal` 转为 `external` 时必须移除内部联系方式 / 地址并重新人工复核。
