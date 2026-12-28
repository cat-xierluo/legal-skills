# Changelog

## [0.4.1] - 2026-12-26

### 修复
- 看板追加时在原写入锁内核对定位快照的来源和项目归属，拒绝跨项目引用。就绪计划还须提供当前版本、受众摘要和已确认立场。保留未就绪计划只登记编号的用法。

## 0.4.0 - 2026-12-04

- 运行状态从 Skill 安装目录迁到当前项目的 `lawyer-ip/state/planning-board.yaml`；安装目录只保留 `planning-board.example.yaml`（参考）和 `planning-board.template.yaml`（空白初始化模板）。
- `position_snapshot.source` 改为当前项目 `lawyer-ip/state/position.yaml`，brief 新增 `project` 标识；删除“必须指向安装目录 assets/position.yaml”的限制。
- 同一项目内 `content_job_id` 必须唯一；`upsert-plan` 在同一把锁内完成读取、判重、追加和原子写回，消除并行丢更新和 TOCTOU。
- 新增 `scripts/lawyer_ip_state.py` 与 `scripts/test_state_contract.py`，提供项目状态初始化、项目标识门禁、单条计划和编号一致性校验、唯一 ID 检查及原子写入；文件锁使用 `fcntl`，仅支持 macOS/Linux。
- 验证：`python3 scripts/test_state_contract.py` 覆盖两项目隔离、只读安装目录、示例不被当作真实定位、计划片段编号不符、重复 `content_job_id` 阻断、原子写入、内联映射 ID 识别和双进程并发写入。

## 0.3.1 - 2026-08-23

- 打包：套件级契约 `content-brief-contract.md` / `publisher-identity-contract.md` 从套件根迁入本技能 `references/`，支持单技能安装；Position / Draft / Render 改经 `../lawyer-ip-planner/references/` 引用。

## 0.3.0 - 2026-08-23

- 对外内容规划新增已确认发布身份输入；Planner 只把项目级 `publisher_profile` 原样写入 v2 brief，缺失时退回 Position 首次使用闸门。
- 明确不得从素材、历史输出或作者简介推测姓名与专业标签。

## 0.2.0 - 2026-08-11

- 以 `lawyer-ip-planner` 合并旧的 `lawyer-content-topic-selector` 与 `lawyer-content-material-collector`。
- Planner 改为只读取本目录的 Content Position，并一次性交付主题、素材与风险边界。
