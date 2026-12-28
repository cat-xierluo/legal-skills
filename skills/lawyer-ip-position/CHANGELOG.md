# Changelog

## [0.4.1] - 2026-12-26

### 修复
- 空白模板默认立场改为单值“待确认”，选项移入注释。交接前核对项目标识与立场，避免把整串选项当作已选立场。

## 0.4.0 - 2026-12-04

- 运行状态从 Skill 安装目录迁到当前项目的 `lawyer-ip/state/position.yaml`；安装目录只保留 `position.example.yaml`（参考）和 `position.template.yaml`（空白初始化模板）。
- 新增项目状态目录解析规则：律师指定项目 → `LAWYER_IP_PROJECT_DIR` → 当前工作目录的 `lawyer-ip/state/` → 询问律师；不回退安装目录，不读取其他项目状态。
- 新增 `project` 字段，Position → Planner 的 `position_snapshot` 携带项目标识。
- 旧版安装目录 `assets/position.yaml` 只在律师明确同意后迁移到当前项目；迁移后不再写回安装目录。
- 验证：`python3 ../lawyer-ip-planner/scripts/test_state_contract.py` 覆盖两项目隔离、只读安装目录和示例不被当作真实定位。

## 0.3.0 - 2026-08-23

- 增加发布身份首次使用闸门：项目中没有已确认 `publisher_profile` 时，先询问律师姓名、专业标签与分享范围，再向 Planner 交接。
- 发布身份保存到律师指定位置或项目工作目录，不写入 Skill 安装目录，也不混入 `position.yaml`。

## 0.2.0 - 2026-08-11

- 以 `lawyer-ip-position` 取代旧的 `lawyer-content-positioner`。
- 定位状态改为本目录自有的 `assets/position.yaml`；借鉴通用定位方法，但不共享运行时状态。
