# 主目录固定 main：允许 add/commit，命令前拦截切换与覆盖

## 当前合同（2026-10-05 用户纠偏）

允许普通 Skill 文件编辑、新增、删除以及主目录 `git add`、正常新建 `git commit`、读取状态和差异。main 指针可随正常提交前进，不固定在旧 SHA。阻止未经具名维护的切分支、detached checkout、旧版本覆盖工作区、重置/清场和历史改写。共享索引依旧要求具名 writer 串行，允许提交不等于多 writer 同时提交。

**不要重装四元数据 uchg/常驻 index.lock 方案。** 它与主目录正常暂存/提交冲突。`main-guard.py install` 现在默认拒绝，只有明确接受提交受限的别处场景才可加 `--allow-index-blocking`；历史 verify/release 保留，不自动解锁他人或旧状态已漂移的现场。

只锁 HEAD 也不满足防覆盖：本机隔离实测正常 add/commit 成功，但 `git switch other` 退出 128 时工作区文件已换成 other 内容。只看返回码或“仍在 main”会漏掉这类事故。Git 官方 [post-checkout](https://git-scm.com/docs/githooks#_post_checkout) 在工作区更新后才运行，不能用事后钩子拒绝模拟事前保护。

## 命令入口门禁

用 `scripts/main-git-gate.py` 在实际 Git 执行前判断当前真实检出和命令。传入已核主目录、真实 Git 可执行文件绝对路径，保留实际 cwd 和参数：

```bash
python3 "$git_workflow_dir/scripts/main-git-gate.py"   --repo "$main_repo" --git "$real_git_binary" -- add -- "$authorized_file"
python3 "$git_workflow_dir/scripts/main-git-gate.py"   --repo "$main_repo" --git "$real_git_binary" -- commit -m "$commit_message"
```

也可在具名 Agent/runtime 启动时，仅给该进程提供临时 `bin/git` 包装入口并将其目录置于进程 PATH 最前；禁止修改系统 Git、其他项目配置、全局 shell/PATH 或未授权客户端。已有 worker 不强停重启，沿安全交接渐进接入。保留现有 commit hooks，本门禁不安装/覆盖 hooks。

| 经过该入口的操作 | 行为 |
|---|---|
| add、普通 commit、status/diff/log/show 等 | 放行，main 正常前进，不锁 index/main ref，不创建常驻锁 |
| restore --staged（仅默认 HEAD，不同时恢复文件） | 放行，用于取消暂存，业务文件保持 |
| switch/checkout/restore 工作区、reset/clean/stash | 执行前拒绝；拒绝时 HEAD、索引、文件都不改变 |
| merge/pull/rebase/cherry-pick/revert/amend、底层 ref/index 覆写、未知 alias | 原主目录需具名维护；默认拒绝，不拿维护命令覆盖正常文件 |
| -C 路由 | 核实际目标；受管主目录规则保持 |
| 环境仓库/索引覆写、未知全局选项、非身份配置覆写 | 拒绝，防误路由；身份字段和单次签名选项可传 |
| linked 稀疏 worktree 的常规 add/commit/switch | 不受主目录命令清单限制，仍按其原任务规则 |

门禁不会清场、切回 main、备份全仓、发表、复制凭证或启动轮询。若发现主目录不在 main，拒绝继续写入并保留现场，不能自行切回。维护例外由原 owner 与 root 固定范围后在独立入口执行，不能把绕门禁当普通提交。

## 覆盖范围与真实验收

这是一项**命令入口护栏**，不是任意程序的文件系统隔离。只有经过门禁的调用会被拦截。绝对路径 Git、未接入入口的旧 Agent、GUI 内置 Git/libgit2、直接文件复制/写入等不在覆盖内；未逐个验证的客户端标 `NOT_VERIFIED`。不以“脚本已放盘”签全客户端已安装，不声称同一账号可写文件却绝对无法用其他程序覆盖它。

若用户要求所有任意程序都不可绕过，同时同账号可正常编辑提交，现有 Git 文件权限/钩子不能同时保证；需要运行时强制命令策略或更强账号/沙箱隔离，并逐个核接入范围。不要重新用索引锁封死 add/commit，也不要仅锁 HEAD 然后声称防覆盖。

有界隔离实测：`python3 "$git_workflow_dir/scripts/test-main-git-gate.py"`。覆盖正常 add/commit/main 前进、切换/恢复/历史命令在执行前拒绝且索引文件 SHA 不变、-C/alias/环境路由、取消暂存不覆写、非 main 拒绝及创建时稀疏 worker 实际提交。调用方运行时接入、GUI 和真实主目录某次业务提交另行结算，不由隔离测试代签。

## 历史四元数据模式（非当前主目录默认）

下文保留旧安装/解除合同用于核历史回执。**当前用户要求 add/commit 不受阻，不应执行此安装。** 旧 install 示例只适用于另有明确接受索引阻断授权的仓库，并必须补 `--allow-index-blocking`。


## 目标与边界

将稳定主目录作为 Skill 加载入口，保持 `HEAD -> refs/heads/main`。允许编辑、新建、删除该目录内的业务文件；Git 暂存、提交、分支开发在独立 worktree 完成。默认选择**分支保护**，不递归锁业务文件，不使用只读文件权限冒充分支保护。

仅适用于 macOS，使用标准库 `os.chflags(..., stat.UF_IMMUTABLE, follow_symlinks=False)`（等价于 `chflags uchg`）。同账号可以主动执行 `nouchg`，管理员也可解除；这是防常规误操作的护栏，不能宣称对任意程序绝对隔离。Linux/Windows 未实现，不能追认安装通过。

只锁主目录的四个元数据文件：

| 路径 | 作用 |
|---|---|
| `.git/index.lock` | 创建有具名 owner 的常驻锁标记，使 `switch/checkout/reset` 在取得索引锁时先拒绝，避免先改文件、最后才因 HEAD 不可写失败 |
| `.git/HEAD` | 拒绝直接更换符号 HEAD 或 detached 身份 |
| `.git/index` | 保护主目录索引，保留维护边界 |
| `.git/refs/heads/main` | 拒绝直接移动或删除 main 引用；要求真实 loose ref |

不锁共享 `objects`、其他分支引用、linked worktree 自有 HEAD/index，也不锁业务文件或符号链接外目标。因此独立 worktree 仍能检出、暂存和提交。主目录 `git status/diff/show` 可以读取，`git add/commit/pull` 会因索引或 main 引用保护被拒绝；不能承诺“主目录既可随意提交，又能拦截所有切换”。

常驻 `index.lock` 内含 `purpose: main-branch-guard`、owner 与外部清单指针。**不得将其当作遗留进程锁删除**。worker 不自动解除保护，不用 `GIT_INDEX_FILE`、另设 HEAD、改配置或替换元数据绕过。工具遇到其他已有锁会拒绝，先核持有者。

## 安装前

1. 核真人授权、真实仓库根、当前 main、固定 HEAD、Git/index 唯一维护 owner。原 Git writer 完成本批并交 `SAFE_STOPPED`；送达通知不是停写回执。文件编辑不等于 Git writer，不能为安装护栏强停独立业务。
2. 若涉及从其他分支恢复 main，先完整保全 tracked/index/untracked/ignored、原 refs 和任务来源；固定远端目标，核 main 已包含其交付。按[改动集成](change-integration.md)窄采用，不整枝 merge，不以旧本地 main 覆盖已交付远端内容。**本脚本不做恢复或保全，也不切分支。**
3. 根规则、Skill 发现入口、运行服务和正式 TASKS 来源须真实可达。迁移到 worktree 不代表旧符号链接自动有效；运行数据和 ignored 材料按原 owner 交接，不因缺少 tracked 文件认定丢失。
4. 证据清单放在仓库及 `.git` 外，权限 0600。真实 main ref 若被 packed，先在授权维护窗口具名处理并验证 loose ref；不让脚本擅自改 ref。

Git 停写回执格式（由维护 owner 填真实事实，不能从通知或任务文字自动生成）：

```json
{
  "state": "SAFE_STOPPED",
  "head": "完整当前main的40位SHA",
  "owner": "具名维护owner",
  "unknown_git_writers": false,
  "owners": [{"name": "原Git/index writer", "state": "SAFE_STOPPED"}]
}
```

## 安装与核验

先核远端固定基准；脚本只查询已核 `origin/main`，不自动 fetch。命令中的变量使用实际绝对路径与完整固定 SHA。

```bash
python3 "$git_workflow_dir/scripts/main-guard.py" install \
  --repo "$main_repo" --expected-head "$main_sha" --base "$verified_origin_sha" \
  --handoff "$external_handoff" --state "$external_guard_state"

python3 "$git_workflow_dir/scripts/main-guard.py" verify \
  --state "$external_guard_state" --probe
```

安装先独占创建 `.git/index.lock`，再锁元数据；保存原 flags、设备/inode、摘要与 HEAD。失败仅撤销本次新增 flags 和本次锁，保留首失败与清单；回滚异常不标完成。不会清场、改全局配置、创建后台监控、发表或复制凭证。`verify` 接受主目录正常业务文件变化，只核元数据身份、字节与 flags；不会把文件编辑误报成分支漂移。

验收必须同时包含：

- 在隔离仓库中新增、修改、删除普通 Skill 文件实际成功。
- 不同内容分支 `switch/checkout` 与相同内容 detached 切换均在索引准入时拒绝；文件和元数据前后不变。只锁 HEAD 而未测切换阶段不能算通过。
- 直接改 HEAD/main 引用失败；主目录暂存受限符合披露。
- 保护后，按[创建时稀疏合同](sparse-worktree.md)实际创建或复用独立树，修改并提交成功；不从对象库可写标记推断成功。
- 记录主目录 main 的 SHA、保护模式、实际拦截与未验边界；本机安装、业务验收、云端发表分别结算。

有界隔离回归入口：`python3 "$git_workflow_dir/scripts/test-main-guard.py"`。只使用临时 Git 仓库，macOS 外跳过并披露未验；不访问用户仓库。

## 维护与重新上锁

主目录采用新成果时，先具名维护 owner、原因、固定候选与允许范围；核当前 owner/HEAD/index 没漂移。保留主目录在维护期间可能新增的用户文件，不能因为之前装过保护就假定 dirty 为零。再显式解除：

```bash
python3 "$git_workflow_dir/scripts/main-guard.py" release \
  --state "$external_guard_state" --owner "$maintenance_owner" --reason "$maintenance_reason"
```

仅解除本工具新增的 flags，保留原有标记；最后移除本工具常驻锁。清单转为 `RELEASED`，不是安装完成态。之后按范围集成，核 main 身份、完整材料/台账来源、最新基准与关键业务引用；用新 HEAD 停写回执、新清单路径重新 `install` 并 `verify --probe`，再实际核独立树提交。不能自动循环解锁/切回 main，不通过覆盖旧清单丢掉原 flags。

若此前安装了“整树不可写”保护，改为分支保护必须先建立常驻索引护栏，再按原安装清单解除**本次安装新增**的业务文件/目录标记，保留原有 flags；核文件写入与 Git 拦截后才更新模式。不得直接 `chflags -R nouchg` 抹掉用户原有保护，也不得将旧整树清单交给本脚本重复安装。

主目录文件编辑可以获得单独授权；并不转移 Git/index 维护权。现有原 PM 的 worktree TASKS、预算与人类门继续原合同，不能擅自把任务源改回主目录或从文件可写推断任何卡已验。
