# Changelog

## 0.3.1 - 2026-08-23

- 打包：套件级契约 `content-brief-contract.md` / `publisher-identity-contract.md` 从套件根迁入本技能 `references/`，支持单技能安装；Position / Draft / Render 改经 `../lawyer-ip-planner/references/` 引用。

## 0.3.0 - 2026-08-23

- 对外内容规划新增已确认发布身份输入；Planner 只把项目级 `publisher_profile` 原样写入 v2 brief，缺失时退回 Position 首次使用闸门。
- 明确不得从素材、历史输出或作者简介推测姓名与专业标签。

## 0.2.0 - 2026-08-11

- 以 `lawyer-ip-planner` 合并旧的 `lawyer-content-topic-selector` 与 `lawyer-content-material-collector`。
- Planner 改为只读取本目录的 Content Position，并一次性交付主题、素材与风险边界。
