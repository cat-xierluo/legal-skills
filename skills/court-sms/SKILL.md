---
name: court-sms
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "1.7.0"
license: MIT
description: 本技能应在用户收到法院短信（文书送达、立案通知、开庭提醒等）或直接给出 zxfw.court.gov.cn 送达链接时使用：跑环境自检，用官方 API 直连下载文书，归档到匹配的案件目录，核对送达证据后报告上诉等期限。zxfw 链接一律先跑 download_zxfw.py，不要先开浏览器；不要用于判决书解读、合同审查等深度分析。
---

# 法院短信识别与文书下载

> **执行顺序固定为 ①自检 → ②下载 → ③归档 → ④核验期限 → ⑤报告。每步都是一条命令，按返回的 JSON 字段决定下一步；不要跳步、不要并行、不要自己手搓浏览器流程。**
> 命令中的 `scripts/` 相对本 Skill 目录；`PY` 指 `${SKILL_DIR}/scripts/env_check.py` 输出里 `python_executable` 的那个解释器。

## ① 环境自检（每次会话首次使用时跑一次）

```bash
python3 scripts/env_check.py            # 输出 JSON；退出码 0=就绪，1=有阻断项
```

- `ready: true` → 记下 `python_executable` 作为 `PY`，进入 ②。
- `ready: false` → 把 `fixes[]` 原文展示给用户，**按用户授权执行修复**（`pip install`、`chmod`、修正 `case_root`）；未获授权不得自行安装或改配置。`yaml` 项 fail 时，先尝试 `fixes` 里给出的其他解释器（如 `/usr/bin/python3`）再跑一遍。
- `warn` 不阻断；`config.workspace` 为 warn 时归档基准按 cwd 处理（见 ③）。

## ② 下载文书

**zxfw.court.gov.cn（全国法院统一送达平台）——只走下面这一条命令，禁止先开浏览器：**

```bash
$PY scripts/download_zxfw.py --url "<短信里的完整链接>" --output "<私密暂存目录>"
```

读返回 JSON 的 `status`：

| status | 含义 | 下一步 |
|---|---|---|
| `downloaded` | 全部文书通过基础检查 | 记下 `manifest_path`，进入 ③ |
| `partial` / `empty` / `error` | 部分失败/空/出错 | 按 `failures[]` 与 `reason` 处理；签名地址 403 → 重新跑同一条命令刷新地址；仍失败才按 [lawyer-identity.md](references/lawyer-identity.md) 末段进入浏览器 |
| `needs_config` | API 要求核验但本机缺律师配置 | 按 `identity.next_action` 查 [身份核验与失败问答](references/lawyer-identity.md) |
| `identity_blocked` | 核验被拒或预算耗尽 | `next_action=ask_recipient_mobile_last4` → **向用户询问该短信实际接收手机号后四位**，用 `--identity-stdin` + `--retry-identity-from` 续跑；`check_delivery_registration` → 停止，提示核对法院登记 |

硬约束：
- **不读 `config/lawyers.json` 的内容、不把后四位写进命令参数、不先试号码**。凭据只来自脚本已匹配的本机配置或用户口述；**禁止从案件档案（case.yaml / 案件信息.md）取当事人证件号或手机号去试**。
- 默认**不签收**。只有用户已明确授权签收才加 `--confirm-receipt`。
- `--identity-only` 只做核验，不是下载前置。

**其他平台**（`sd.gdems.com` / `jysd.10102368.com` / `dzsd.hbfy.gov.cn` / `sfpt.cdfy12368.gov.cn` 及同构异域名）：读 [platform-guides.md](references/platform-guides.md) 对应小节；进入任何浏览器页面前先向用户确认"打开该页面会向法院写入签收记录"。

## ③ 归档

```bash
$PY scripts/archive_document.py plan --manifest "<manifest_path>" --case-no "<案号>" --party <当事人> [--root <案件库根目录>]      # 先看计划
$PY scripts/archive_document.py apply --manifest "<manifest_path>" --case-no "<案号>" --party <当事人> [--root ...] [--rename "<YYMMDD 文书名>"]  # 再落盘
```

按 `status` 与 `match.by` 行事：

| 字段 | 含义 / 动作 |
|---|---|
| `match.by = case_no` | 案号精确命中既有案卷 → `apply` |
| `match.by = parties` 且 `warnings[]` 非空 | 疑似跨法院/同名当事人 → **报告里单列「与现有项目的关系」**，由用户确认后再 `apply` |
| `will_create_case_dir = true` | 基准目录内无匹配 → `apply` 会按 `new_case_dir_template` 新建并自动建 `08 - 🏛️ 法院送达` 子目录 |
| `status = no_match_in_cwd` | cwd 既非案件目录又未配 `case_root` → **停下**，按 `next` 提示用户传 `--root` 或先建档；**不得用「未知案号」建目录** |
| `status = base_missing` | `case_root` 指向不存在目录 → 修正配置或传 `--root` |
| `items[].convention` | 命名已自动对齐目标目录既有惯例（`yymmdd` / `legacy`）；与项目 `OutputStandards.md` 冲突时用 `--rename` 覆盖 |

归档基准目录优先级（脚本已内置，不要手工重判）：**cwd 本身是案件目录 > `--root` > `config/workspace.json.case_root` > cwd**。

然后写内部记录：

```bash
$PY scripts/archive_document.py record --plan-json "<apply 输出的 JSON>" --sms "<短信原文>" --received-at "<ISO8601>" --source-url "<链接>" --manifest "<manifest_path>" [--service-file "<④的送达证据 json>"]
```

- 记录落在 **本 Skill 目录 `archive/`**，格式见 [archive-format.md](references/archive-format.md)；目录不可写时说明缺口并征询可写替代位置，**不得**写进案件文件夹。
- **归档只落 PDF**。不要顺手改 `案件信息.md`、`case.yaml`、时间线——那是 case-progress skill 的工作流收尾，由用户确认后单独执行。
- 基准目录规则与上下文核验细节（跨法院并行、重复立案、同名陷阱）：[archive-rules.md](references/archive-rules.md)。

## ④ 解析文书 + 核验送达证据 + 期限

1. **提取首页文本**（`pdftotext -layout <pdf> - | head -80`）识别类型：传票/通知书/起诉状/判决书/裁定书。判决、裁定**必须读到末尾救济告知**，不能凭标题认定审级或可上诉性。
2. **送达证据检查**（判决/裁定必做）：按 [service-and-deadlines.md](references/service-and-deadlines.md) 为每份文书×每个受送达人准备证据 JSON，跑
   `python3 scripts/check_service_evidence.py <证据.json>` → `confirmed` 才可计算期限；`pending` 则 `deadline_status=pending`、`appeal_deadline=null`，报告写"待核验"。
3. 期限计算：不计起算当日、期间内节假日照计、仅末日顺延；核对当年官方放假调休日历。确认后把 `document.service / deadline_status / deadline_basis / appeal_deadline` 回填到 ③ 的记录文件。

## ⑤ 报告

按 [report-format.md](references/report-format.md) 输出：归档完成（案号/法院/当事人/文件数/位置）→ 文书清单 → 含传票则高亮开庭时间地点 → 含判决/裁定则给已核实期限或待核验原因。部分失败列出失败文书与原始链接。多文书逐一解析。

---

## 按需参考

| 需要 | 读 |
|---|---|
| 核验被拒后如何问答、本机律师配置、`--retry-identity-from` 续跑 | [lawyer-identity.md](references/lawyer-identity.md) |
| 归档基准目录三级优先级、跨法院/同名陷阱核验 | [archive-rules.md](references/archive-rules.md) |
| 内部归档记录字段字典、送达/期限字段 | [archive-format.md](references/archive-format.md) |
| 送达证据 JSON 结构、期限适用与日历规则 | [service-and-deadlines.md](references/service-and-deadlines.md) |
| 报告模板 | [report-format.md](references/report-format.md) |
| 短信分类、案号正则、文书标题映射 | [sms-formats.md](references/sms-formats.md)、[sms-patterns.json](references/sms-patterns.json) |
| 广东/集约/湖北/司法送达网流程、三级失败兜底 | [platform-guides.md](references/platform-guides.md) |
| PDF 拆分检测与合并（可选） | [pdf-postprocess.md](references/pdf-postprocess.md) |
| 上游归属 | [ATTRIBUTION.md](references/ATTRIBUTION.md) |

## 配置

| 文件 | 管什么 | 关键字段 |
|---|---|---|
| `config/workspace.json` | **文书归档到哪里** | `case_root`（`null`=用 cwd）、`search_depth`（默认 3）、`new_case_dir_template`；模板见 `workspace.example.json` |
| `config/lawyers.json` | 本机律师私有手机号（0600，已 gitignore） | `lawyers.{id}.name/mobile`，按需 `id_last4`；仅 API 确需核验才由脚本读取 |
| `config/user-preferences.json` | PDF 后处理偏好 | `merge_strategy`、`rename` |

配置改完下次执行即生效。**`archive/` 与 `lawyers.json` 含敏感诉讼数据，勿提交仓库或同步第三方。**

## 隐私与授权（透明告知）

- 文书与归档记录落本地（案件目录 + Skill 内 `archive/`）；`case_root` 请指向私密路径。
- zxfw 签收会向法院写入查收记录：**仅用户明确授权时** `--confirm-receipt`；浏览器路径打开送达页也可能触发签收，进入前确认。
- 默认先只读 API 探测，成功时不读取或询问手机号；发往法院的仅是后四位，不收集完整身份证号。
- 新建案件目录、写入内部归档记录按流程自动执行，无需逐步确认。
- `env_check.py` 为只读自检：用 `importlib` 探测 PyYAML 是否可导入、用 `subprocess` 调 `pdftotext -v`、读取两份 config JSON 的结构与权限。它**不安装、不修改、不联网**，不读取 `lawyers.json` 的字段值，只报告文件是否存在/可解析/权限是否 0600。

## 故障排除

| 现象 | 处理 |
|---|---|
| `env_check` 报 `yaml fail` | 按 `fixes` 升级 PyYAML 或换解释器；不要绕过 |
| 下载返回 HTML/XML 而非 PDF | 走了浏览器或抓了 viewer 页；回到 ② 的 `download_zxfw.py`，从 manifest 的 `documents[].file` 取文件 |
| 列表超时 | 脚本已自动重试 3 次；仍失败按 [lawyer-identity.md](references/lawyer-identity.md) 末段处理，不要并行开浏览器 |
| 核验被拒 | 询问实际接收手机号后四位，`--identity-stdin` 续跑；最多 2 次 |
| 案号提取失败 | 从文书首页文本取案号后传 `--case-no` |
| 页面需要验证码（非 zxfw 平台） | 通知用户，`handOff` 后等待 |
| 目标目录不可写 | 报告缺口，给出可写替代位置征询 |
| 文件名与项目规范冲突 | 用 `--rename` 指定，默认已对齐案卷惯例 |
