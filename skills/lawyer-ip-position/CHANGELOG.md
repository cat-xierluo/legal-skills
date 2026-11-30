# Changelog

## 0.3.0 - 2026-08-23

- 增加发布身份首次使用闸门：项目中没有已确认 `publisher_profile` 时，先询问律师姓名、专业标签与分享范围，再向 Planner 交接。
- 发布身份保存到律师指定位置或项目工作目录，不写入 Skill 安装目录，也不混入 `position.yaml`。

## 0.2.0 - 2026-08-11

- 以 `lawyer-ip-position` 取代旧的 `lawyer-content-positioner`。
- 定位状态改为本目录自有的 `assets/position.yaml`；借鉴成熟套件的方法，但不共享运行时状态。
