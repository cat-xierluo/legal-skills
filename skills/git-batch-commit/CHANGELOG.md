# 变更日志

## [1.5.1] - 2026-12-26

### 修复

- 提交类型只分析差异中的增删行，英文关键词按完整单词匹配。新增 fixture_user、prefix 等函数不再因名称中包含 fix 被误判为修复，明确的 bugfix 仍优先归为修复。

## [1.5.0] - 2026-09-30

### 新增

- 提交前复用同级 git-workflow 隐私检查器，检查全部暂存内容与所有最终完整生成说明（含 Markdown 提取、Issue 与本地引用）；全部组通过才预览或创建第一笔提交，`--yes` / `--dry-run` 均不能跳过。
- 声明 Python/PyYAML 与同级 git-workflow 依赖，缺失共享检查器即停止；补充精确人工审查规则入口。

### 修复

- 用原始暂存 tree 与逐组临时 index 创建提交，避免取消暂存后重新 add 工作区把未暂存内容混入；消息通过 stdin 精确保留。
- 预检期间 HEAD/index 改变、执行失败或 hook 改写已核对对象时立即停止，不继续污染后续组，不自动回滚已成功本地提交。

### 验证

- 集成回归覆盖后组失败时零提交、生成说明/local-ref、`--yes`、`--dry-run`、部分暂存、删除、多分组与 hook 改写；见 git-workflow 的专用测试入口。

## [1.4.3] - 2026-09-29

### 新增
- **subtree 推送检查支持按仓库个性化配置**：新增 `config/subtree-repos.yaml`（结构参照 release-workflow 的 projects.yaml，模板 `subtree-repos.example.yaml`）。顶层键匹配仓库目录名（`path` 可选做绝对路径校验），可定制登记清单路径（`config_path`）、子目录前缀（`prefix`）、触发时点（`trigger`）与推送命令（`push_command`）。
- 首例登记 **dsh-plugins**：PR 流程仓库，`trigger: after-merge-to-main`（特性分支提交不提示、PR 合入 main 后才提示，防止把未合并分支派发到独立镜像）；推送走目标仓 `bash scripts/subtree-push.sh --auto`（自带 main/远端一致性/non-FF 守卫）。
- `references/subtree-push-check.md` 新增「配置解析」步骤与 after-merge-to-main、non-FF 失败处置；SKILL.md 工作流程第 6 步、能力边界与"纯提交"说明同步更新。
- 未登记仓库行为不变：仍按默认路径 `skills/subtree-publish/config/subtree-skills.json` 检测。
- 补齐与 SKILL.md `license: MIT` 一致的标准 `LICENSE.txt`，使单 Skill ZIP 和专家套件 ZIP 都能携带完整许可文本。

## [1.4.2] - 2026-08-05

### 文档完善
- **披露提交后可能触发的发布/推送能力**：SKILL.md 新增「所需权限与能力边界」章节，明确声明第5/6步（ClawHub 同步发布、Subtree 推送）超出"仅提交"最小职责，仅在满足触发条件且**用户显式确认**后才执行。
- description 同步披露：触发词后补充"提交完成后，若仓库内存在 clawhub-sync 或 subtree-publish 配置，会提示是否同步发布到 ClawHub/SkillHub 或推送 subtree 独立仓库——均需用户显式确认"。
- 新增"仅想纯粹提交"的说明：移除/重命名 `skills/clawhub-sync/` 与 `skills/subtree-publish/config/subtree-skills.json` 即可静默跳过这两个步骤。
- 对应外部安全审查（SkillSpector Scope Creep / Description-Behavior Mismatch）的修复。

## [1.4.1] - 2026-05-19

### 改进

- 明确 `git-batch-commit` 是提交快捷按钮，只负责已暂存变更的拆分和提交信息生成。
- 新增轻量 Issue/Task 引用：`--issue N` 在标题追加 `(#N)` 并写入 `Refs #N`，`--local-ref` 写入本地任务引用。
- 明确本 Skill 不生成 `Closes #N`；Issue 关闭、PR 合并、push 和分支安全规则仍由 `git-workflow` 管理。

## [1.4.0] - 2026-05-15

### 变更

- 将 `references/issue-pr-format.md`（Issue 与 PR 命名规范）迁移到 `git-workflow` skill，该规范与 Git 全流程工作流更相关
- git-batch-commit 聚焦于"提交"本职，不再管理 Issue/PR 命名

## [1.3.0] - 2026-05-14

### 新增

- 工作流新增 Subtree 推送检查（第6步）：当 `skills/subtree-publish/config/subtree-skills.json` 存在时自动执行

## [1.2.5] - 2026-04-10

### 新增

- 新增 `references/issue-pr-format.md`：定义 Issue 与 PR 命名规范
- Issue 类型前缀：`feat`、`bug`、`enhancement`、`docs`、`question`
- Issue 状态标记：`[done]`（自己完成）、`[resolved]`/`[answered]`（外部）
- PR 格式与 Commit 保持一致：`类型(模块): 描述`
- AI 读取规则：根据状态标记区分已处理和待处理任务

## [1.2.4] - 2026-04-06

### 新增

- ClawHub 同步检测新增「检测 B：新增 MIT 技能首次同步」：当提交新增 MIT 技能时，提示用户是否加入白名单并同步
- ClawHub 同步检测新增「检测 C：白名单新增但未同步」：检测白名单中有条目但同步记录缺失的情况
- 新增发布前敏感文件检查：确保临时发布目录不含 .env、密钥等敏感文件

## [1.2.1] - 2026-03-26

### 修复

- ClawHub 同步工作流添加 `--slug` 和 `--name` 参数
- 避免因临时目录名导致的 skill 标识符和显示名称错误

## [1.2.0] - 2026-03-26

### 新增

- ✨ SKILL.md 新增「ClawHub 同步工作流」章节
- ✨ 支持提交后自动检测并同步版本更新的 skills 到 ClawHub
- ✨ 触发条件检测：clawhub-sync 存在、涉及 skills 目录、版本号更新、在白名单中

### 变更

- 📝 更新执行步骤，使用 prepare-publish.sh + clawhub sync 组合方式
- 📝 添加示例场景表格，清晰说明各种情况的处理方式

## [1.1.0] - 2026-02-07

### 改进

- 📝 提交格式规范：使用小写英文前缀（docs:, feat:, fix: 等）加英文冒号，支持 GitHub 彩色标签显示
- 📝 描述保持中文：提交信息描述部分使用中文，保持内容一致性
- 📝 更新文档：SKILL.md 和 references/commit-types.md 反映新的提交格式

### 技术优化

- 更新 `scripts/generate_commit_message.py` - 从中文前缀改为小写英文前缀
- 更新 `CATEGORY_TO_TYPE` 映射 - 使用小写英文类型名称
- 提交信息格式从 `类型：描述` 改为 `type: 描述`

### 文档更新

- 更新 SKILL.md - 反映新的提交格式规范
- 更新 references/commit-types.md - 添加 GitHub 彩色标签支持说明
- 新增 CHANGELOG.md - 版本变更记录

---

## [1.0.0] - 2025-12-15

### 新增

- ✨ 初始版本发布：智能 Git 批量提交工具
- ✨ 自动分类功能：按文件类型和内容自动分类修改
- ✨ 交互式提交：支持确认预览后再创建提交
- ✨ 命令行工具：categorize_changes.py 和 generate_commit_message.py
- ✨ 提交分类支持：deps, docs, license, config, test, chore, feat, fix, refactor, style

### 核心功能

- 文件模式匹配：基于路径和扩展名进行分类
- Diff 内容分析：对源代码进行深度分析，区分功能、修复、重构和风格变更
- 关键字检测：识别 fix/bug/error 和 add/new/implement 等关键字
- 行变更比率：比较添加与删除行数推断变更意图
