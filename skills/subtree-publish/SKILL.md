---
name: subtree-publish
author: 杨卫薪律师（微信 ywxlaw）
version: "1.7.2"
license: MIT
description: 将 monorepo 中的子目录通过 git subtree 推送到独立 GitHub 仓库。支持注册清单、变更自动检测、增量推送。本技能应在用户提交涉及已注册子项目的变更后，或手动请求推送到独立仓库时使用。不要用于初次创建 monorepo 或管理 git submodule。
---

# Subtree Publish

将 monorepo 中指定子目录通过 `git subtree push` 推送到独立 GitHub 仓库。

文件只存一份（在 monorepo 中），一条命令同步到独立仓库。

## 前置条件

- 当前工作目录是 monorepo 根目录
- 子目录位于 `<prefix>/<name>/`
- 在本技能的 `config/subtree-skills.json` 中明确 `org` 并登记目标。推送与发布共用这份清单，缺失、格式错误、名称重复或找不到目标时停止，不向上级目录查找替代清单。
- 已安装上述依赖（git subtree、gh、jq）

## 依赖

### 系统依赖

| 依赖 | 用途 | 安装方式 |
|------|------|----------|
| git（含 subtree） | 子目录拆分与推送 | macOS: 已预装 |
| gh | GitHub CLI，创建仓库和认证 | macOS: `brew install gh` |
| jq | JSON 配置解析 | macOS: `brew install jq` |

## 使用方式

### 1. 自动检测并推送（推荐）

当用户完成一次 git commit 后，如果本次提交涉及清单中的子项目：

```bash
bash scripts/subtree-push.sh --auto
```

脚本会检查最近一次 commit 涉及的文件，如果命中清单中的子目录，自动推送到对应独立仓库。

**触发时机：** 用户说"提交完了"、"帮我推到独立仓库"、"同步 subtree"时，先检查是否有清单中的子项目被修改。

### 2. 首次注册新子项目

当用户说"注册 subtree"、"新增独立仓库发布"时：

**Step 1: 确认子目录存在**

```bash
ls <prefix>/<name>/SKILL.md
```

**Step 2: 前置校验 — 检查 README.md**

在执行任何远程操作之前，必须先检查子目录中是否已存在 `README.md`：

```bash
ls <prefix>/<name>/README.md
```

- **如果不存在**：必须先创建 README.md，才能继续后续步骤。不得跳过。创建时参照 `references/readme-template.md` 模板。
- **如果已存在**：跳过创建，继续下一步。

README.md 是独立 GitHub 仓库的人类展示页，不是 skill runtime 文件。创建或重写时必须遵守：

- **首屏讲清结果**：标题、首段和引用句必须让访客在 30 秒内知道“这个 skill 帮谁，在什么场景下，产出什么”。不要先讲 frontmatter、目录结构或内部实现。
- **真实提问开场**：在前半部分放一个真实用户提问和 AI 介入方式，优先展示“怎么用”，而不是罗列功能。
- **安装路径可执行**：必须包含 GitHub Releases 下载、解压到 skill 目录、启用环境这三步；如需 Python/CLI/API Key 等依赖，必须就近写出安装或配置命令。
- **产物可预期**：用清单说明会产出哪些文件、报告、表格、批注、检索结果或行动清单；避免只写“提高效率”“智能分析”等空泛词。
- **边界与责任清楚**：必须分别说明适合与不适合的场景。法律、专利、商标、合规类 skill 必须写明“不替代正式法律意见/代理判断/注册成功承诺”等边界。
- **可信度有支撑**：复杂或重点推广 skill 应说明方法框架、覆盖范围、关键文件、评测/示例/脚本等质量支撑，但不要把 README 写成完整技术文档。
- **许可证一致**：README 的许可证类型必须与 `SKILL.md` frontmatter 和 `LICENSE.txt` 保持一致；CC BY-NC 类 skill 应提示商用授权联系方式以 `LICENSE.txt` 为准。
- **外部导流收尾**：底部应说明本仓库所属的上游项目或技能集合，并推荐相关项目、主仓库或作者联系方式。不要把“所有修改在 monorepo 中进行”“通过 git subtree 同步”这类内部维护机制写给最终用户。

如需统一作者信息、二维码、主仓库链接或相关项目推荐，先读取 `config/readme-profile.json`；该文件为本地个性化配置，默认不提交。没有本地配置时，参考 `config/readme-profile.example.json` 的字段结构，并用通用占位符生成 README。

写作前按复杂度选择 profile：

- `minimal`：简单工具型 skill。保留“典型场景 / 能产出什么 / 安装方式 / 使用边界 / 许可证 / 作者 / 关联项目”。
- `standard`：大多数公开 skill。在 minimal 基础上增加“适合谁用 / 当前覆盖范围 / 常见用法”。
- `showcase`：重点推广、复杂法律或高风险 skill。在 standard 基础上增加“项目解决什么问题 / 核心设计 / 示例输出 / 质量支撑 / 关键文件”。

发布前用以下检查清单复核 README：

1. 首屏是否能直接判断目标用户、核心场景和输出结果？
2. 是否有真实用户提问示例，而不是只有功能列表？
3. 安装步骤是否足以让外部用户开始试用？
4. 是否写明适合/不适合，且高风险场景有免责声明？
5. 许可证、作者、关联项目是否与当前 skill 元数据一致？
6. 是否删除了模板占位符、内部维护口吻和过长目录树？

**Step 3: 登记发布目标**

将子项目加入清单的 `skills` 数组。核对 `org`、`name`、`repo` 和 `remote` 后预览目标。

```bash
bash scripts/subtree-push.sh <name> --dry-run
```

**Step 4: 首次推送**

仅在已获创建公开仓库和推送授权、且确需新建仓库时运行 `bash scripts/subtree-push.sh <name> --setup`。已有仓库时先配置并核实对应 remote，再按下节手动推送。

**Step 5: 创建首个 Release**

首次推送后，运行脚本创建 GitHub Release：

```bash
bash scripts/create-release.sh <name>
```

### 3. 手动推送单个子项目

```bash
bash scripts/subtree-push.sh <name> [--setup|--dry-run]
```

- `--setup`: 同时创建 GitHub 仓库和添加 remote
- `--dry-run`: 仅预览清单目标，不核验本地 remote，也不连接远端

## Remote 命名规则

默认 remote 名为 `<name>-standalone`，可在清单中指定。手动和自动推送前均要求该 remote 只有一个推送地址，且指向清单中的 GitHub 组织和仓库。支持 github.com 的 HTTPS、SSH 和 `git@github.com:` 形式。缺失、无法核对或不匹配时停止，先核对映射再重试。

## Release 创建规则

每次 subtree push 后，自动检查是否需要创建 GitHub Release。

### 触发条件

1. 读取 `<prefix>/<name>/SKILL.md` 中的 `version` 字段，获取当前版本号
2. 正式发布前查询该仓库最近 100 个 Release 的标签，查询失败时停止
3. 若列表已有 `v<version>`，跳过创建。发布较早版本时另核列表外的同版本记录
4. 确认目标和版本无误后按授权发布。`--dry-run` 仅预览，不查询远端或确认版本可用

### 执行步骤

```bash
bash scripts/create-release.sh <name> [--dry-run]
```

脚本会自动完成：读取版本号 → 检查已有 Release → 提取 CHANGELOG → 打包（排除 README.md 和 .DS_Store）→ 创建 Release。

### Release Notes 来源

- 优先从 `<prefix>/<name>/CHANGELOG.md` 提取对应版本的变更记录
- 如果 CHANGELOG.md 不存在或无对应版本，使用默认文本：`"发布 v<version>"`

### 压缩包内容

压缩包解压后得到 `<name>/` 文件夹（如 `code2patent/`），用户直接放入 `.claude/skills/` 即可使用。

排除规则（`create-release.sh` 中 `zip -r` 的 `-x` 参数）：

| 排除模式 | 理由 |
|---------|------|
| `*.DS_Store` | macOS 系统文件 |
| `README.md` | 面向独立仓库浏览者，不属于 skill 运行时文件 |
| `archive/`、`archive/**` | 历史审核/处理记录，含用户真实数据 |
| `output/`、`output/**` | 运行时输出产物 |
| `**/__pycache__`、`**/__pycache__/*` | Python 编译缓存 |
| `**/*.pyc`、`**/*.log` | Python 编译缓存、日志 |
| `**/*.tmp`、`**/*.bak` | 临时/备份文件 |
| `**/.env`、`**/.env.*` | 环境变量文件（含密钥风险） |
| `DECISIONS.md` | 本地决策记录与工作日志，含内部细节，不对外发布 |
| `TASKS.md` | 本地任务清单，不属于 skill 运行时文件 |
| `config/*.json` | 本地个性化配置，仅保留 `*.example.json` |

排除规则的完整性通过比对 `.gitignore` 中 `**/archive/*`、`**/output/*`、`**/__pycache__/`、`**/DECISIONS.md`、`**/TASKS.md` 等规则保证。脚本不主动读 `.gitignore`，而是用显式 `-x` 模式覆盖常见场景。新增排除需求时同步更新此处表格。

### 版本跃迁

支持非连续版本号（如 `1.2.0` → `1.2.2`，跳过 `1.2.1`）。每次只为当前推送的版本创建 Release，不会补建中间版本的 Release。

## 注意事项

- 不要在独立仓库中直接修改文件，所有修改都应在 monorepo 中进行
- `git subtree push` 在大仓库上可能较慢，这是正常的
- 独立仓库中的文件位于根目录（不是嵌套的子目录）
- Git subtree 只推送已 commit 的文件，受 monorepo 根目录 `.gitignore` 控制
- 若 monorepo 用 symlink 让 `.claude/skills/<name>` 指向 `skills/<name>`（如 legal-skills），手动提交 skill 自身改动时 `git add .claude/skills/<name>/...` 会报“pathspec 位于符号链接中”；改用真实物理路径 `git add skills/<name>/...` 即可。本 skill 的推送和打包脚本内部已统一使用 `skills/` 前缀，不受此 symlink 影响。

## 配置文件

### config/subtree-skills.json

实际配置文件位于 `config/subtree-skills.json`，用于 `--auto` 模式检测和仓库名映射。如需新建配置，可参考 `config/subtree-skills.example.json`。

字段说明：

- `prefix`: 子目录前缀（相对于 monorepo 根目录，省略时为 `skills`）
- `org`: GitHub 组织或用户名（必填）
- `skills`: 子项目数组（必填）
  - `name`: 子目录名称（必填且唯一）
  - `repo`: 独立仓库名（省略时默认为 `<name>.skill`，显式空值无效）
  - `remote`: 本地 remote 名（省略时默认为 `<name>-standalone`）
  - `version`: 当前 SKILL.md 中的版本号（可选，用于核查是否需要发布新 Release）
  - `last_release`: 最新已发布的 Release tag（可选，如 `v1.0.0`）
  - `last_updated`: 最近一次 subtree push 或 Release 更新时间（可选，格式 `YYYY-MM-DDTHH:MM:SS`）

`name`、`repo`、`remote` 和 `prefix` 中的各级目录仅支持英文字母、数字、点、下划线和连字符，不能以连字符开头，也不能为 `.` 或 `..`。

### config/readme-profile.json（可选）

本地 README 个性化配置。用于统一生成独立仓库 README 的作者入口、二维码、上游项目导流和相关项目推荐。该文件通常包含个人或项目特定信息，应保留在本地；发布包和版本库只保留 `config/readme-profile.example.json`。

读取优先级：

1. 环境变量（临时覆盖）
2. `config/readme-profile.json`（本地固定配置）
3. `config/readme-profile.example.json`（字段结构示例）
4. `references/readme-template.md` 中的通用占位符

常用环境变量：

- `SUBTREE_README_UPSTREAM_NAME`
- `SUBTREE_README_UPSTREAM_URL`
- `SUBTREE_README_AUTHOR_DISPLAY`
- `SUBTREE_README_WECHAT_ID`
- `SUBTREE_README_QR_IMAGE_URL`
- `SUBTREE_README_CONTACT_DEFAULT`
- `SUBTREE_README_CONTACT_LEGAL`
- `SUBTREE_README_CONTACT_TOOL`

推荐字段：

- `upstream`: 上游项目或技能集合信息
- `author`: 作者展示名、联系方式、二维码图片 URL
- `contact_messages`: 默认、法律业务类、工具类联系文案
- `related_projects`: 可推荐的相关项目池
- `skill_overrides`: 按 skill 名定制推荐项目、联系文案或 profile

发布规则：

- 不要把真实的 `readme-profile.json` 写入公开发布包
- `scripts/create-release.sh` 会排除非 example 的 `config/*.json`，保留 `*.example.json`

## 仓库名默认规则

独立仓库名默认在子目录名后追加 `.skill` 后缀。例如：

- `opc-legal-counsel` → `opc-legal-counsel.skill`
- `code2patent` → `code2patent.skill`

用户可以在 `config/subtree-skills.json` 中通过 `repo` 字段显式指定不同的仓库名，但如果不指定则自动使用 `<name>.skill`。

## 脚本

### scripts/subtree-push.sh

自动化 subtree 推送流程，支持 `--auto` 变更检测和仓庝名映射。

### scripts/create-release.sh

自动化 GitHub Release 创建流程。用法：`bash scripts/create-release.sh <name> [--dry-run]`

脚本自动完成：读取 SKILL.md 版本号 → 检查已有 Release → 提取 CHANGELOG 作为 Release Notes → 打包（排除 README.md 和 .DS_Store，解压后得到 `<name>/` 文件夹）→ 创建 Release 并附上压缩包。
