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

## MP-017 智能路由设计抽取（2026-10-26）

- 状态：通用规则已抽取为 `references/adaptive-routing-design.md`，未复制任何个人 provider、模型、账号或组 ID。
- 输入：本机真实路由结构仅作只读抽象参考：多能力嵌套组、外层意图规则、子 Agent 执行组、免费层、个人/团队账号约束与低成本分类器。
- 沉淀方法：
  - 先定义 planning / implementation / execution / light / free 等任务角色，再映射用户已配置 provider。
  - 每层按能力可互换、成本可接受、容量池可区分、角色可验证四个判据分层。
  - 外层入口按角色排序；内层每层至少两个非共享容量来源。
  - 意图规则按 compact、轻任务、普通任务、困难升级、项目级终审生成，并要求写“不是什么”防误命中。
  - 子 Agent 与压缩/标题/摘要等辅助调用必须单独核客户端配置与实际落点，不能假定继承主入口。
- 验证：入口路由与链接检查、公开发布检查、schema/example 校验、188 项离线测试通过。
- NOT_VERIFIED：未在其他用户的真实 Magpie 配置上实测该设计流程；真实路由质量仍须按各用户任务验收。

## MP-018 公开维护记录复审（2026-10-26）

- 状态：已完成原始记录隐私复审；原始 `TASKS.md` 与 `DECISIONS.md` 不适合原文公开。
- 发现：
  - 原任务台账包含多处本机状态/安装路径、个人会话用量行数与百分比、个人路由组 ID、具体供应商/模型名称。
  - 原决策记录包含具体供应商/模型与个人路由偏好；未发现凭证、账号原文、代理地址或密钥。
  - 既有 `public_release_check.py` 不能覆盖上述语义泄露，因此其通过不能证明维护记录可公开。
- 处置：公开 `TASKS.md` 改为本摘要；公开 `DECISIONS.md` 仅保留脱敏决策。原始记录继续留在 private-skills，作为溯源与维护事实源。
- 后续规则：公开维护文档不得写入本机绝对/家目录路径、个人用量数值、真实账号、代理地址、具体 provider 模型 ID 或个人组 ID；确需引用证据时使用路径占位、量级档位和通用角色。

## MP-019 嵌套 smart-split 设计合同（2026-10-26）

- 状态：通用设计合同与只读校验器已完成；未在其他用户真实配置上实测。
- 输入：本机 `group/smart-split` 只读抽象：单一入口 `order + turn`，外层 7 个成员槽位含 4 个嵌套角色组，5 条规则按 compact、项目级终审、困难升级、轻任务、普通任务排序，另有独立子 Agent 执行组。
- 交付：`route-policy.example.json` 改为单一入口嵌套 planning / implementation / light / free 角色组；新增 `magpie_route_design.py validate` 只读检查 schema、嵌套引用、循环/深度、规则目标、分类器、compact 顺序和 provider 前缀多样性。
- 隐私：未复制真实 provider、模型、账号、组 ID 或用量读数；provider 前缀多样性只是容量线索，不代表账号池独立。
- 验证：196 项离线测试通过（2 skip）、5 组 example/schema 通过、公开发布检查 52 文件 0 finding、quick_validate 通过。
- NOT_VERIFIED：其他用户配置上的路由质量、真实请求 served 落点、账号池真实容量与平台发布效果。
