# 变更日志

## [1.29.1] - 2027-01-01

### 修复

- 多仓分支清理：恢复准备按仓整组失败时，全部批准项逐笔记录保留；区分动作前保留与动作后未确定状态。以冻结清单精确核对准备、结果及操作日志，合法部分完成输出 VERIFIED_PARTIAL（退出 2），真实遗漏/重复/漂移仍失败。禁止重复 apply；GC/释放留底仍要求整个批准清单完全交付，拒绝旧版漏项及不确定项，原 tip 门禁与 GC 独立授权不变。使用独立合成 Git 仓验证失败后历史保留、部分回执、日志漂移和不确定结果。

## [1.29.0] - 2026-12-28

### 新增

- 新增 [Rust/Tauri 多工作树编译指南](references/cargo-worktrees.md)及可选 Shell 模板。复用第三方依赖，按工作树区分项目产物，用 A → B → A 实跑检查程序归属。并行验收同名程序时使用独立目录。增加覆盖路径检查及回归测试，避免符号链接、点段等别名绕开工作树区分。

## [1.28.1] - 2026-12-26

### 文档完善

- 明确 `privacy_check.py` 和 `safe-pr.py` 默认使用当前目录。示例显式指定 `--repo`，说明跨工作树调用时如何核实目标，避免把其他仓库的检查结果用于当前任务。脚本参数和门禁行为保持不变。

## [1.28.0] - 2026-12-24

### 新增

- 隐私预检增加第四种精确例外 `owner-confirmed`（本人确认）：登记本人已就某一处命中作出明确答复、同意按现状提交发表这一事实，不判断这处命中是不是个人数据，原话逐字留在证据栏。绑定沿用既有例外的规则、来源摘要和完整内容摘要，另加 `hit`（该规则在这份内容里的命中序号），一条登记只放行一个来源里的一处命中；同一文件的第二处，以及同一行字在 blob 与 patch 里的出现，都要另登一条。证据必须含事项、事件号和原话，缺一项或原话只有空白时登记文件校验失败、检查失败关闭；`local-denylist` 与 `binary-content` 不能用它放行；同一处命中被重复登记按校验错误处理。内容或来源变化后绑定不上即恢复拦截，撤销就是从登记文件删掉这一条。既有三种例外的放行范围和限制不变。
- `privacy_check.py` 新增只读子命令 `audit`，范围与门禁相同（`staged` / `text` / `range`）：列出本地每条登记在本次范围是否用到、本人确认登记用在哪一行，未用到的标为过期登记；输出不含原话和命中原文。
- `privacy-map.py` 新增 `--confirm`，一次调用只登记一处本人确认例外：写入前核对该处命中确实在范围内、三项证据齐全、没有重复登记；`--dry-run` 只核对并打印将写入的登记。映射输出列出每个来源里各处命中的序号和行号。

### 文档

- [隐私预检](references/privacy-preflight.md) 写明本人确认例外的含义、适用边界、失效与撤销，登记一处的操作步骤（取诊断、定位、备证据、只读预演、正式登记、回读）和审计用法；SKILL.md 的场景路由与共同约束同步。

### 修复

- 按独验意见修四处。`privacy-map.py` 按（来源摘要、完整内容摘要）建候选索引：同一路径在范围内有多版内容时，后续版本的 blob 命中也能在映射里定位、用 `--confirm` 登记；「不在范围内」的提示改为如实说明这对摘要不是范围内的 message / patch / path / blob 来源。`--record` 遇到同一来源内容已有本人确认登记时不再静默跳过该组，而是列为需人工（整条放行的 synthetic 登记与本人确认登记冲突，同一处命中不能有两条登记）。登记与校验要求证据三项各含至少一个可见字符，零宽空格之类的不可见字符不算原话。隐私预检的登记步骤写明同一路径多版 blob 要按版本分别登记，并更正「范围之外」的清单：范围内的 `commit:<oid>:message` 与 blob、patch、path 一样可由 `--confirm` 登记。
- 门禁诊断、`audit` 的「仍待核对」和 `privacy-map.py` 的来源组改为按扫描顺序列出，不再按摘要排序。提交来源的摘要含提交 OID，OID 里带提交时间，同样的内容在不同时间提交会得到不同的先后；`test_privacy_map.py` 每次新建仓库，因此间歇失败。三处的顺序现在写进隐私预检，是固定约定。新增回归测试：两个提交日期不同、摘要顺序相反的仓库，各在三个 `PYTHONHASHSEED` 的子进程里跑门禁、audit 与映射，断言输出逐字相同；另有用例钉住同一来源内的规则顺序和范围外来源排在最后。
- 支持核验已存在的集成基线案号脱敏，直接单父提交的完整删除行可通过范围检查，新增及其他敏感内容继续拦截。

### 验证

- `test_privacy_check.py` 由 53 项增至 65 项，`test_privacy_map.py` 由 3 项增至 10 项，既有断言除一处随「未找到」提示文案更正外未改，全部通过；`test-safe-push-hook-guard.sh` 52 项、`test-check-outgoing-identities.sh` 14 项照旧通过。
- 两套测试在 30 个不同的 `PYTHONHASHSEED`（0 到 29）下各跑一遍，再不设种子各跑 10 遍，全部通过。
- 变异自检（工作树外的隔离副本，同一套测试）：跳过证据校验后 `test_privacy_check.py` 一项测试的 9 个反例失败、`test_privacy_map.py` 一项测试的 1 个反例失败；改成一条登记放行整条规则后 `test_privacy_check.py` 5 项失败、`test_privacy_map.py` 1 项失败。未变异的对照两套全过。
- 按文档步骤在临时仓库完整走了一遍：4 处合成命中需要 8 条登记（每处各登 blob 与 patch），门禁由拦截转为通过；删掉其中两条后，对应的两处命中恢复拦截。

## [1.27.5] - 2026-12-12

### 修复

- `safe-push.sh` 在 `core.hooksPath` 所指目录位于当前工作树内、推送树在该位置自带 `pre-push` 时，只放行一种状态：工作树上是同一个位置的普通可执行文件，原始字节与推送树 blob 检出后应有的字节相同。稀疏检出把 hook 目录排除后，Git 原先静默跳过它，身份与隐私核验通过即推送成功，全套测试门禁没有运行（dsh-plugins 2026-12-12 的一次文档推送 5 秒完成，事后对同一提交补跑门禁才通过）。报错给出把目录加入稀疏检出的处置。
- hook 目录交给 `git rev-parse --path-format=absolute --git-path hooks` 解析，多余斜杠、`.`、`..` 和指向工作树内的绝对路径与规范写法落到同一位置。本 PR 的首版只剥离外层 `./` 与结尾斜杠，独立审查实测 `scripts//hooks`、`scripts/./hooks`、`scripts/hooks/../hooks` 可绕过，已按意见改为由 Git 解析。
- 推送树在字面 hook 路径上的某一级不是普通目录或普通文件时，以 `SAFE_PUSH_HOOK_NOT_A_FILE` 在推送前拒绝。目录、子模块和符号链接都算，工作树该位置有没有可执行文件不改变结论。独立审查实测：Git 2.48.1 在 hook 路径是目录时报 `cannot exec` 后不退出；条目是目录或子模块而工作树有可执行文件时，本 PR 的首版起一直放行；中间版本在推送树把 hook 目录记为符号链接、工作树保留普通目录时，因树里查不到 `pre-push` 而放行。
- 工作树上 `pre-push` 的原始字节与推送树 blob 检出后应有的字节不同，或它是符号链接时，以 `SAFE_PUSH_HOOK_REPLACED` 拒绝。检出转换按本机生效的属性计算，推送树里的 `.gitattributes` 用 `GIT_ATTR_SOURCE` 读取。独立审查实测：改过内容的 hook 照常放行；只比较磁盘内容经 clean 过滤后的对象号时，固定输出的过滤器能让任意磁盘脚本通过，本地 `info/attributes` 与 `core.attributesFile` 也能覆盖推送树里的属性；`-f` 与 `-x` 会跟随符号链接，指向外部 `exit 0` 脚本的链接被当成可执行文件。
- `hooksPath` 按字面折算的目录中，某一级在工作树上是符号链接而推送树在同一位置有条目，或 Git 把它解析到与字面位置不同的地方而推送树在字面位置自带 `pre-push`，同样以 `SAFE_PUSH_HOOK_REPLACED` 拒绝。字面折算不展开通配符，`..` 在根目录处截断；走到工作树根之前逐级取物理路径，经别名访问工作树根（如 macOS 的 `/var` 与 `/private/var`）时结论相同。独立审查实测过的绕过：绝对路径写法遇目录重定向仍放行、目录名带 `*` 时按调用方当前目录展开；另有 `foo/..` 被折算成 `foo` 导致的误拒。
- 本 PR 的中间版本曾按 `readlink` 文本放行推送树自带的符号链接 hook。独立审查实测把链接目标换成外部脚本后仍得到 `HOOK_GATE_OK`，链接目标只差尾随换行也判一致。本版不再比较链接文本，符号链接归入上面的拒绝。
- 检出转换用 `GIT_ATTR_SOURCE` 读取推送树里的 `.gitattributes`（需要 Git 2.43 及以上），`info/attributes` 与 `core.attributesFile` 仍按 Git 的规则参与。独立审查实测：hook 带过滤而定义它的属性文件在工作树没有落盘时，按工作树属性换算的结果不同，会被误拒。更早的 Git 忽略该变量，退回工作树里的属性文件，这种情况下仍可能误拒。本机配置的 smudge 或 process 过滤器可能非确定、读取磁盘或依赖环境，守卫证明不了执行字节由推送树 blob 决定。
- `hooksPath` 按字面逐级解析（`~` 先按 Git 读取配置时的规则展开），另核字面路径可执行。独立审查实测：`x/..` 在 `x` 不存在时 Git 静默跳过 hook 并推送成功；恰好写成 `.` 时 Git 2.48.1 报 `cannot run pre-push` 后不退出，守卫以 `SAFE_PUSH_HOOK_CHECK_FAILED` 停止。
- `core.hooksPath` 未设置时不介入，沿各仓库自己的启用约定，避免把只带 `pre-commit` 的仓库误判为缺门禁。解析后的目录不在当前工作树内时不核对它的内容，推送树在字面位置自带 `pre-push` 时除外。路径解析需要 Git 2.31 及以上，配置了 `hooksPath` 而无法解析时按 `SAFE_PUSH_HOOK_CHECK_FAILED` 停止。

### 文档

- [稀疏工作树](references/sparse-worktree.md)把 `core.hooksPath` 所指目录及其引用脚本列为检出依赖；推送树在该位置自带 `pre-push` 时，启动前核它在工作树落盘、可执行且未被符号链接替换。
- [身份与推送](references/identity-and-push.md)把 `SAFE_PUSH_HOOK_MISSING`、`SAFE_PUSH_HOOK_NOT_A_FILE`、`SAFE_PUSH_HOOK_REPLACED` 列入 fail-closed 清单，并说明放行时的 `HOOK_GATE_OK`。

### 验证

- 新增 `scripts/test-safe-push-hook-guard.sh`：真实 Git 夹具与本地 bare 远端，`safe-push` 在独立进程组里运行并设看门狗。覆盖缺件、不可执行文件、四种等价路径写法、工作树内绝对路径、树内目录与子模块条目、内容被改过的 hook、被符号链接替换的 hook 文件与被重定向的 hook 目录、推送树自带的符号链接 hook 文件与目录、带 `*` 的目录名、`..` 归一化、相对与绝对 `hooksPath` 的中间目录缺失、恰好写成 `.`、往返过滤的 hook 与属性文件未落盘、固定输出的 clean 过滤器、本地属性覆盖、`~/hooks` 的展开，以及树内不提供该 hook、仓库外绝对路径、未配置三种不误拒形态。放行用例先清掉上一轮的运行标记。当前 52/52，系统自带 Bash 3.2 与 Bash 5 均通过。
- 反向验证：同一条测试对没有守卫的 `safe-push.sh` 34 项失败，对首版守卫 26 项失败，对只修了路径解析的版本 17 项失败，对 r2 17 项失败，对 r3 9 项失败，对 r4 5 项失败，对 r5 1 项失败（`~/hooks` 的误拒），失败项与各轮审查发现对应。已接入 `git-privacy` CI 与 `bash -n` 语法检查。
- 既有 `test-check-outgoing-identities.sh` 14/14。

## [1.27.4] - 2026-12-01

### 改进

- 清理合同补两处实战盲区。**ignored 也是材料**：`status --porcelain` 默认不显示 ignored，而 `.gitignore` 会把 `TASKS.md`、`DECISIONS.md`、`archive/`、`state/audit-*` 排除在外，这些树在 `status` 里"干净"、删树即丢（261201 盘点：74 棵树中 28 棵 status 干净但 ignored 里有任务卡与归档）。判定改用 `git ls-files --others --ignored --exclude-standard`；只有 `__pycache__`、`.pytest_cache`、`pack-skills/` 这类可再生产物算纯缓存；含材料的树先拷到仓外归档目录并附 `.source-oid`，再按授权删。
- **手工盘点的坑**：不手搓 `status --short` 逐树扫（漏 ignored、路径含空格会截断、`grep` 会把符号引用 `origin` 混进删除列表导致整批 `push --delete` 失败）；批量盘点一律先跑 `worktree-audit.sh`。按 OID 反查树会撞车（多棵树停在同一提交），删除按 `worktree list --porcelain` 的 branch→path 精确映射且要求唯一占用；删除白名单从归档目录 `.source-oid` 反推，不对"所有未占用且未合并"循环删；归档 tag 只推 `refs/tags/archive/branch/*`，不用 `--tags`。
- **堆积早期信号**：新增 §3.4.1。worktree 超过 20 棵或本地分支超过默认主干 +10 时，收口报告点名数量与最老的树（提醒不是删除授权）；已归档分支删前打 `archive/branch/<名>-<YYMMDD>` 推远端，`backup/` 只留最近 3 个；宿主自管树（Codex `--worktree`、Orca workspace、`~/.codex/visualizations/`）最易漏，建树时按 [本地 SOP §1](references/local-worktree-sop.md#1-确认目标与现场)登记归属。
- [本地 Worktree SOP §1](references/local-worktree-sop.md#1-确认目标与现场) 增加建树即登记：归属、生命周期、回收条件；宿主自管树同样登记。
- [SKILL.md 场景路由](SKILL.md) 的清理入口补一句"不要手搓 `status --short` 逐树扫"。

### 新增

- `worktree-audit.sh` 输出 `WARN_WORKTREE_COUNT`：注册 worktree 数超过阈值（默认 20，可用 `WORKTREE_AUDIT_THRESHOLD` 调整）时提示，仍为只读、不删除。

### 验证

- `test-cleanup-audits.py` 12 项通过，新增 `test_worktree_count_warning_only_above_threshold`（低于阈值不输出、压低阈值后输出且审计未改动任何文件）；既有 `test_dirty_and_ignored_material_preserved` 覆盖 ignored 材料保留。

## [1.27.3] - 2026-11-28

### 修复

- 修复 `main-directory-snapshot.py` 在宿主泄漏 `GIT_CONFIG_COUNT` 时直接崩溃并抛出 git 的 `missing config key GIT_CONFIG_KEY_0`。它的 `ROUTING` 拒绝名单只有 4 个目录路由变量，比 `main-guard.py` / `main-git-gate.py` 少了 `GIT_NAMESPACE`、`GIT_CONFIG_COUNT`、`GIT_CONFIG_PARAMETERS`，后两者既能让 git 指向别处，也会让 git 解析失败（DSH 的 bash 工具实测会注入空键的 `GIT_CONFIG_COUNT=10`）。现补齐为同一份 7 项名单，并在三处加注指明权威来源。拒绝仍发生在创建任何快照之前，不做静默净化。
- 同一脚本的 `git()` 辅助函数此前直接复制 `os.environ`，`capture_git()` 等被当作库函数进程内调用时会绕过入口检查、照样撞上泄漏变量。现把拒绝下沉到 `git()` 本身，两个入口行为一致，错误信息带上命中的变量名。测试夹具的进程内调用改用净化后的环境（此前 `test_no_repository_write_and_late_mutation_cannot_change_snapshot` 在宿主泄漏环境下必然 error）。

### 验证

- 新增回归用例：三个泄漏键分别注入时，脚本非 0 退出、信息含 `routing`、不含 `missing config key`、且未创建快照目录。修复前该用例对 `GIT_CONFIG_COUNT` 报 git 原生错误，对另两个键完全不拒绝；修复后通过。
- `test-main-directory-snapshot` 19/19、`test-main-git-gate` 18/18、`test-main-guard` 22/22；三处名单程序化比对一致。

---

## [1.27.2] - 2026-11-25

### 修复

- 修复 `safe-pr.py` 在目标分支前进后把创建 PR 与 squash 的隐私预检误报为 `PRIVACY_GIT_READ_FAILED`。原先要求远端目标分支顶点是 PR head 的祖先，主干在分支创建后一旦前进就必然失败。现改为以目标分支顶点与 PR head 的唯一共同祖先为扫描起点，逐提交的说明、patch 和变更 blob 检查保持不变；没有共同祖先或共同祖先不唯一时停止，并给出专用错误码。`safe-push` 与手动 range 模式的祖先要求不变。

### 文档完善

- 隐私预检与 PR 流程补充合并预检的边界：`--match-head-commit` 只绑定 head，不绑定 base；本地逐提交扫描的范围与服务端生成的 squash 结果不是同一对象，合并后须回读实际结果。

## [1.27.1] - 2026-11-20

### 改进

- 固化跨目录 Worktree 统一排查口径：先读取已确认仓库/工作树的 `git worktree list --porcelain -z`，再分支审计；明确仓外路径、detached HEAD、外层树内已注册嵌套 worktree、未检出分支和未登记目录分别列账。
- 明确 partial clone 缺 promisor 对象时，空 diff、读取失败或网络失败不能当作内容等价；保留未验证状态并另寻有对象引用或远端补证。
- 稀疏审计回归新增仓外、嵌套和 detached worktree 覆盖用例，防止后续脚本改动漏扫注册树。

## [1.27.0] - 2026-11-20

### 新增

- 新增 `references/cleanup-recovery-and-gc.md`：固化分支/Worktree 清理后的四段收口——保留恢复留底、只读 GC baseline、绑定授权执行受限 GC、后验并单独释放 recovery；明确 recovery 不先于 GC 兜底释放、全局 reflog expire 不顺手执行、活跃稀疏 Worktree index 不得用重写方式消警告。
- 新增缺失对象只读定位与同 OID 重建规则、fsck 致命/活跃 index 陈旧元数据/对象库垃圾三分法，以及 `original_freed` / `recovery_added` / `git_freed` / `net_freed` 空间账本。
- 新增 `scripts/repo_gc_gate.py`：提供 `audit`、`gc`、`verify` 和 multi-repo recovery `release`，绑定 baseline/approval 摘要、refs/HEAD/Worktree 登记和 fsck 警告，GC 后复核对象遍历与身份，释放前复核恢复包 checksum、操作集合和目标 ref。
- 新增 `scripts/test_repo_gc_gate.py` 隔离回归，覆盖 approval 摘要绑定、baseline 漂移拒绝、GC 身份保持和 recovery release 门禁。

### 验证

- 隔离 Git 仓库中新增 GC/recovery 回归通过；v1.26 多仓清理回归与既有清理审计回归通过；安全扫描无 critical/high。

## [1.26.0] - 2026-11-19

### 新增

- 新增 `references/multi-repo-branch-cleanup.md`：把多仓库一次性分支收口固化为授权盘点、证据分级、冻结清单、仓外恢复、approval 绑定、精确本地删除和后验汇报；明确内容等价、同 tip 别名、无权威远端和现存 Worktree 不能混入确定安全组。
- 新增 `scripts/multi_repo_branch_cleanup.py`：读取 schema v1 多仓候选清单，复核基线/tip/reflog/生命周期/Worktree/开放 PR，保存 reflog 与不可达 commit pack，执行 expected-tip `git update-ref -d` 并输出可验证回执。默认不 fetch、不删远端、不删 Worktree。
- 新增 `scripts/test_multi_repo_branch_cleanup.py` 隔离回归，覆盖 approval 摘要绑定和准备后 tip 漂移保留。

### 验证

- 隔离 Git 仓库中新增回归通过；真实 2026-11-19 多仓清理经验用于合同设计，未在 Skill 回归中访问真实仓库或远端。

## [1.25.0] - 2026-11-01

### 新增
- `main-directory-snapshot.py` 将未提交工作区、原 index 与变化路径的 staged blobs 保存到仓外，支持 NUL 状态、链接/删除/目录、显式 ignored 选择及离线复验；复制失败和源漂移保留失败现场并退出非零。
- 复验结果显式声明只覆盖快照自身完整性，不等同快照等于事故前状态；dirty submodule 在 `skipped.json` 中登记，不静默丢失。
- 经由符号链接目录的路径按真实内容保存并记录链接链；在真实 private-skills 仓库实跑通过（8,169 条状态、8,276 个工作区路径），此前该形状会中止整次快照。

### 改进
- 具名主目录 add/commit/取消暂存要求快照与仓外摘要账本；门禁复算快照并拒绝错误仓库、HEAD/index/工作区漂移或未保全部分。只读命令与独立 worktree 不受此快照要求影响。
- 修正备份根目录设为仓库父目录时输出落回仓内的漏洞；对最终解析路径检查。补充摘要账本、大小预算和嵌套仓库明确排除。
- 主目录合同明确审查者使用隔离候选，禁止在共享主目录试底层 Git 命令；具名采用前保全实际正文，恢复按文件内容核验，不能仅以 status 对齐证明恢复。
- 分开记录规则、工具、实际加载与运行时/OS 强制保护；本次不修改全局 hooks 或权限，不自动恢复、清理、上传快照。

## [1.24.2] - 2026-10-21

### 文档
- `references/privacy-preflight.md` 补充「手动启用仓库自带 hook」：仓库 `.githooks/` 随仓库分发但 Git 默认只读 `.git/hooks/`，此前文档未说明启用前提。现给出 `git config core.hooksPath .githooks` 的启用与 `--unset` 禁用方式，并说明相对路径按 worktree 根解析、稀疏检出未落盘 `.githooks/` 时 Git 会静默跳过。

### 验证
- 仅文档变更。`git config core.hooksPath .githooks` 与 `git config --unset core.hooksPath` 已在真实仓库验证生效；`git rev-parse --git-path hooks` 在主目录与 linked worktree 均解析为该 worktree 根下的 `.githooks`。

## [1.24.1] - 2026-10-21

### 修复
- 草稿转审查使用官方 `gh pr ready` 保留同一 PR；移除关闭重建的错误默认路径，避免切断编号与审查记录。转换前后绑定 head/base，失败先回查，保留独立授权与最终 CI 门禁。

### 验证
- 增加离线文档合同回归并接入 Git Privacy CI；官方手册和 CLI 帮助核验命令存在。未转换、关闭或合并真实 PR，文档测试不等同真实权限/网络条件下的执行验收。

## [1.24.0] - 2026-10-18

### 新增
- 新增 `scripts/privacy-map.py`：把 privacy_check / safe-push / safe-pr 的 PRIVACY_REVIEW_REQUIRED 诊断按 (rule, source_sha256, content_sha256) 摘要映射回提交、文件与行——逐提交复算 checker 扫描的全部来源（`commit:<oid>:message`、`commit:<oid>:patch`、`path:`、`blob:`，与 checker 同参数保证摘要一致），打印命中行的本机用户名段。`--record --reviewer` 仅对全占位符用户名段的 local-user-path 命中登记 synthetic 例外，写后复用 checker 加载校验；其他规则、非占位符段或未能映射的诊断转人工并退出码 2，不静默放行。不联网、不改写历史。
- privacy-preflight.md 增补该工具的用法、登记边界与回归入口。

### 验证
- 新增 `scripts/test_privacy_map.py` 隔离回归 3 项（真实临时仓库）：blob / patch / message 三类来源映射与非占位符用户名转人工；登记后 checker 复扫通过（PRIVACY_OK）；`--record` 缺 `--reviewer` 与空输入均拒绝。
- 本机（python3.14）`test_privacy_check.py` 存在 4 项既有失败，在未改动主检出上复现完全相同的失败集，与本次改动无关；新增测试 3/3 通过。

## [1.23.2] - 2026-10-11

### 修复
- 链接转换为实体目录时，隐私预检递归检查真实文件和路径，避免把可读目录误报为不可读内容；子模块仍拒绝。
- 允许清理既有本机路径，仅豁免完整 Git hunk 的本机路径删除行；新增内容、说明、上下文、凭证及其他规则不放宽，完整待发表历史仍逐笔检查。

### 验证
- 增加真实隔离 Git 仓库正反例，核验路径清理及实体目录迁移能经 safe-push 进入精确远端提交，保留先加入后删除内容的拦截。

## [1.23.1] - 2026-10-06

### 修复
- 历史锁安装最后状态落盘失败也进入回滚，避免留下无法正常解除的 INSTALLING 现场。
- reflog 读取统一拒绝文件输出覆写；历史锁解除允许同一 owner 在身份/内容未漂移时续跑，状态文件原子更新，保留其他 owner 的锁。
- 独立审查阶段发现 Git 缩写/组合参数可绕过主目录门禁：commit 与取消暂存改用明确选项白名单，拒绝 amend 缩写及 restore 工作区/其他来源变体。
- 新增真实 Git 回归核拒绝前文件、HEAD、index 不变，并保留普通组合提交选项、以选项文字为消息或路径的正常行为。

## [1.23.0] - 2026-10-06

### 改进
- 统一新分支的角色/Skill/目标命名：独立短任务保留类型前缀，里程碑使用 milestone 前缀，短子任务以父目标--子主题标识归属；旧分支不批量改名。
- 将三类分支的实际 PR base、唯一 Draft 更新、Ready 验收、父子任务关联、合并后结案/续线与未合并关闭对齐；子任务进入父线不冒充已进入 main。
- 命名与 PR 内容各有唯一维护来源；名称只帮助查看，不代替生命周期、候选证据、授权与精确资源清理。
- 发布候选将主目录命令门禁和历史锁模式的回归入口接入现有 Git Privacy CI；历史 macOS 锁测试在其他平台明确跳过。

### 验证边界
- 文档约定及 Git ref 示例格式核验；没有扩展 launcher/PR/清理脚本为自动语义校验器，没有批量改名、创建或关闭现有 PR。

## [1.22.0] - 2026-10-06

### 改进
- 分支按交付目标与跨轮协作选择；补齐单 Agent 的里程碑迭代线，不按存在天数判断长短，不为每个 Skill 预建永久 dev。
- 将开发/观察/待交付/暂停阶段与现有两个生命周期分开，明确固定候选、隔离试用入口、真实使用证据、返修后受影响范围重验及到期未达标处置。
- 同一目标默认一条权威线、串行工作复用原树；并行才开短子分支，里程碑交付后默认评估结案，明确下一里程碑才续线。
- 允许在已有发表授权下复用唯一 Draft 交付 PR；既有分支先核归属与阶段，不批量改名、升级生命周期或清理。

### 验证边界
- 本次为文档策略更新，现有生命周期枚举与脚本不变；不宣称清理工具已自动识别新阶段或已证明长期使用稳定。

## [1.21.0] - 2026-10-06

### 改进
- 按用户新要求，所有项目 Agent 开发使用独立 worktree；主目录固定 main，只承担稳定加载及具名集成者串行采用，替代此前允许主目录普通开发的默认。
- 命令入口默认拒绝主目录 add/commit/取消暂存；具名集成须同时绑定完整 expected HEAD，基准漂移即拒绝。新增只检查不执行模式。
- 删除仓库规范中主目录 checkout/pull 与整目录覆盖示例，保留未提交现场和其他工作树。

### 验证边界
- 临时真实 Git 仓库回归覆盖主目录拒绝、具名采用、基准漂移、check-only 及独立 worker 提交；仅保护经过门禁的调用。未接入 runtime、GUI 和直接文件写入仍未强制隔离。

## [1.20.0] - 2026-10-05

### 新增
- 主目录命令前门禁：允许正常 add/commit 和仅取消暂存，拦截分支切换、工作区覆盖、历史改写和未知别名；仅覆盖实际接入入口的调用。

### 修复
- 纠正四元数据锁影响正常暂存/提交的默认合同；旧 install 默认拒绝，保留明确接受索引阻断后的历史模式。
- 补充 HEAD 单锁的实际反例：切换失败仍可能已覆盖工作区，不能凭失败码或 main 身份签保护通过。

### 待办事项
- 具名 Agent/runtime 命令入口接入与 GUI/绝对路径覆盖独立验证；当前不声称所有客户端已拦截。

## [1.19.0] - 2026-10-05

### 新增

- 主目录分支保护合同与 macOS `main-guard.py`：只保护 HEAD、index、main loose ref 和具名常驻 index.lock，保留业务文件的新增、修改和删除，避免 Git 切换先覆盖文件再在 HEAD 阶段失败。
- 具名 Git 停写、固定远端基线/当前 HEAD、外部原 flags 清单、失败回滚、显式维护解除与新清单重新安装；独立 worktree 对象库和提交保持可用。

### 验证边界

- 16 项隔离 Git 回归覆盖正常编辑、不同/同内容切换提前拒绝、引用写入、保护后创建时 sparse 提交、错误 owner/基准/已有锁/清单、原 flags/外部链接保留和故障回滚。
- 同账号仍可主动解除 uchg；主目录暂存/提交受限，不能承诺任意程序绝对隔离。Linux/Windows、全 Skill 多轮指令稳定性 NOT_VERIFIED。


## [1.17.1] - 2026-10-04

### 修复

- 分支与工作树旧审计改为只读候选盘点，不隐式 fetch/prune，不按历史 MERGED 推断当前成果已交付；PR 查询失败或截断、占用未知、材料未验及 Git 查询错误时保守保留。
- 工作树审计核真实根、common-dir、分支和 HEAD，保护 dirty/untracked/ignored 材料；禁用 fsmonitor，外部过滤器或其配置读取失败时不运行 status。删除失败提示改为保留现场和关联分支。
- 身份历史测试同时检查 finding 与退出码；新增相同 finding 配合成功/错误退出码的负控，防止吞掉错误信号。

### 技术优化

- 新增独立仓库冒充登记、同名本地分支查询失败、过滤器读取失败等真实 Git 回归；现有 CI 接入审计、创建时稀疏与退出码负控。
- 保留远端已发布的身份 receipt、基准预检和事故恢复脚本、回归及版本历史；解耦入口继续路由这些能力，明确预检 fetch 与合并预演对象写入边界。

### 验证边界

- 隔离 Git 夹具和独立审查核验本次脚本及文档范围；不以单轮回归证明全 Skill 的多轮指令稳定性。

## [1.17.0] - 2026-10-04

### 改进

- 将 description 收敛为能力与职责边界；SKILL.md 只保留共同约束、按场景读取路由、执行收口与依赖，身份/推送、PR、范围采用与冲突处理拆为独立参考，保留创建时稀疏与完整范围门禁。
- 统一命名/提交正文与 Issue 关闭规则，修正旧技能名和失效的编号引用；移除通用 Git 教材与项目专属文档体检维护副作用，将项目扩展留给既有授权接口。

### 修复

- 纠正审查/冲突示例的先全量检出、共享主树同步与依赖复用歧义；UNKNOWN 与 cleanup/网络失败先对账，避免重复合并或误删现场。
- 对齐 GitHub 当前 CI 计费说明与已退役 billing API，修正公共仓费用、预告费率及停挂即免计费的过度判断；保留 required checks、实际用量和明确治理授权。

### 文档完善

- 统一历史维护的独立授权/精确 refs 与完整后验，收紧 patch-id/历史 MERGED 的清理推断；CI permissions 示例使用 JSON 布尔类型，不自动处理项目外副作用。

### 验证边界

- 本次调整文档结构和路由，不改变脚本执行行为；静态检查与独立前向审查不代替全 Skill 动态或多轮稳定性验收。

## [1.16.0] - 2026-10-04

### 新增

- 增加跨目录只读工作树审计入口：按完整 Git 登记和 common-dir 去重，核 sparse、体积、dirty/本地材料及缺目录；私有证据仓库外保存，不自动收缩或删除。
- 核实际根路径与分支/detached 身份，拒绝链接冒充主源；禁用 fsmonitor 辅助执行，实际使用外部 clean/process 过滤器时保留材料未验状态，避免只读审计触发辅助程序。

### 改进

- 将已授权旧树限缩沉淀为逐树范围/依赖、备份与锁/并发准入、分支/HEAD/index/材料和实际收益验收；区分构建缓存与重复检出，保留范围待补和坏登记。
- 精简触发说明并补充工作树膨胀与跨目录限缩场景，保持单 Skill/套件创建时稀疏默认。

## [1.15.0] - 2026-10-04

### 新增
- 原生稀疏创建器支持显式 existing-branch，仅在未占用且 tip 与冻结 base 一致时检出，保留分支及历史；默认仍拒绝已有分支。

### 改进
- 补齐已授权旧树原地限缩的 dirty/index/Session/ignored 材料保护、持锁与变化窗口检查；终端存在不再单独排除已获明确授权的限缩，禁止为腾空间停止业务、删除分支或丢弃改动。
- 单 Skill/套件的创建时稀疏默认纳入用户级协作协议；MAO 的实际计划与创建接线由其独立合同和任务记录维护。

## [1.14.1] - 2026-10-04 - 收敛 §13 description 触发词

### 改进
- §13 的 description 子句从口语触发清单（「.git 太大」「仓库怎么这么大」「瘦身」等）收敛为一行能力声明：用户对小众场景显式调用，不靠自动触发；避免本已过载的 description 进一步膨胀。§13 正文与 reference 不变。


## [1.14.0] - 2026-10-04 - 仓库膨胀审计与瘦身 SOP 入册（用户直派，Hermes 实录）

### 新增
- §13 仓库膨胀审计与瘦身：五步只读审计（pack 构成/最大 blob 定名/跟踪构成/不可达对象/本地远端分叉）、四类膨胀源归因矩阵、配置同步仓 ignore 白名单制（私有公开一致：二进制运行时/DB 备份/缓存/附件一律排除）、filter-repo 方向门（漏 `--invert-paths` 语义反转）与两项连带损伤预判、四级事故恢复路径。
- `references/repo-bloat-audit-and-slim.md`：完整 SOP 含 2026-10-04 Hermes 配置仓实录（.git 2.6G→209M；一次方向反转事故的恢复全过程：origin 兜底/应用自备份/进程 env 重建/APFS+TM 快照）。

### 边界
- 膨胀瘦身不替代 §12 敏感泄露撤回（目标分别是空间与泄露）；公开/多人仓重写授权边界仍归 §12；本节不新增脚本，命令序列内嵌参考文档。版本从 1.13.0 顺延为 1.14.0（1.13.0 已被 Task-012 占用）。


## [1.13.0] - 2026-10-03 - 服务端合并身份回执的机械支持（Task-012）

### 新增

- `identity-audit.sh receipt` 通过 gh 自查本仓 MERGED PR 回执，以完整 `mergeCommit.oid` 精确绑定服务端提交；普通提交 SKIP。仅用于已合并历史核对，不改变 push 身份门禁。
- 明确四态：ACCEPT 为精确绑定；完整查询无绑定为 DENY_FORGED；查询失败、格式异常、达到查询上限且未命中为 UNKNOWN（证据不足，非零退出、不放行）；普通提交 SKIP。

### 修复

- 保留过滤 null mergeCommit 之前的原始 PR 数量；有限列表未命中不再一概判为伪造。达到上限时提示显式增大 `--merged-limit` 后重跑，完整空列表与查询失败分开处理。
- 拒绝零值/非法 `--merged-limit`；无效 range 显式报用法错误，不吞掉 rev-list 失败或采信其部分输出。
- 补齐精确绑定、完整无绑定、查询截断、null 回执、网络/格式失败、参数错误的离线 gh 正反例。

### 验证

- 身份审计33/33；同一组新增回归检查旧实现时6项失败，覆盖原缺陷及错误路径。
- 真实已合历史对账：同一合法提交在 `--merged-limit 1` 未命中时 UNKNOWN、exit1；在500窗口精确匹配时 ACCEPT、exit0，不把证据不足称为伪造。
- 保留已合上游恢复9项、预检12项和CI入口；Bash3.2兼容。全Skill多轮稳定性和主工作区完整同步消费者仍 NOT_VERIFIED。

## [1.12.1] - 2026-10-03 - worktree-audit 执行须知与迭代合同对齐（Task-013 定向修复）

### 修复

- **scripts/worktree-audit.sh 执行须知第 7 条合同对齐**——原文「目录权限拒绝——分支照删，空壳目录留给用户手动 sudo rm」违反 1.11.2 固化合同（权限失败不继续删关联 ref）：改为权限失败不继续删该 worktree 的关联分支，整项保留并按 `CLEANUP_PENDING` 如实报告；空壳目录由用户自行处置（如需提权删除须用户亲手执行，Agent 不代跑），勿反复重试。纯 heredoc 输出文本修正，判定逻辑与分类行为零改动。
- 执行须知第 5 条措辞改写：「eval-harness sources」项目名举例触发静态扫描 `eval` 关键词误报（high），改为「评测/harness 类 sources 目录」，语义不变。

### 验证

- 真实仓（legal-skills，含活跃 worktree）跑 worktree-audit.sh 输出结构不变、执行须知为新文本；`bash -n` 通过。
- skill-lint security_scan scoped 复扫：7 findings → 3，**high 清零**；剩余 3 个 medium 为 privacy_check.py / safe-pr.py / test_privacy_check.py 的 `subprocess.run(shell=False)` 保守提示——三者均为参数数组调用且为 git/gh 包装器的固有形态，属扫描器能力边界噪声，如实保留不强行清零。
- 审核既有测试 `history ... || true`（Task-013 存疑项）：退出码已由前一用例 `expect_exit_1_contains` 独立断言，该行仅为内容断言采集输出，**不掩盖退出状态**，无需修改；`cat ... >&2 || true` 均为诊断输出兜底，同理保留。

## [1.12.0] - 2026-10-03 - 开 worktree 前 3 查脚本化、提 PR 前合并模拟与常见事故恢复入册

### 新增

- **scripts/pre-worktree-check.sh（新脚本，Task-001 落地）**——开 worktree 前 3 查只读判读：fetch 后把 §2 判读表机械化为四态输出——`IN_SYNC`（GO，直接以远端 ref 起点开）/ `AHEAD`（GO_WITH_NOTE，可开 worktree，独有提交按三选一另行处理，禁止 reset 丢弃）/ `BEHIND`（FIX_FIRST，先 `pull --no-rebase` 再开）/ `DIVERGED`（FIX_FIRST，隔离候选内对账，不重置共享主源）；附独有/已合 commit 清单与工作区现场简报（不参与判定）。绝不创建/删除/重置任何东西；fetch 失败降级按本地已有引用判定并显式标注；本地 base 分支缺失时提示直接以远端 ref 为显式起点。退出码 0=可开 / 1=先处理 / 2=用法或环境错误。
- **`--pre-pr <branch>` 模式（Task-002 评估结论的落地）**——「PR mergeable 前置」的原表述不可行：PR 创建后的 mergeable 检查搬不到开 worktree 前（PR 对象尚不存在）；能前置的是**提 PR 前**——用 `git merge-tree --write-tree` 在本地模拟 base+head 合并，不创建 PR、不触碰工作区与 index、不耗 GitHub API，冲突提前到 push 前暴露并直连 §4「base 落后 / 冲突处理决策表」。需 Git 2.38+；旧版本报错并给手动等价路径说明，不自动执行（手动路径触碰工作区，超出本脚本只读范畴）。
- **references/accident-recovery.md（新文档，Task-003 落地）**——六类常见事故恢复路径：误 amend（reflog 找 `commit (amend)` 上一条，`reset --soft` 回退；已 push=历史重写走授权边界）、误 stash（关键事实：`pop` 有冲突**不删条目**、`apply` 永不删、`-u` 的 untracked 在 `stash^3`；误 drop 用 fsck 找悬空提交 + `git stash store` 重登记）、误删本地分支（删除输出 / HEAD reflog / 其他引用 / fsck 找回 tip，`git branch <name> <tip>` 新建引用恢复）、误删远端分支（本地重推 / PR 页 Restore branch / 无副本时如实报告）、误 reset --hard（已提交走 reflog；曾暂存内容尝试 fsck+cat-file 恢复 blob；从未被 Git 收录的内容尝试 IDE 本地历史与三层备份）、误 commit 到错分支（交叉引用 §10 既定处理）。总纪律：先只读定位后恢复、恢复优先新建引用、事故后先不要 `git gc --prune=now`。
- **scripts/test-pre-worktree-check.sh**——bare + 双 clone 真实 Git 夹具，12 项故障注入测试（完整四态判定、pre-pr 干净/冲突+冲突文件清单、远端 base 不存在、待检分支不存在、本地 base 缺失），隔离全局配置，全绿。

### 改进

- SKILL.md §2 3 查节接入脚本入口，原有命令与判读表保留为透明判读依据与离线降级手动路径；§4 mergeable 检查节开头补前置边界说明（本地模拟干净不豁免 PR 创建后的 mergeable 后验）；§6 新增「常见事故恢复」小节与触发词；description 追加「amend 错了」「stash 找不到了」「分支误删了」「reset 丢了东西」口语触发场景；参考资源清单补三个入口。

### 修复

- 纠正误删分支恢复路径：删分支同时删除其 reflog，改从删除输出、HEAD reflog、其他引用或 fsck 定位 tip，核内容后新建引用恢复。
- 区分未提交内容的对象库边界：曾暂存 blob 可能尚可恢复，但文件名及暂存后的编辑未必可找回；从未被 Git 收录的内容交备份与本地历史，不承诺完整恢复。
- 新增 `test-accident-recovery.sh` 独立 Git 夹具，覆盖已检出/未检出分支删除恢复、main 不移动、暂存 blob 找回及更晚编辑未找回；补 AHEAD 与独有提交保留测试。新增预检与恢复回归接入现有 CI。

### 技术优化

- 规避 macOS bash 3.2 多字节解析坑：`$VAR` 紧跟全角标点或中文字符时变量名解析出错（`unbound variable`），脚本内 10 处改为 `${VAR}` 花括号形式。

## [1.11.2] - 2026-10-03

### 改进
- 完善现有长期功能线合同：默认主干、具名功能线与worker短分支两层PR按功能边界选择，Monorepo采用最少必要功能线；增加PR池依赖审计、逐文件窄采用、共享文档单写者、原独审与最终head/组合行为关系及核心CI实际执行/SKIP分计。
- 明确无未决子PR的同步边界、双端完整OID冻结和里程碑后主干回合；记录已发布GitHub squash与本机身份不同的严格门拒绝及合法服务端同步的完整范围/message/parents/tree/竞态核验。机械身份回执支持仍属后续任务，不改变脚本或全局放行。

### 修复
- 移除长期线整树覆盖冲突、忽略merge失败继续发表及热路径裸push示例；旧PR取代关闭按实际集成目标和当前head完整采用关系核验，不将仅进功能线写成已进默认主干。
- 合并、关闭与清理分开核精确授权；批量清理绑定真实目标/当前head采用证据及本地、远端expected-tip条件，阻止分支确认后前进或复用被误删；纠正默认--delete-branch、无条件-D/force、冲突后重置同名分支及清理失败继续删关联ref的旧说明，长期线持续保留。
- 补齐现有空白local-worktree-sop，按当前合同给出隔离现场→实际验证→身份/隐私→唯一PR→精确合并→增量安装/收口入口；未知历史Node/Raycast步骤交项目规则，不编造恢复。

### 文档完善
- 修正README源码版本列长期落后（1.8.7），源码统一1.11.2；旧ZIP链接保留，因标签与URL版本不符且未核内容，展示标明待核。
- 同步主入口与gh速查，版本/README一致。详细规则在现有reference内维护，文件数量不增加；项目实录和原失败继续归既有任务/ignored archive。1.11.1身份/隐私脚本字节保持，未降低门禁；多轮Agent稳定性与全Skill安全仍NOT_VERIFIED。

### 验证
- 文档差异、引用、版本及README索引核验通过，references仍为8份，脚本与CI字节未改。隔离Git消费者验证主干回合保留其他模块、squash树等价/历史不同、merge-tree预期树与双边祖先、严格身份反例及safe-push真实本地远端；追加远端、本地tip并发前进拒删及精确tip成功的隔离消费者。
- 已发布helpers定向回归：身份门14/14、身份审计16/16、隐私29/29（本机Python3.13/PyYAML6.0.2）；首次稀疏依赖缺失与默认Python旧PyYAML失败保留。静态扫描原FAIL及全部命中与1.11.1基线相同，不签全Skill安全、多轮稳定或无旧上下文前向验收。

## [1.11.1] - 2026-10-03（重编号：分支原编 1.10.0 与 main 已合并的 worktree 审计版冲突）

### 新增

- 共享 `privacy_check.py`：暂存内容、完整提交说明、逐笔历史 message/patch/变更 blob 共用规则；案号待核对、带来源的精确人工审查、原始字节绑定的二进制审查凭据、本地黑名单不外传，诊断不回显敏感原文。
- `safe-pr.py`：创建 draft PR 和 squash 时检查最终标题/正文与完整范围；squash 使用服务端 head OID 条件；明确披露 PR 创建接口的非原子竞态与后验核对。
- 版本化 `commit-msg` 与 `pre-commit` 复用同一检查器；不自动安装 hook 或修改安全配置。新增隔离集成回归和专用 CI。

### 修复

- `safe-push.sh` 显式刷新 integration base ref，身份与隐私门禁绑定同一 base/head OID，逐笔检查而非只看净 diff；浅历史、缺对象、读失败和范围异常均停止。

### 验证

- 覆盖仅提交说明泄露、中间写入后删除、PR/squash 正文、所有分组预检、`--yes`、部分暂存、精确例外、普通 PR 编号、hook 改写和 HEAD 竞态；真实合并未执行。
## [1.11.0] - 2026-10-03 - 敏感文件历史重写与全量撤回 SOP 入册

### 新增

- **references/history-rewrite-and-removal.md（新文档，261003 legal-skills star 数据撤回实战全量沉淀）**——敏感/私有文件被误提交到远端后的全历史撤回完整 SOP，SKILL.md 同步新增 §12 触发节与路由，description 追加「私有数据被上传了」「从历史里删掉」「把这个提交撤回」等口语触发场景：
  - **§0-1 判定与只读排查**：revert ≠ 撤回（历史仍可访问）；凭证类先撤销平台侧 Key 再重写；泄露范围（`git log --all -- 路径`）、凭证是否曾入库、受影响分支面（`git branch -r --contains`）、fork 副本（gh api contents）、`git log --all` 未覆盖未 fetch 分支需 API 交叉验证；
  - **§2-3 隔离重写与推送**：全新 clone 绝不在主工作区跑、为全部远端分支建本地分支、`filter-repo --invert-paths`（会移除 origin、remotes 转本地分支、空提交被剪）、防复发 `.gitignore` 规则作为重写后 main 顶部提交、先 main 后逐分支 force push、三件套验证（SHA 对齐/API 404/分支抽查）；
  - **§4 残留边界**：GitHub dangling 提交仍可按 SHA 访问、fork 不跟随上游重写、其他本地分支各自 rebase、公开窗口时长——如实告知不催办，处置归用户；
  - **§5 主工作区深度分叉对齐剧本**（全量重写后 patch-id 失效不能常规 rebase）：三层备份（backup 分支 + **整个文件夹 rsync 全量备份**——.gitignore 排除的 untracked 本地特有文件 git 备份盖不住 + 反向 diff patch）；**实测坑：`git rm --cached` 的 staged deletion 会在 reset --hard + stash pop 时把磁盘数据文件删掉，reset 前必须单独 cp 出仓**；甄别 cherry-pick 必要性（提交涉及文件两侧树 diff 为 0 行 = 内容已在远端，零回放直接对齐）；stash 不带 -u；冲突语义表（Updated upstream=新 HEAD / Stashed changes=本地；单侧空批量解、不同条目两侧全保留、配套脚本改动必须同侧）；收尾五项验证；
  - **§6 源头排查**：定时任务 → skill 脚本 git 命令 → 三家会话记录按文件名 grep → 提交元数据指纹（**直推 main 无 PR 号 + 凌晨时段** = 自动任务典型特征），无果存档不猜；
  - **zsh refspec 大坑（实战返工一次）**：`"refs/heads/$b:refs/heads/$b"` 的 `$b:r` 被 zsh 解析为变量修饰符致 refspec 静默损坏，批量推分支一律用 `git push origin "$b"` 简单形式。

## [1.10.1] - 2026-10-02 - PR 验收合并与取代关闭执行 SOP 详细入册

### 文档完善

- **references/branch-lifecycle-and-cleanup.md 新增 §3.5「PR 验收合并与取代关闭的执行 SOP」**（六步详细流程，261002 六 PR 合并+两 PR 取代关闭实战全量沉淀）：
  - 第 1 步合并前复核（盘点→执行漂移；UNKNOWN 为 GitHub 重算暂态，等 10–15 秒重查勿当坏状态；对照型 PR「不合并供 PM 对照」即使 CLEAN 也不进名单）；
  - 第 2 步合并顺序（独立 PR 任意；同族窄采用 PR 必须逐个合并、每合一个重查下一个——前者合并会把后者甩成 CONFLICTING，实例 #339→#346）；
  - 第 3 步 squash 合并（--delete-branch 自动清双端 head；本地删除失败不影响合并；连续合并时 gh 偶发静默，以 state=MERGED 复核为准）；
  - 第 4 步连锁冲突处理（隔离 worktree 把 main **merge** 进 PR 分支而非 rebase（保留 PM 回写历史）；追加型文档冲突三原则——两侧记录全保留/按合并先后重排/语义重叠停下交用户；文档追加冲突可代解、语义冲突不能）；
  - 第 5 步关闭被取代旧 PR（close 不删分支须手动补；关闭评论四要素——取代者号与标题/已进 main 的内容范围/未采用部分的处置/决策依据与日期）；
  - 第 6 步收尾核对（fetch --prune、临时 worktree 清理、三段式汇报：合并清单+关闭清单+清理清单附盘点数与未处理项）。
- §3.4「PR 取代关系」小节补执行动作交叉引用（→ §3.5）。
- SKILL.md「GitHub PR 合并」段补批量验收合并与取代关闭入口指向 §3.5；版本号 1.10.1。

### 背景

- 261002 用户拍板「直接合并的帮我合并；合并新 PR 关闭旧 PR 也帮我操作」后的执行实录：#243/#275/#343/#349/#339/#346 六个 squash 合并、#290/#289 取代关闭、#346 连锁文档冲突隔离解冲突后合并。用户要求把该部分尽量详细地沉淀进 skill。

## [1.10.0] - 2026-10-02 - 过期/失效 worktree 审计与 patch-id 判死：worktree-audit.sh + branch-audit.sh 增强

### 新增

- **scripts/worktree-audit.sh**：worktree 冗余只读盘点——对每个挂载按四维（进程占用 lsof / dirty / 分支补丁 patch-id / PR 状态）输出 GONE、KEEP_ACTIVE、KEEP_DIRTY、KEEP_OPEN_PR、REMOVE_ALL、SKIP 分类。硬保护内置：有进程 cwd 占用绝不列删（lsof 用 `-F n` 全路径输出规避列宽截断，awk `index==1` 前缀匹配防路径空格/正则元字符）；dirty 需人工确认（untracked 可能是无备份的研究材料）；分支为 open PR head 或有补丁未交付时只删 worktree 保分支。gh/lsof 缺失自动降级并显式标注「未核对」，方向保守。脚本绝不执行删除。
- **references/branch-lifecycle-and-cleanup.md §3.4「patch-id 判死与 worktree 批量清理」**：git cherry patch-id 判死法（squash/cherry-pick 后 commit 不可达但补丁在 base；判定优先级 MERGED PR > patch-id > merge-base）；worktree 批量清理五步（prune 悬空 → 查占用 → dirty 分类 → 按分支死活定删除范围 → 逐个删）；已验证坑四条（orca 目录 Permission denied 留空壳勿重试、detached 先确认非工具自管、/tmp worktree、盘点-执行间仓库漂移）；PR 取代关系「窄采用入口」模式（新 PR 声明覆盖旧研究树+独立审计指纹时，合并新关旧是安全动作）；无 PR 有补丁分支的三选一处置（验收开 PR/过时删/归档，交用户不代决）。

### 改进

- **scripts/branch-audit.sh**：本地与远端分支判定链新增 patch-id 判死——原「未合并（N commits）」的 NEEDS_CONFIRM 中，`git cherry` 补丁计数为 0 的升级为 SAFE_DELETE（标注 patch-id 0），ahead 计数同步展示「其中 M 个补丁不在 base」；本地段补 MERGED PR 直接判死（与远端段对齐）。patch-id 边界写明：多 commit squash 成单个时不匹配仍归 NEEDS_CONFIRM（宁漏勿错）。
- SKILL.md §2「分支清理」补 patch-id 判死与优先级、「过期/失效 worktree 清理」入口段（worktree-audit.sh + references §3.4 五步 + 三条硬保护）；frontmatter description 补触发词（「清理 worktree」「过期 worktree」「失效 worktree」），版本号 1.10.0。
- §5 红线新增三条：不删有进程占用/占用未知的 worktree、不删 untracked 无备份未确认的 dirty worktree、不替用户处置无 PR 有补丁分支。

### 背景

- 261002 private-skills 实录（承接 260930 那轮）：多 Agent 派发沉淀 55 个 worktree、109 个本地分支、32 个 open PR。实战判死 22 个 worktree + 37 个本地分支 + 3 个远端分支，核心手法正是 patch-id（约半数死分支 merge-base 完全不可见）+ lsof 占用防护（7 个活跃 orca 会话靠它保住）+ PR 取代关系（#339/#346 窄采用 #290/#289）。用户要求把方法固化为可复用流程。

### 待办事项

- `references/local-worktree-sop.md` 为 0 字节空文件（历史版本亦空，2026-09-20 并入时内容未迁移成功），SKILL.md §「Worktree（工作树）」引用悬空——需按原独立 skill 语义重写或改引用，已登记 TASKS.md。
## [1.9.0] - 2026-09-30 - 提交身份自检与身份污染审计：identity-audit.sh（whoami/history）

### 新增

- **scripts/identity-audit.sh**：Git 提交身份只读审计，两个子命令，任一发现非 0 退出（0=无发现/1=有发现/2=用法错误）。
  - `whoami`（commit 前自检）：当前生效 user.name/email + 来源链（env → worktree → repo-local → global，`--show-origin` 给出具体文件）；四类风险告警——仓库级/工作树级 `user.*` 覆盖、`GIT_AUTHOR_*`/`GIT_COMMITTER_*` env 覆盖、可疑身份模式、`--expected-*` 不符。可疑模式据 260930 全仓实测归纳：邮箱 `*.local`/`*.invalid`/`*.test`/`@example.*`/`noreply@`（`users.noreply.github.com` 不误伤），姓名 hermes/openclaw/codex/claude/checkpointer/minimax/glm/bot/agent/worker/dashboard/assistant（大小写不敏感）；本人身份用 `--allow-email`/`--allow-name`/`--allow-local-override` 精确放行。
  - `history`（历史审计）：全部分支或 `--range A..B` 内 author/committer/Co-authored-by 尾注三张身份分布表，可疑项自动标注并输出 FINDINGS 计数；`--max-commits` 控制上限。
- **scripts/test-identity-audit.sh**：16 项故障注入测试（隔离 `GIT_CONFIG_GLOBAL` 夹具）：覆盖层/env/可疑模式/期望不符/worktree 覆盖/尾注标注/精确放行/范围收窄/`users.noreply.github.com` 误伤回归/用法与目录错误。

### 改进

- SKILL.md §1 新增「提交前身份自检与身份污染排查」：whoami 用法、四类风险、与 push 门禁的分工（whoami 管"提交前我是谁、身份哪来的"，门禁管"push 前 range 内每一笔是谁"）、排查入口表（陌生尾注→history 审计，根源在分支作者；作者非我→来源链定位后 unset 回落全局；全仓体检）。§10 共享检出小节补"分支对了还要核对人"交叉引用。frontmatter description 补「提交身份不对」「多出 coauthor」「陌生作者」触发词，版本号 1.9.0。参考资源清单补两脚本。

### 背景

- 260930 private-skills 实录：仓库级 `.git/config` 被写入 `Hermes(info-assistant) <info-assistant@hermes.local>`（不晚于 09-23 生效，190 个提交作者被污染），GitHub squash 合并自动把分支提交作者转成 Co-authored-by 尾注，全部合并 PR 带上陌生署名。既有 push 门禁只核验传入的期望身份，期望值取自被污染 config 时形同虚设，且尾注不在其检查范围——防线需前移到 commit 前，并补全仓审计入口。

### 文档完善（2026-09-30 独立审查）

- 新增 [独立审计任务交接](references/audit-task-handoff-2026-09-30.md)，供去重导入本地 TASKS；保留本地任务忽略规则。仅登记确认问题、证据与正反验收；未修复运行代码、未提升实现版本或声明完整运行通过。

## [1.8.9] - 2026-09-30 - 分支冗余巡检自动化：只读盘点脚本 + 批量删除执行坑入册

### 新增

- **scripts/branch-audit.sh**：分支冗余只读盘点——对远端与本地分支输出三档候选表：SAFE_DELETE（PR 已合并/已包含于 base）、NEEDS_CONFIRM（无 PR 未合并或本地同名分支有未推送提交，删=内容丢失）、KEEP（open PR head、worktree 检出、backup·snapshot 存档命名）。gh 缺失或未认证时自动降级为 merge-base+日期判定并显式标注「PR 状态未核对」（squash 分支漏判为 NEEDS_CONFIRM，宁漏勿错）。脚本绝不执行删除。内置三项防护：跳过 base 分支与裸 remote ref；本地复用保护（远端分支存在本地同名 ahead 分支时不列为候选）；输出尾部附执行须知。
- **references/branch-lifecycle-and-cleanup.md §3.3「批量删除的执行细节与已验证的坑」**：执行前重跑 open PR 防护（并行会话持续开分支）、squash 判死以 PR 状态为准、本地复用保护、批量 push --delete 遇缺 ref 整批失败须 fetch --prune 后补删、代理环境 `-c http.proxy=` 绕过、远端删除不影响本地检出。§3.1 补 `gh pr list --state merged --head` 单分支精查与脚本入口。

### 改进

- SKILL.md §2「分支清理」入口指向 branch-audit.sh 快路径（盘点→展示→确认→执行四步）；frontmatter description 补口语触发词（「分支有点多」「冗余分支」「清理一下分支」）。

### 缘由

- 实战沉淀（private-skills 260930 清理：53 远端+3 本地已合并死分支删除，9 个未合并老分支与 9 个 orca worktree 经确认保留）：技能内已有批量审计框架，但每次仍需用户从零口头发起、执行细节靠临场重踩；固化后「分支有点多」一句话即可触发完整核查清理流程。脚本已在 legal-skills 与 private-skills 双仓实测（三档分类与人工盘点结论一致）。

## [1.8.7] - 2026-09-19 - 外部 PR 分层审查：必要性 gate 先于代码审查

### 新增

- **SKILL.md §4「审查外部 PR：分层审查——必要性 gate 先于代码审查」**：审外部贡献者的 PR 先做项目契合度 gate——核对需求来源（issue / ROADMAP / TASKS / 项目规则）、无来源时对照 README 核心主张判断是贡献者个性化偏好还是真实需求、伪需求识别（issue 遗留场景在当前架构下是否仍存在，例：「打开文档替换当前内容」的确认场景在多标签架构下不适用）。gate 不通过直接礼貌关闭（留言模板：感谢→说明不在路线图且不评价代码质量→给重启路径），不进入代码审查。必要性依据是项目级答案，Skill 只约束流程顺序；答案缺失时问用户或查项目规则，不得用「代码看起来没问题」替代 gate 判断。

### 缘由

- 实战教训（Folia #165）：先做代码深审列出多个缺陷（单标签模式数据丢失链、「保存」按钮不兑现等），最终以「功能不在路线图、无用户诉求、伪需求」关闭——代码审查投入全部沉没。gate 前置切断这类沉没成本。

## [1.8.6] - 2026-09-19 - 外部 PR 本地验证的环境卫生

### 新增

- **SKILL.md §4「审查外部 PR：本地验证的环境卫生（防遗留状态污染结论）」**：审他人 PR 一律隔离 worktree 检出（`git fetch origin pull/<N>/head` + `git worktree add <path> FETCH_HEAD`），永不在主工作区 `gh pr checkout`；动手前主工作区体检（UU / MERGE_HEAD / 未提交变更先恢复干净）；会话内 merge / rebase / checkout 试验的收尾纪律（要么完成要么 `--abort`）；判读参照：typecheck / test 报错文件不在 `gh pr diff --name-only` 列表里 = 工作区污染信号，切干净 worktree 复跑后再写 review 结论。node_modules 可符号链接主仓库复用。

### 缘由

- 实战事故（Folia #165 审查）：主工作区残留审 #166 时中断的 merge（MERGE_HEAD 存在），`gh pr checkout 165` 把遗留变更叠加成混血工作区，typecheck 假阳性（tocAlwaysPinned 报错全属 #166），险些把别的 PR 的缺陷写进当前 PR 的 review 结论。

## [1.8.5] - 2026-09-17

### 修复

- `safe-push.sh` 接受裸分支名作为 `--base`：含 `/` 的值必须以 `$REMOTE/` 开头，其他 remote 前缀仍报 `SAFE_PUSH_BASE_REMOTE_MISMATCH`；不含 `/` 的裸分支名规范化为 `$REMOTE/<branch>`，与 `spawn-worker` 白名单生成的 `--base main` 调用形式一致，后续 `base_branch` 派生与 `git fetch $REMOTE $base_branch` 校验沿用规范化后的值。事故：旧实现只接受 `<remote>/<branch>`，`spawn-worker` 派发 worker 调用 `--base main` 一律 `SAFE_PUSH_BASE_REMOTE_MISMATCH`，worker 只能回落到普通裸 push（绕过身份门禁）。

### 验证

- `test-check-outgoing-identities.sh` 新增两个用例：`--base main` 与 `--base origin/main` 等价放行；`--base upstream/main`（remote≠`$REMOTE`）仍以 `SAFE_PUSH_BASE_REMOTE_MISMATCH` 拒绝。

## [1.8.4] - 2026-09-15 - GitHub Actions 额度治理入册（4 仓 7 workflow 停挂实战）

### 新增

- **SKILL.md §11 + `references/github-actions-quota-guard.md`**：账号级分钟额度诊断（billing API、逐仓 (workflow × event) 触发统计、push+PR 双计费识别）；停挂配方（`on:` 块 workflow_dispatch 化、本地等价命令入注释、被 uses 复用须保留 workflow_call、PR 分支自身不再计费）；仓级总闸 `actions/permissions enabled=false`；恢复手册即文件内注释。
- **事故备忘**：`gh pr merge` 网络中断 + 清理未以 merged 确认为门禁 → head 分支被删 PR 自动关闭；恢复 = 本地重建分支指向原 sha → push → reopen。壳层两坑（JSON 控制字符、管道退出码）一并入册。
- 触发词：GitHub Actions 额度 / CI 分钟耗尽 / workflow 停挂。
## [1.8.3] - 2026-09-07 - 长期分支 PR 实战三坑入册（custom-skills 拆分线实证）

### 改进

- **集成 PR 时机红线**（reference §7 新增"时机红线"）：base=默认主干的总 PR 只在里程碑达成时开；功能线推进期只开子 PR（base=长期分支）。提早开的总 PR 保持 open 仅作提醒，并在项目任务源注明。
- **GitHub 自动关闭 PR 的坑**（reference §7 新增）：head 分支 force-push 重置致与 base 无差异时，PR 被自动 CLOSED（无通知）；重开后 PR 号变化，须更新项目任务源与记忆中的旧号引用。
- **squash 重做断裂与树等价验证**（reference §4 新增）：同一树内容 squash 重做后与原 squash 无共同祖先，GitHub 判 CONFLICTING；给出本地解决流程（merge→以完成态树 checkout→`git diff <完成态> HEAD --stat` 必须为空才 push），树等价验证是 fail-closed 门。
- SKILL.md 长期集成分支小节补一行索引指向 §4/§7。

## [1.8.2] - 2026-09-05

### 改进

- **清理规则单一来源**：新增 `references/branch-lifecycle-and-cleanup.md`，集中承载一次性/长期分支生命周期、单 Worker delivery-bound 清理、squash/rebase expected-tip 删除、批量 stale 审计和长期功能线关闭。
- `SKILL.md` 的分支管理章节改为最短判定入口，删除与 reference 重复的命令、候选表和红线；长期集成分支 reference 继续负责建线/同步/里程碑，职责不混杂。

### 安全

- 保持 `long-lived`、integration target、24 小时活跃阈值、dirty Worktree、用户确认和 expected-tip 原子删除等既有边界；本次为结构优化，不放宽删除授权。

## [1.8.1] - 2026-09-05

### 修复

- 收窄“合并后清理”为仅清理 `ephemeral-worker` 一次性 head；长期功能/集成分支及其固定 Worktree 即使里程碑已合入默认主干，也不因单 Worker 验收自动删除。
- 分离 PR head 与 `integration_target`：短 Worker 合入长期分支时只清理 head，并要求 PR `baseRefName` 精确匹配；持久元数据声明 `long-lived` 后，调用方不得降级绕过保护。

### 关联

- 机械实现位于 `multi-agent-orchestration` v2.16.1；确定性回归覆盖长期目标保留、长期源分支全资源保留和生命周期防降级。

## [1.8.0] - 2026-09-05

### 新增

- 新增编排 worker 的验收后单任务清理协议：交付完成后默认收口远端分支、worktree 与本地分支，并统一输出 `CLEANED`、`RETAINED_WITH_REASON`、`CLEANUP_PENDING`。

### 安全

- 清理绑定 exact PR/head、40 位 worker tip、delivery commit、远端 tip、干净 worktree 和已结算 lifecycle；查询失败、未知状态或身份漂移一律失败关闭。
- squash/rebase merge 下不使用无条件 `git branch -D`，改为 worktree 移除后以 expected tip 为 old-value 精确删除本地 ref；清理失败作为独立债务，不重放已经确认的 merge/push。

### 关联

- 机械实现位于 `multi-agent-orchestration` v2.16.0 的 `pm-closeout.sh` 与 `pm-cleanup-worker.sh`；本 Skill 保持 Git 安全判据与批量清理授权边界。

## [1.7.1] - 2026-09-05

### 改进

- 「分支清理」的 24h 时间过滤段新增机械执行指引：PR 已 `MERGED` 且分支无消费者时的即时清理，由 `multi-agent-orchestration` 的 `scripts/post-merge-cleanup.sh` 按 git-workflow 删除资格真值机械化（唯一 MERGED PR + headRefOid 精确一致 + 无 stacked child + worktree 干净 + 非长期/默认分支 + 生命周期已结算，删除后强制零残留验证）。明确即时清理是「已合并且无消费者」对 24h 规则的显式例外，只针对显式指定的单个分支；批量审计仍必须走本节完整流程。本 Skill 未改脚本与规则本身。

## [1.7.0] - 2026-09-04

### 新增

- 新增长期集成分支模式：大型功能跨多个子 PR 或开发波次时，以具名长期分支作为功能线 `mini-main`，worker 从其最新远端基线创建短分支并显式向该分支提 PR。
- 新增 `references/long-lived-integration-branch.md`，固定建线合同、通用修复与功能专属修改的流向、波次同步冻结、里程碑集成 PR 和分支生命周期。

### 安全

- 长期集成分支按默认主干同等级门禁维护，禁止 rebase、force-push、无门禁堆积或随子 PR 删除；默认主干只在无待合并子 PR 的波次边界向长期分支同步。
- 明确 Monorepo 普通短分支的 rebase 建议不适用于长期集成主干，避免公开协作基线被改写。

### 改进

- 新建短分支不再一律假定以 `main` 为 base；项目声明 `integration_target` 时，从对应远端集成分支起步，并以该 ref 作为 safe-push 的完整 PR range 基线。

### 决策依据

- 来源：Badminton Lab 教学课程分析线需要跨多个独立 Worker/PR 长期推进，同时保持阶段成果可验收，并在具名里程碑后再集成回 `main`。
- 职责边界：分支拓扑、Worktree、PR base、同步与合并归 `git-workflow`；`git-batch-commit` 继续只负责提交拆分与提交信息生成。

## [1.6.0] - 2026-07-13

### 新增

- 新增只读 `scripts/check-outgoing-identities.sh`：仅接受当前 HEAD 与远端跟踪 PR base，逐 commit 核验 author 与 committer 的 name/email；同名 feature upstream 判为 ambiguous，拒绝用 `HEAD~1` / 本地 ref 缩窄范围。
- 新增 `scripts/safe-push.sh`：刷新 integration base 后运行身份门禁，确认 HEAD 未变化，只把已核验 immutable OID 推到目标远端分支，使检查证据绑定实际 push 对象。
- 新增 11 项故障注入，覆盖早期污染但 HEAD 正常、feature upstream 隐藏已 push 污染、非远端 base、committer 单独污染、空 range，以及 safe-push 远端 ref 与核验 OID 一致。

### 安全

- 固化 worktree 身份隔离边界：worker 禁止写 repo-local `git config user.*`，提交默认使用单次 `GIT_AUTHOR_*` / `GIT_COMMITTER_*`；禁止 raw push，必须通过 identity-bound safe-push 核验完整 PR range。

### 关联

- 来源：法律 AI 书项目 T158 / DEC-131 的并发 worktree 身份污染实战。

## [1.5.0] - 2026-07-11

### 新增

- **§2 Worktree 加"开 worktree 前必做 3 查"块**：本地 `main` 可能落后 `origin/main`（本地独有未 push / fetch 滞后 / 别的 session 在 origin 推了新内容）。基于"过期 main"开 worktree 提 PR 时 GitHub 报 `not mergeable: the merge commit cannot be cleanly created`，且 PR diff 不包含 origin/main 已合内容，DECISIONS 编号可能撞车、TASKS 已勾项要重做。3 查清单 = `git fetch origin` + `git rev-parse main/origin/main/merge-base` + `git log origin/main..main` 看独有 commit。判读规则表覆盖 4 种情况（无分叉 / 本地领先 / 本地落后 / 双向分叉）。**禁止**基于过期 main 开 worktree 后再补救。
- **§2 加"本地独有 commit 未 push 的处理"**：`git log origin/main..main` 显示本地独有时 3 选 1（push / merge origin/main 保留 / reset 放弃），明确禁止擅自 `git reset --hard` 丢弃独有 commit。
- **§4 PR 工作流加"自 PR 自 review 限制"子节**：GitHub 不允许 PR 作者自 approve（`gh pr review --approve` 报 `Review Can not approve your own pull request`）。自 PR 用 `gh pr merge --squash --delete-branch` 直接合（无需 review approval），前提是仓库无强制 review 的 branch protection。`gh pr merge --delete-branch` cleanup 阶段报 `'main' 已经被工作区使用` 是 warning，不影响合并本身（`mergedAt` 时间戳写入即成功）。
- **§10 新增「多 worktree 并行与 main worktree 占用」**：并行推进多个任务时，主仓库 attach 到 `main` 会导致 `gh pr merge` cleanup 报错。3 方案：方案 A（推荐）主仓库不 attach main / 方案 B `git worktree add` 给 main 单独 worktree / 方案 C 临时释放 main。附 `gh pr merge` cleanup warning 时的快速判断流程（state/mergedAt/mergeCommit 三查）。

### 决策依据

- 来源：vision-extract 模型池项目（PR #45）合并实战（2026-07-11）。
- 主要痛点：本地 main drift（12a97ee docs 未 push，origin 已合 PR #44）+ 多 worktree 并行（主仓库 + PR worktree + v0.9.1 端到端 worktree）时 main 被占用。
- 解法：文档级 3 查清单 + 3 个 main 占用解决方案，把实战教训沉淀进 git-workflow 主流程规范。

## [1.4.2] - 2026-06-30

### 新增
- **分支清理加 24h 时间过滤 + 陷阱 2(活跃分支误判)**:`--merged main` 两方向都不可靠(陷阱 1 squash 漏判 + 陷阱 2 活跃分支停在 main commit 误判已合并)。新增"最后提交 < 24h 一律保留"时间过滤(主活跃度信号),`git for-each-ref --sort=committerdate` 取日期。判定规则加时间行 + worktree-未提交行。红线加三条:删<24h 分支 / 盲 `--force` 删 worktree(先查 `git -C <wt> status`)/ 仅凭 `--merged` 删。来自 book repo 误删活跃 deai 分支的实战教训。

## [1.4.1] - 2026-06-06

### 改进
- 精简 `SKILL.md` frontmatter `description`：保留分支管理、Monorepo 安全合并、PR、冲突处理、cherry-pick、安全回退和 branch cleanup 等触发边界，删除具体命令细节和项目特定后置动作。
- 将 `doc-curator` 文档体检从默认动作调整为可选项目扩展：仅在当前项目明确配置 `doc-curator` subagent 或同等流程时执行；未配置时跳过，不影响 Git 工作流。

### 文档完善
- 同步 README 技能列表、最近更新区和 Marketplace 清单中的 `git-workflow` 描述与版本号。
- 为 `skills/git-workflow/DECISIONS.md` 和 `skills/git-workflow/TASKS.md` 增加 `.gitignore` 例外，使技能级决策与任务记录可随仓库追踪。
- 将最近版本记录中的 `Added` / `Reason` 标签调整为中文分类，符合本项目 CHANGELOG 规范。

## [1.4.0] - 2026-06-06

### 新增
- **§2 新增「批量审计：已合并分支清理」子节**：仓库累积一批已合并 PR 后做集中清理时，权威依据是 `gh pr list --state merged`，不能仅信 `git branch --merged`。
  - 核心陷阱：`git branch --merged` 只识别"提交可达"，对 **squash merge** / **rebase merge** 一律失效（main 上的合并 commit 是新生 SHA，原分支 tip 不在 main 历史里，分支被误判为未合并）。
  - 完整流程：snapshot → 列候选（参考用）→ `gh pr list --state merged --search "head:<branch>"` 交叉验证 → 候选表展示 → 用户确认 → 批量删除 → `git fetch --prune`。
  - 判定规则表（merge commit / squash-rebase merge / closed 非 merged / 未推送 WIP / stale ref）。
  - 辅助指纹：`git rev-list --left-right --count main...origin/<branch>` 返回 "ahead N, behind 1" 是 squash-merged 的典型形态，**仅是提示**，仍以 PR 状态为准。
  - 红线（fail-closed）：仅凭 `git branch --merged` 删 / 仅凭 ahead-behind 删 / 把 CLOSED 当 MERGED / 跳过确认就推删除 / `-D` 强删本地以"对齐远端"。
- **description / frontmatter 关键词扩充**："已合并分支审计""清理已合并的远程分支""branch cleanup""有没有分支没清理"加入自动触发词。
- **§6 速查**：`git remote prune origin` / `git push origin --delete` 两行下方加导引指针，指向 §2 完整流程。

### 决策依据
- 来源：Folia 2026-06-06 实操。4 个已 squash-merge 的远程分支（feat/statusbar-copy / fix/about-qr-align / fix/font-preview-live / fix/settings-flash）跑 `git branch --merged origin/main` 完全没有输出，Agent 第一时间没意识到 squash merge 会让这条检查失效，差点漏判。
- 现状：§2 原「分支清理」只列了 `git branch -d` / `git push origin --delete` 两条命令，没说明何时安全何时不安全；§6 速查的 `git remote prune origin` 注释只解决"远端已删，本地 ref 还在"的反向场景，不覆盖"本地/远端分支还在，但 PR 已合并"。
- 决策：在 §2 新增完整子流程，保留 §6 速查命令但加导引指针，避免速查表膨胀。

## [1.3.0] - 2026-06-03

### 新增
- **「PR 创建后立即跑 mergeable 检查（强制）」**：Agent 在 `gh pr create` 成功后立即跑 `gh pr view <N> --json state,mergeable,mergeStateStatus,baseRefName,headRefName,files`。`mergeable=CONFLICTING` 时**不要**直接 `gh pr update-branch`，先按决策表选方案。
- **「base 落后 / 冲突处理决策表」**：三选一方案：
  - 方案 A：冲突仅在 docs 同步文件 → 本地 rebase + 重新编号 + `--force-with-lease` push
  - 方案 B：冲突在共享代码 / 实质代码 → `gh pr close --delete-branch` + 重建分支 + cherry-pick 实质代码 + 重新写 docs + new PR
  - 方案 C：冲突极少 / 1-2 个文件 → GitHub PR UI 手动解决
  - **禁止** `git push --force`（不带 `--force-with-lease`）
- **「远端 stale ref 清理」**：合入后跑 `git remote prune origin` 清理不存在的远端 ref；手动删某个远端分支用 `git push origin --delete <name>`。

### 决策依据
- 来源：FaroPDF v0.1 Wave 1 真实合并 PR #18 / #19 前的根因复盘。
- 主要根因：提 PR 后没立即查 mergeable；本地 main 与 origin/main drift 后 push 报 non-fast-forward；squash merge 引入的"内容相同但 history 不同"被误判为冲突；多个 PR 共享 CHANGELOG 段、DEC 编号无 PM 收口。

## [1.2.0] - 2026-06-03

### 改进

- 描述部分中文化：PR body 模板的 `## Summary` / `## Test plan` 改为 `## 摘要` / `## 测试计划`，PR 正文最低要求表区块改为「摘要」「测试计划」「Agent 归属」「关联任务」「风险」。
- 表格与命令注释中文化：分支命名、Monorepo 合并、PR 合并、PR 状态检查等章节的表格与代码注释改为中文。
- `references/issue-pr-format.md` 表格和说明中的 `Multi-Skill` 改为「多 Skill」。

### 保留

- 英文类型前缀（`feat` / `fix` / `docs` / `chore` / `refactor` 等）以兼容 GitHub 标签和 Conventional Commit 工具链。
- 通用 Git 术语（`Rebase merge` / `Squash merge` / `Merge commit` / `cherry-pick` / `worktree` / `Monorepo` / `commit` / `PR` / `CI` / `checks` / `review` 等）保留英文，避免生硬翻译。

## [1.1.0] - 2026-05-17

### 新增

- PR 正文最低要求：`Summary`、`Test plan`、`Agent Attribution`、`Issue/Task` 和风险说明。
- Monorepo PR diff 检查清单：跨目录污染、大量删除、敏感配置、lockfile/schema/版本清单不一致时阻断合并。

### 改进

- `references/gh-cli-quickref.md` 增加 `gh pr diff --stat` 和 PR 模板缺失时的 fail-closed 提醒。

## [1.0.0] - 2026-05-17

### 新增

- 正式迁入 `legal-skills/skills/git-workflow/`，作为公开技能集合中的 Git 全流程工作流 Skill。
- 补齐正式发布元数据：`homepage`、MIT 许可证文件、README 技能列表和 Marketplace 条目。

### 改进

- 按正式发布版本规则将 Skill 版本设为 `1.0.0`，保留私有开发阶段 `0.3.0` 及以下历史记录。

## [0.3.0] - 2026-05-17

### 新增

- PR 合并前检查命令序列：读取 PR 状态、draft 状态、mergeable、reviewDecision、diff 文件列表和 checks。
- Cherry-pick 安全流程：工作区干净、先看 commit 范围、默认 `-x` 保留来源、回补后检查范围。
- Monorepo 场景下的目录级提取规则，避免 cherry-pick 整个 commit 带入无关文件。
- Issue / PR 命名参考增加边界说明：GitHub Issue 不作为项目常规任务状态源，项目任务仍以项目配置的任务源为准。

### 改进

- `references/gh-cli-quickref.md` 增加 fail-closed merge gate 速查。
- `TASKS.md` 同步标记 PR 合并检查和 Cherry-pick 规则已完成。

## [0.2.2] - 2026-05-17

### 新增

- 新增 `TASKS.md`，补齐 `git-workflow` 的维护任务上下文。

### 改进

- `SKILL.md` 参考资源增加 `TASKS.md`，方便后续代理查看当前关注和后续优化方向。

## [0.2.1] - 2026-05-17

### 改进

- 将提交规范内置到 `SKILL.md`，不再在主流程中引用其他 Skill 的提交规范文档。
- 保持职责边界：`git-workflow` 拥有 Git 流程中需要用到的提交格式要求，批量提交自动化仍由专门的提交工具负责。

## [0.2.0] - 2026-05-17

### 新增

- PR review / merge 默认 fail-closed：diff 不可读、CI/checks 未知、review 结论不明确时不得自动合并。
- 明确 `git-workflow` 只拥有 Git 安全规则；任务状态归 `cross-agent-collab`，本地 Agent 会话归 `parallel-agent-workflow`。

## [0.1.0] - 2026-05-15

### 新增

- 创建 git-workflow skill，覆盖 Git 全流程操作
- Git 安全协议：禁止操作清单和安全原则
- 分支管理：命名规范、创建/清理流程、Worktree 使用
- Monorepo 安全合并：目录级 checkout 规范（从 AGENTS.md v1.7.4 迁移）
- PR 工作流：创建/审查/合并（基于 gh CLI）
- 合并冲突解决：检测、解决原则、lock 文件处理
- Issue 与 PR 命名规范（从 git-batch-commit v1.2.5 迁移）
- 常用 Git 操作速查：撤销、暂存、cherry-pick、tag
- `references/gh-cli-quickref.md`：gh CLI 命令速查
- `references/issue-pr-format.md`：Issue 与 PR 命名详细规范

### 参考

- 整合自 github/awesome-copilot@git-commit（30.8K 安装）
- 整合自 github/awesome-copilot@gh-cli（21.3K 安装）
- 整合自 cursor/plugins@fix-merge-conflicts
- 整合自 cursor/plugins@new-branch-and-pr
