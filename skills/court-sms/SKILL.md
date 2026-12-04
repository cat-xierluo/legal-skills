---
name: court-sms
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "1.7.1"
license: MIT
description: 处理法院短信和送达链接，识别立案或开庭通知，下载并归档文书，核对送达证据及期限。zxfw 链接先用 download_zxfw.py 只读探测，按需核验，明确授权后才签收。适用于送达材料处理和事实报告。
---

# 法院短信识别与文书下载

> **有送达链接时，先下载，再规划归档、核验证据及期限、报告。** 立案或开庭等无链接短信按 [sms-formats.md](references/sms-formats.md) 提取并报告信息。
> `SKILL_DIR` 取本文件所在目录，`PY` 取自检输出的 `python_executable`。保留任务的工作目录，由脚本识别是否是案件目录。计划和回执保存在权限受控的暂存目录。

## ① 环境自检（首次使用或排查环境时）

```bash
python3 "$SKILL_DIR/scripts/env_check.py"
```

- `ready: true` → 记下 `python_executable` 作为 `PY`，进入 ②。
- `ready: false` → 换用符合要求的 Python。文书下载、归档和送达证据检查使用 Python 标准库。
- `warn` 不阻断下载。归档位置有问题时将文件留在暂存目录，落盘前核对 `--root` 或配置。缺 `pdftotext` 时使用本机已有的阅读能力。

## ② 下载文书

**zxfw.court.gov.cn（全国法院统一送达平台）先运行：**

```bash
"$PY" "$SKILL_DIR/scripts/download_zxfw.py" --url "<短信里的完整链接>" --output "<私密暂存目录>"
```

读返回 JSON 的 `status`：

| status | 含义 | 下一步 |
|---|---|---|
| `downloaded` | 全部文书通过基础检查 | 记下 `manifest_path`，进入 ③ |
| `partial` / `empty` / `error` | 部分失败、空或出错 | 下载器在原会话内处理一次可识别的附件 403 补下载。仍有失败时保留已下载件，按 [platform-guides.md](references/platform-guides.md) 串行补齐 |
| `needs_config` | API 要求核验但本机缺律师配置 | 按 `identity.next_action` 查 [身份核验与失败问答](references/lawyer-identity.md) |
| `identity_blocked` | 核验被拒或预算耗尽 | 保留同一暂存根目录和 `manifest_path`。`ask_recipient_mobile_last4` 时询问**该条短信实际接收手机号后四位**，然后结束本轮等待回答。收到回答后才用 `--identity-stdin` + `--retry-identity-from` 续跑。`check_delivery_registration` 时提示核对法院登记 |

硬约束：
- **不读 `config/lawyers.json` 的内容、不把后四位写进命令参数、不先试号码**。凭据只来自脚本已匹配的本机配置或用户口述；**禁止从案件档案（case.yaml / 案件信息.md）取当事人证件号或手机号去试**。
- 默认**不签收**。只有用户已明确授权签收才加 `--confirm-receipt`。
- `--identity-only` 只做核验，不是下载前置。

**其他平台**读 [platform-guides.md](references/platform-guides.md) 对应小节。浏览器打开送达页可能触发签收，进入前核对明确授权。

## ③ 归档

缺少案号时，先在暂存区查看文书首页，核对唯一案号与当事人。若同批涉及多个案号，先按文书所属案号分清清单再规划。使用私密暂存目录保存下列 JSON。

可用本 Skill 的归档脚本生成计划。脚本或清单不适用时，按 [archive-rules.md](references/archive-rules.md) 手工核对和归档，已下载的文书继续保留。

```bash
"$PY" "$SKILL_DIR/scripts/archive_document.py" plan --manifest "$manifest" --case-no "$case_no" --party "$party" > "$plan_json"
```

核对 `plan` 输出的 `status`、案号、目标目录及每份文书。使用既有案卷时，即使案号唯一命中，也先按 [归档规则](references/archive-rules.md#既有案卷的上下文核对) 查看案件叙事和程序历程。核对归属后再执行 `apply`，在内部记录和报告中写明关键背景。

| 字段 | 含义 / 动作 |
|---|---|
| `case_selection_required` | 同名、重复案号、当前案卷无可核对案号或案号不符。核对实际归属后，用 `--case-dir` 选定既有案卷，或在确认是独立新案时用 `--new-case` 重做计划 |
| `case_number_required` | 保留暂存，核对完整案号 |
| `base_missing` | 保留暂存，指定或修正私密案件库根目录 |

```bash
"$PY" "$SKILL_DIR/scripts/archive_document.py" apply --plan-json "$plan_json" > "$applied_json"
```

归档基准为案件工作目录、显式 `--root`、`workspace.json.case_root`、普通工作目录，按此顺序选择。案号已核对且无命中时，在基准下建归档目录。文件保留原格式。接收日期可用 `--received YYYY-MM-DD`，更名用 `--rename`。案件台账与叙事由 Agent 按任务另外处理。

## ④ 解析文书 + 核验送达证据 + 期限

1. 读取文书。PDF 可用 `pdftotext -f 1 -l 1 -layout "$pdf" -` 提取首页。扫描件和其他格式用当前环境可用的阅读能力。判决、裁定还须读取末尾救济告知。
2. **送达证据检查**（判决/裁定必做）：按 [service-and-deadlines.md](references/service-and-deadlines.md) 为每份文书×每个受送达人准备证据 JSON，跑
   `"$PY" "$SKILL_DIR/scripts/check_service_evidence.py" "$evidence_json"`。`pending` 保留待核验。
3. 保存内部记录。`record_input` 是私密 JSON，含 `sms_raw`（纯链接可留空）、`received_at`（带时区，可为 `null`）、`source_url` 及 `context_notes`（案卷关系与程序背景的字符串数组）。每个证据输入文件传一次 `--service-file`。

   ```bash
   "$PY" "$SKILL_DIR/scripts/archive_document.py" record --applied-json "$applied_json" --input "$record_input" --service-file "$evidence_json"
   ```

   整批无证据输入文件时，改传 `--service-pending`，记录送达待核验。

   记录落在 Skill 的 `archive/`。手工归档或本次无可下载文书时，按 [archive-format.md](references/archive-format.md) 记录实际结果。目录不可写时报告缺口。送达事实、救济规则和官方放假调休日历均确认后，再回填对应组合的期限字段。

## ⑤ 报告

按 [report-format.md](references/report-format.md) 输出：归档完成（案号/法院/当事人/文件数/位置）→ 文书清单 → 含传票则高亮开庭时间地点 → 含判决/裁定则给已核实期限或待核验原因。多文书逐一解析，部分失败时列出待补件和原始链接。既有案卷出现跨法院并行、管辖回流等情况时，单列「与现有项目的关系」并注明根据。

发现同份 PDF 被拆分为多件时，按 [pdf-postprocess.md](references/pdf-postprocess.md) 核对，并在用户确认后处理。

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
- `env_check.py` 只检查解释器、`pdftotext` 是否可用、归档位置与权限。凭据文件仅由下载器在需要身份核验时读取。

## 故障排除

| 现象 | 处理 |
|---|---|
| 下载返回 HTML 错误页或无效文书 | 按 `failures[]` 核对下载和文件格式，从清单的 `documents[].file` 取已通过基础检查的文件 |
| 列表超时 | 脚本默认最多尝试 3 次。耗尽后看 [platform-guides.md](references/platform-guides.md) |
| 核验被拒 | 询问实际接收手机号后四位，`--identity-stdin` 续跑；最多 2 次 |
| 案号提取失败 | 从文书首页文本取案号后传 `--case-no` |
| 页面需要验证码（非 zxfw 平台） | 通知用户，`handOff` 后等待 |
| 目标目录不可写 | 报告缺口，给出可写替代位置征询 |
| 文件名与项目规范冲突 | 用 `--rename` 指定，默认已对齐案卷惯例 |
