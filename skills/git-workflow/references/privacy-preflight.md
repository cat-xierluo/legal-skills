# Git 隐私预检：检查真实提交与发布对象

## 依赖和职责

- `privacy_check.py` 仅依赖 Python 3.10+ 标准库和 Git；`safe-pr.py` 另需已认证的 GitHub CLI。
- `git-batch-commit` 通过同级 `git-workflow/scripts/privacy_check.py` 复用规则。单独安装 batch 技能时须同时安装同级 workflow 技能；缺失即停止，不回退到无检查提交。
- 这是一组本地工作流门禁，不是服务端安全策略；不安装 hook、不修改 `core.hooksPath`、账号权限或 Git 身份。既有身份、授权、review、CI 门禁仍需满足。
- 模式匹配只能发现已覆盖的结构与本地黑名单，不能判断所有人名、客户关系、案情组合或其他敏感语义；仍须人工检查公开内容。

## 检查时点与对象

| 时点 | 被检查对象 | 绑定方式 |
|---|---|---|
| batch commit | 全部分组最终完整说明（含 Markdown 提取和 `--local-ref`），全部变更路径、暂存 blob、完整 staged patch | 全部通过才预览/提交；原 index 的 tree 快照；临时 index 逐组提交；不重新 add 工作区 |
| pre-commit / commit-msg | staged 内容 / Git 传入的完整说明文件 | 仓库已启用 hook 时复用共享 checker；本次不自动启用 |
| safe-push | 最新 integration base 到待推送 HEAD 的每笔 message、patch、变更 blob | fetch 明确 base ref；固定 base/head OID；身份和隐私核验同一对象；push 使用该 head OID |
| 创建 PR | 目标分支顶点与 PR head 的唯一共同祖先到 head 的每笔 message、patch、变更 blob，最终标题、正文 | 文件只读一次，原字符串传给 gh；默认 draft；提交后复核 PR head、base、文本 |
| squash | 目标分支顶点与 PR head 的唯一共同祖先到 head 的每笔 message、patch、变更 blob，当前 PR 标题正文、最终 squash 标题正文 | 明确 final text，不使用自动拼接；`--match-head-commit` 绑定核验的 head，不绑定 base |

范围为空、缺少 revision/object、浅克隆、graft、读失败或子模块均停止。`safe-push` 与手动 range 模式要求 base 是 head 的祖先；创建 PR 与 squash 改用唯一共同祖先，没有共同祖先或共同祖先不唯一均停止。非 UTF-8/二进制必须有独立格式审查凭据，否则停止。不会将这些情况当作“没有发现”。可读 patch 默认检查删除行；仅对完整 Git hunk 中的 `local-user-path` 删除内容行不产生路径阻断，允许把既有本机路径清理为 `~`、`$HOME` 或相对路径。新增行、上下文、路径元数据、提交说明和变更后的 blob 仍检查本机路径；手机号、私钥与本地黑名单等其他规则在删除行继续检查，案号原则上同样检查。逐笔历史检查不变：待推送范围内先加入路径再删除仍会在早期提交被拒绝。链接改成实体目录时递归检查真实文件及其路径，不把目录当作不可读内容，也不跳过目录；子模块仍停止。二进制材料须先完成下述格式审查，当前脚本不提供跳过开关。仅在远端 main 实际核验且 integration base 为其祖先时，该 base 的直接单父提交可清理完整 hunk 中的既存案号删除行。新增行、上下文、元数据、提交说明及变更后 blob 仍检查案号。普通暂存检查、未指定主干远端的手动 range、其他目标分支、后续提交和合并提交保持严格；先新增后删除仍阻断。

创建 PR 与 squash 读取目标分支的远端顶点，再求它与 PR head 的唯一共同祖先。逐笔检查 head 可达且共同祖先不可达的提交，其中也包括满足这一条件的其他分支提交。共同祖先及其历史属于本次检查的基线。

## 手动启用仓库自带 hook

仓库 `.githooks/` 随本仓库分发，但 Git 默认只读 `.git/hooks/`，因此提交前检查默认不生效。需要时由仓库维护者自行启用一次（相对路径会被每个 worktree 按其工作树根解析，linked worktree 各自生效）：

```bash
git config core.hooksPath .githooks
```

该设置只影响本机与本仓库，不改远端、账号权限或提交身份；相对路径在稀疏检出的 worktree 中若未落盘 `.githooks/`，Git 会静默跳过该 hook。禁用时 `git config --unset core.hooksPath`。

批量提交要求已有 HEAD；首次建库先完成经审查的初始化提交。预检失败不创建任何提交；执行期 hook 或 Git 失败则立即停止。已经成功的本地提交保留，不自动重写/回滚；原暂存快照与工作区保留。外部 hook 若改变提交树或说明，会在提交后检测并阻止继续，不得发布该提交。

## 推送与 PR 使用

从仓库根运行（技能安装在别处时调整脚本路径）：

```bash
bash skills/git-workflow/scripts/safe-push.sh \
  --base origin/main --remote origin --branch feat/example \
  --expected-name '<已确认作者>' --expected-email '<已确认邮箱>'

# final-title.txt 必须单行；正文必须明确写入文件，不能让 gh 自动汇总历史
python3 "$git_workflow_dir/scripts/safe-pr.py" --repo . create \
  --base main --head feat/example --expected-head "$(git rev-parse HEAD)" \
  --title-file final-title.txt --body-file final-body.md

# 仅在用户已授权合并、review 和 CI 都通过后；标题含 (#PR编号)
python3 "$git_workflow_dir/scripts/safe-pr.py" --repo . squash --number 227 \
  --expected-head '<完整已审核 head OID>' \
  --title-file squash-title.txt --body-file squash-body.md
```

准备文本文件时优先放在 Git 目录或仓库外，避免误暂存。`safe-pr.py --repo PATH --remote NAME` 可指定本地检出与远端；PR 的 GitHub 目标由该 remote URL 规范化为 `HOST/OWNER/REPO`（支持 HTTPS、`git@HOST:OWNER/REPO.git` 和 `ssh://git@HOST/OWNER/REPO.git`），不把 URL 内凭据传给 gh，避免默认仓库漂移。本地路径或无法核对的远端格式停止。

创建 PR 的 GitHub API 没有原子 head-OID 条件参数：helper 在发送前后均核对，但并行写同一远端分支仍有极短竞态窗口。使用独占 feature 分支；若后验失败，先查看已创建 PR，不得盲目再次创建。squash 使用服务端 head 条件，仍需事后查看 mergedAt / mergeCommit；本地成功退出不替代合并结果核对。网络失败可能已经产生远端效果，不自动重试。

合并预检有两处边界。其一，`--match-head-commit` 只在服务端绑定 head，不绑定 base；PR 标题正文也只在预检开始时读取。预检通过后到合并之间目标分支再前进，服务端可能基于新的 base 生成结果。其二，本地逐提交扫描的范围与服务端基于 base 生成的 squash 结果不是同一对象，扫描通过不等于服务端最终 tree 已逐字节检查。合并后读取真实 `mergedAt`、`mergeCommit` 并核对目标侧实际内容；要求逐字节保证服务端结果时，另加服务端约束，不把本地预检当作原子锁定。

直接使用 GitHub connector/API 时也必须检查同一组完整文本与准确提交范围，并将已检查的字符串/OID原样作为 API 参数；不得改成自动生成正文或只检查净 diff。普通提交的裸 `git push`、`gh pr create --fill` 与自动 squash message 均不替代此流程。历史重写与精确 ref 删除是专页限定的已授权维护路径，不属于普通提交发表，也不构成任意 force 的例外。

## 待核对项与精确例外

手机号、身份证、座机、本机用户目录、法院案号、私钥标记与本地黑名单都会产生阻断式待核对项。案号命中不等于认定隐私泄露；公开裁判和虚构夹具在人工确认后可精确放行。本人已就某一处命中作出明确答复时，按[本人确认例外](#本人确认例外owner-confirmed)逐处登记。普通 `(#227)` / `Refs #13` 与含 `XXXX` 的案号占位符不会仅因数字被拦截。

### 用 privacy-map.py 定位与登记

诊断只输出规则、行号与两个摘要，不打印原文。`scripts/privacy-map.py` 在指定范围逐提交复算 checker 扫描的全部来源（`commit:<oid>:message`、`commit:<oid>:patch`、`path:<路径>`、`blob:<路径>`，与 checker 同参数），按 (rule, source_sha256, content_sha256) 精确匹配，把每组命中定位到提交与文件，列出这个来源里该规则每一处命中的序号和行号，并打印命中行的本机用户名段：

```bash
# 只映射核对（打印来源、提交、命中序号、行内容摘要与用户名段；需人工的组退出码 2）
python3 scripts/privacy-map.py --repo <仓库> <base> <head> < 诊断文本
# 映射 + 登记占位符例外（写入 Git 公共目录 privacy-reviewed.json 并复用 checker 加载校验）
python3 scripts/privacy-map.py --repo <仓库> <base> <head> \
  --record --reviewer <审查者> [--reason-prefix 前缀] < 诊断文本
# 登记一处本人确认例外（一次调用只登记一处；步骤见下文「登记一处的操作步骤」）
python3 scripts/privacy-map.py --repo <仓库> <base> <head> --confirm … [--dry-run]
```

输出顺序是固定的约定，不随提交时间或哈希种子变化：

- 门禁诊断与 `audit` 的「仍待核对」按扫描顺序列出，同一处只列一次。`range` 按 `git rev-list --reverse` 给出的提交顺序（线性历史即从旧到新），每笔提交先提交说明、再 patch、再变更路径与 blob（路径按字节序）；`staged` 先变更路径与 blob，再暂存 patch。一段文本内按规则声明顺序（手机号、身份证、座机、本机用户目录、法院案号、私钥标记），然后是本地黑名单词，同一规则按行号。
- `privacy-map.py` 的来源组按同一扫描顺序排，同一来源内按同样的规则顺序；不在范围内的来源组排在最后，按规则顺序和两个摘要排。组内 `hit=` 按命中序号，行详情按行号。
- `audit` 的登记列表按登记文件里的条目顺序。

不按摘要排序：提交来源的摘要含提交 OID，而 OID 里带提交时间，同样的内容在不同时间提交会得到不同的先后。

`--record` 仅对规则为 `local-user-path` 且命中行用户名段全部属于占位符白名单（demo / example / your-path 等合成取值）的组写入 `synthetic` 例外；其他规则、含非占位符用户名段或未能映射到范围内来源的诊断一律转人工并退出码 2，不静默放行。工具不联网、不改写历史。回归：`python3 scripts/test_privacy_map.py`。

本地策略放在 `git rev-parse --git-common-dir` 指向的 Git 目录：

- `privacy-denylist`：每行一个需拦截的精确词，空行及 `#` 注释忽略。已有 `.githooks/local-denylist` 可兼容读取，但该文件一旦被跟踪或出现在待发布变更中立即停止。永远不要将真实黑名单提交到仓库、PR 或公开日志。
- `privacy-reviewed.json`：本地 JSON 数组，默认不存在；禁止目录忽略和通配例外。

`synthetic`、`public-judgment`、`reviewed-binary` 三种例外的每条审查记录必须包含以下所有字段；第四种 `owner-confirmed` 多一个 `hit`，`evidence` 是三项对象，格式见[本人确认例外](#本人确认例外owner-confirmed)。

```json
[
  {
    "rule": "case-number",
    "source_sha256": "<诊断中的 64 位 source_sha256>",
    "content_sha256": "<诊断中的 64 位 content_sha256>",
    "kind": "public-judgment",
    "reason": "<为何可公开；须人工核对>",
    "reviewed_by": "<实际审查者>",
    "evidence": "https://<确切公开裁判来源>"
  }
]
```

这是格式模板，不是可直接使用的授权。公开裁判例外仅适用于 `case-number`，必须附 HTTPS 来源；`synthetic` 例外必须记录虚构依据。脚本只验证记录结构与内容绑定，不会联网判定来源真实性，也不会自动生成或批准例外。`local-denylist` 不能被例外放行。

### 二进制与非 UTF-8 材料的人工审查路径

图片先查看实际像素，PDF/Office 文件须用对应格式的提取和渲染工具检查正文、批注、元数据及嵌入内容；非 UTF-8 文本先按确认的编码完整解码检查。仅看文件名、缩略图或文本提取失败不能批准。将具体审查结果保存为本地独立审查产物并计算 SHA-256。

记录仍用上述七字段，但限定 `rule: "binary-content"`、`kind: "reviewed-binary"`，`source_sha256` 与 `content_sha256` 取失败诊断（后者是原始字节 SHA-256）；`evidence` 必须为 `sha256:<独立审查产物的64位摘要>`，reason 说明格式、工具及审查范围，reviewed_by 写实际审查者。脚本不代替审查，不自动写凭据；凭据是审查者声明，不是真实性的密码学证明。换路径或任一字节改变都重新检查；原始字节无法读取时不接受任何例外。

例外绑定“规则 + 来源字符串摘要 + 完整内容摘要”。同案号换文件、正文多一个字、增加另一个敏感字段，都须重审。patch、blob、message 是不同上下文，不能以某个文件的审查记录自动放行提交说明。commit OID 改变时历史记录也需重审。

诊断仅输出规则、行号、两个摘要，不打印原文、文件名或黑名单词。定位来源时可本地计算下列来源字符串的 SHA-256 与诊断比对：`blob:<仓库相对路径>`、`path:<仓库相对路径>`、`staged-patch`、`commit:<完整OID>:message`、`commit:<完整OID>:patch`、`commit-message:<从1开始的排序分组号>`、hook 的 `commit-message`、`create:title/body`、`squash:title/body`、当前 PR 的 `pr:title/body`（title/body 表示两个独立字符串）。

### 本人确认例外（`owner-confirmed`）

登记的是**本人已就该处命中作出明确答复、同意按现状提交发表**这一事实。类型名、记录字段和本节说明都不判断这处命中是不是个人数据；原话逐字留在证据栏，读者自己看。

- **什么时候能用**：本人已就这一处命中作出处可查的明确答复。没有本人答复作出处的命中不能登记，继续改稿或按其余三种例外处理。
- **不替本人作判断**：登记人只填答复出处（事项、事件号）和原话，不写「不是个人信息」「无风险」一类结论。登记命令固定生成 `reason`；手工写入时同样只记事实。
- **逐条登记，不批量**：一条登记绑定「规则 + 来源摘要 + 完整内容摘要」，再加 `hit`——该规则在这份内容里全部命中的序号（从 1 起，按正则扫描顺序）——只放行这一个来源里的这一处命中。同一文件的第二处要另登一条；同一行字出现在另一来源也要另登一条（blob 与 patch 是不同来源，patch 里的行号也与文件不同；文件之后又被改动、该行落在后续提交的 hunk 里时，那个提交的 patch 同样算）。没有通配、规则级、文件级或一次登记多处的入口。
- **`local-denylist` 不可例外**：`local-denylist` 与 `binary-content` 用这个类型登记，整份登记文件校验失败，检查失败关闭。
- **不是通用放行**：其他规则、其他来源、其他命中的检查照旧。本人答复对应哪一处就只登记哪一处；不因为「仓库是私有的」放宽别的命中，也不把一处答复推及同文件的其他命中。
- **证据三项缺一不可**：`evidence` 必须恰好含 `matter`（事项）、`event`（事件号）、`quote`（原话，逐字）三个文本，每一项至少要有一个可见字符（空白与零宽空格之类的不可见字符不算）。缺一项、或某项只有空白或不可见字符，这条登记不被接受：校验报错并指明第几条缺什么，检查失败关闭；不当作「没有这条登记」，也不放行。
- **不重复**：同一处命中被两条登记指向，或这条登记压在一条已整条放行同一来源内容的登记之下，都按校验错误处理。

记录格式（除 `hit` 与 `evidence` 外，字段与其余三种例外相同）：

```json
{
  "rule": "identity-number",
  "source_sha256": "<诊断中的 64 位 source_sha256>",
  "content_sha256": "<诊断中的 64 位 content_sha256>",
  "hit": 1,
  "kind": "owner-confirmed",
  "reason": "本人已就该处命中作出明确答复，同意按现状提交发表；此条登记的是答复本身，不是对内容性质的判断",
  "reviewed_by": "<实际登记人>",
  "evidence": {
    "matter": "<本人答复所在的事项>",
    "event": "<事件号>",
    "quote": "<本人原话，逐字>"
  }
}
```

**失效与撤销**：

- 绑定不上就不生效：内容变了一个字、换了路径或来源、规则不符、那一处命中不在了，都按未登记处理，照拦。这时登记文件里留下的是过期条目。
- 内容变了要继续放行，须本人就变化后的内容重新确认，再按新的摘要和序号重新登记，旧条目删除。
- 撤销办法：从 `privacy-reviewed.json` 删掉这一条。删掉后该处立即恢复拦截，用下面的 `audit` 回读确认。撤销只影响之后的检查；已经提交的内容不会因此消失，需要撤回时按[历史撤回](history-rewrite-and-removal.md)处理。

### 登记一处的操作步骤

供登记人照做。`git_workflow_dir` 是本技能安装目录的绝对路径，命令在目标仓库根运行。除第 5 步外都是只读的；这些命令不联网、不改写历史、不改提交（取诊断前先按既有流程刷新 `origin/main`）。诊断文件和原话文件放在仓库外或 Git 目录，避免误暂存。

1. **固定范围并取诊断（只读）**。`base`、`head` 用门禁实际检查的那一对完整 OID；分支落后于主干时先按 PR 合同追平。每行 `rule=<规则名> source_sha256=<来源摘要> content_sha256=<完整内容摘要> line=<行号>` 是一处待核对命中，三个值照抄，不要手算。

   ```bash
   head=$(git rev-parse HEAD)
   base=$(git merge-base origin/main "$head")
   diag=$(mktemp)
   python3 "$git_workflow_dir/scripts/privacy_check.py" --repo . range \
     --base-oid "$base" --head-oid "$head" 2> "$diag"
   ```

2. **定位（只读）**。把诊断交给 `privacy-map.py`：它列出每组命中的来源、提交、这个来源里该规则每一处的序号和行号（`hit=1(L12) hit=2(L40)`）及所在行内容。本人答复对应哪一行，就取哪一处的序号。退出码 2 表示仍有待人工处理的组。

   ```bash
   python3 "$git_workflow_dir/scripts/privacy-map.py" --repo . "$base" "$head" < "$diag"
   ```

3. **备好证据**。确认本人确已就这一行作出明确答复，记下事项与事件号；原话逐字写入一个 UTF-8 文件，文件内容原样保存（`printf '%s'` 写入不会多出末尾换行）。

   ```bash
   answer=$(mktemp)
   printf '%s' '<本人原话>' > "$answer"
   ```

4. **只读预演**。加 `--dry-run`：命令核对这一处确实在范围内、证据齐全、没有重复，打印将要写入的那一条和它的定位，不写文件。

   ```bash
   python3 "$git_workflow_dir/scripts/privacy-map.py" --repo . "$base" "$head" \
     --confirm --rule '<规则名>' --source-sha256 '<来源摘要>' --content-sha256 '<完整内容摘要>' \
     --hit <序号> --reviewer '<登记人>' --matter '<事项>' --event '<事件号>' \
     --quote-file "$answer" --dry-run
   ```

5. **正式登记**。去掉 `--dry-run` 再运行一次。一次调用只登记这一处。退出码 0 表示已写入并通过 checker 加载校验；2 表示被拒且未写入（按提示改正后重跑）；1 表示登记文件本身无效、写不进去，或写入后未通过校验（已恢复原状）。

6. **回读确认只放行了那一处**。`audit` 里这一条应显示 `used=1 lines=<那一行的行号>`，同一来源的其他命中、其他来源里的同一行字仍列在「仍待核对」下；随后重跑第 1 步的检查命令，诊断里只少了这一处。

   ```bash
   python3 "$git_workflow_dir/scripts/privacy_check.py" --repo . audit range \
     --base-oid "$base" --head-oid "$head"
   ```

7. 对每一处已确认的命中重复 2–6。诊断里还有未登记的命中时门禁仍然拦截；没有本人答复作出处的命中不能登记。同一行有两处命中时诊断只有一行，第二处登记之前这一行一直在；哪一处已登记以 `audit` 为准。

同一路径在范围内被多次改动时，`blob:<路径>` 这个来源字符串不变，但每一版内容有自己的完整内容摘要，各是一组命中：第 2 步的映射输出里会出现多组 `src=` 相同、`cnt=` 不同的 `blob:<路径>`，`--hit` 是对各自那一版内容而言；`commit:<oid>:patch` 本来就按提交分开。逐版按（来源摘要、完整内容摘要）登记，登记一版不会放行另一版里没登记的那一处。

`range` 里的来源——`commit:<oid>:message`、`commit:<oid>:patch`、`path:<路径>`、`blob:<路径>`——都按第 2–6 步用 `--confirm` 登记、用 `audit range` 回读。不在 `range` 来源里的只有批处理、钩子与 PR 的最终文本（`commit-message`、`commit-message:<n>`、`create:title/body`、`squash:title/body`、`pr:title/body`）和 `staged-patch`：这些没有登记命令，按上面的记录格式手工写入，`hit` 按同一条正则在该文本里的命中顺序数，再用 `audit text` 或 `audit staged` 核对。

### 审计登记的使用情况

`privacy_check.py audit` 与门禁用同一组范围（`staged`、`text`、`range`）和同一段扫描，只读：加载时同样校验登记文件（无效即退出码 1），然后列出每条登记在本次范围是否真的用到、用在哪一行；用不到的登记标为「未用到」，其中本人确认登记另标「过期登记」。输出含登记人、事项和事件号，不含原话、命中原文和黑名单词。`lines=` 只对本人确认登记显示。`staged` 范围与门禁一样会把当前暂存区写成一个 tree 对象，不改 index、工作区和提交。

```bash
python3 "$git_workflow_dir/scripts/privacy_check.py" --repo . audit range \
  --base-oid <完整基准OID> --head-oid <完整头OID>
python3 "$git_workflow_dir/scripts/privacy_check.py" --repo . audit text --file <文本文件> --source <来源字符串>
python3 "$git_workflow_dir/scripts/privacy_check.py" --repo . audit staged
```

「未用到」只说明本次范围没有它绑定的一处命中。在登记时对应的范围里出现未用到，就是内容已变化或命中已不在：应撤销，或请本人就现状重新确认后重新登记。

## 回归验证

```bash
python3 -m unittest discover -s skills/git-workflow/scripts -p test_privacy_check.py -v
python3 -m unittest discover -s skills/git-workflow/scripts -p test_privacy_map.py -v
bash skills/git-workflow/scripts/test-check-outgoing-identities.sh
bash skills/git-workflow/scripts/test-identity-audit.sh
```

测试使用隔离临时仓库、运行时构造的虚构数据和假 gh，新增路径清理、链接转目录、敏感子文件、删除行其他敏感项、子模块、patch 元数据及不完整 hunk 正反例，并核验 safe-push 的真实隔离远端 OID；不连接真实案件，不执行真实 PR 合并。覆盖 message-only、先写后删、所有分组预检、`--yes`、Markdown/local-ref、部分暂存、PR/squash 文本、历史读失败、精确放行和普通 PR 编号。

本人确认例外的正反例同样在隔离临时仓库里跑：登记一处后放行、未登记与绑定不上（内容变、来源变、规则不符）仍拦、同一文件第二处仍拦、不豁免其他规则与本地黑名单、证据缺项或原话空白时校验失败并关闭检查、重复登记无效、审计可辨用过与过期、撤销后仍拦，以及 blob 与 patch 分别登记。登记命令覆盖只读预演不写文件、一次只登记一处、缺证据、序号不存在、重复与本地黑名单规则一律拒绝且不写入。
