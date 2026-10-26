# 当前任务

## MP-016 公开迁移与维护记录脱敏（2026-10-26）

- 状态：公开迁移候选已完成；原始私有任务台账与决策记录不直接发表，本卡保留公开侧可审计摘要。
- 来源：private-skills 中已审查的 `magpie-optimizer` 候选；迁移时保留通用入口、参考、脚本、示例/schema、LICENSE、CHANGELOG 与 ROADMAP。
- 公开边界：
  - 本机画像、集成信息、路由策略与可执行 policy 使用 `config/*.local.*`，由 `config/.gitignore` 通配排除。
  - 观察、盘点、计划、回执与快照使用 `state/`，由 `state/.gitignore` 排除。
  - 原始维护记录含本机路径、个人用量读数、具体模型/组 ID 等信息，只保留在私有仓；公开侧以本卡与脱敏决策摘要承接可复用结论。
- 验收：
  - [x] `SKILL.md` 与 `CHANGELOG.md` 版本一致（1.6.0）。
  - [x] 5 组 example/schema 通过离线校验。
  - [x] 188 项离线测试通过（2 skip）。
  - [x] 非 Git 干净导出树下 `public_release_check.py --strict` 通过。
  - [x] 私有层 ignore 正反例通过：新增 `config/*.local.*` 与 `state/*` 不入库，example/schema 可入库。
  - [x] 静态安全扫描无 critical/high；命中项均为已披露的本机 CLI/配置读取、安全说明关键词或测试 fixture。
- NOT_VERIFIED：真实生产请求质量、长期优化收益、多轮 Agent 稳定性、跨客户端全量加载与平台发布效果。

## MP-017 公开维护记录复审（2026-10-26）

- 状态：已完成原始记录隐私复审；原始 `TASKS.md` 与 `DECISIONS.md` 不适合原文公开。
- 发现：
  - 原任务台账包含多处本机状态/安装路径、个人会话用量行数与百分比、个人路由组 ID、具体供应商/模型名称。
  - 原决策记录包含具体供应商/模型与个人路由偏好；未发现凭证、账号原文、代理地址或密钥。
  - 既有 `public_release_check.py` 不能覆盖上述语义泄露，因此其通过不能证明维护记录可公开。
- 处置：公开 `TASKS.md` 改为本摘要；公开 `DECISIONS.md` 仅保留脱敏决策。原始记录继续留在 private-skills，作为溯源与维护事实源。
- 后续规则：公开维护文档不得写入本机绝对/家目录路径、个人用量数值、真实账号、代理地址、具体 provider 模型 ID 或个人组 ID；确需引用证据时使用路径占位、量级档位和通用角色。
