# 律师配置与新版身份核验

## 首次配置与选择律师

真实配置是 Skill 内部的 `config/lawyers.json`，模板为 `config/lawyers.example.json`。首次需要核验而配置缺失时，询问本次受送达律师的姓名、手机号，并告知仅保存在本机私有配置供以后自动核验；保存后接续原任务。无需提前收集整家律所的资料。

- 以短信/案件中已确认的受送达人或用户本次指定为准，为每位律师使用稳定 `lawyer_id`，不是每个案件重新建一份手机号。
- 已确认律师且资料齐全时直接复用，不重复询问；多位律师时必须明确选择，不能轮流试他们的手机号。短信称呼不足以确认身份时才问归属。
- 调用核验时必须传入已经匹配的 `--lawyer-id`，即使只配置一位律师也不默认认作本次受送达人；Agent已从上下文确认并匹配ID时直接代入，无需重复让用户选。
- 默认使用手机号。只有手机号核验失败或用户指定证件方式时才询问证件号码**后四位**，不收集完整身份证号；当前页面支持数字/字母，保留前导零及大小写。
- 用户更正手机号时只更新对应律师，保留其他律师及已保存证件后四位；不因一次拒绝覆盖配置、切换其他律师或遍历后四位。

优先使用配置脚本，避免把手机号写进命令参数、脚本源码或日志：

```bash
# 交互录入手机号，输入不回显；lawyer-a 是稳定内部标识
python3 scripts/lawyer_config.py set --lawyer-id lawyer-a --name "律师姓名"

# Agent 已从用户取得资料时，用 --stdin 传入 JSON，避免把号码放进参数
python3 scripts/lawyer_config.py set --lawyer-id lawyer-a --name "律师姓名" --stdin

# 仅列配置身份和字段是否具备，不打印手机号
python3 scripts/lawyer_config.py list
```

`--stdin` 接收 `{"mobile":"用户提供的手机号"}`；按需补充 `id_last4`，不接受完整证件号码。通过程序调用时用 `subprocess.run([...], input=json.dumps(...), text=True)`；交互记录、临时输入文件和配置均不得进入 Git、截图或公开诊断。

脚本原子写入配置，文件权限 `0600`，同次写入持有独占锁；真实配置被仓库现有 `**/config/*.json` 忽略规则排除。公开交付只包含 example，不带实际配置。不在更新 Skill 时覆盖已有配置。

## 当前官网流程

2026-11-04 从法院公开静态资源确认，未调用任何带真实案件参数的业务接口：

- `getSfhyKg`：请求含 `qdbh/sdbh/sdsin`，链接有 `mm` 时原样保留；`code=200` 且 `data=true` 或 `"true"` 时显示身份核验。
- `checkSdryxx`：同样的链接参数，再加 `jylx` 与 `jyz`。`jylx=sjhm` 代表手机号，`zjhm` 代表证件号码；`jyz` 为相应后四位。当前页面默认显示证件方式，但提供切换手机号的入口。
- 核验成功才获取文书。官网页面在取到列表后发签收；法穿下载器原有签收→列表顺序也保留。**本下载器先确认核验开关并按需核验，再在已授权时签收，随后取列表**。
- 同一次操作使用同一 HTTP Cookie 会话；不把“后四位”塞进 `sdsin`，不猜测接口字段，不因签收成功跳过身份核验。

```bash
python3 scripts/download_zxfw.py \
  --url "{完整送达链接，保留mm等原参数}" \
  --lawyer-id lawyer-a \
  --confirm-receipt \
  --output /tmp/court-sms-staging/
```

用户已明确授权签收时使用上例；一般仅下载模式省略 `--confirm-receipt`。此前授权继续有效，不重复设确认点。用户明确暂不签收时，也不能打开会自动签收的网页。

## 状态与失败处理

| 结果 | 操作 |
|---|---|
| `identity.status=not_required` | 本链接关闭身份核验，接续签收/下载，无需索取手机号 |
| `status=needs_config` | 按 `identity.reason` 补律师或手机号；多律师缺归属时先选定，保存后接续 |
| `identity.status=verified` | 核验接口业务成功，接续下载；清单只记律师ID与方式，不记手机号或后四位 |
| `status=identity_blocked` | 拒绝、未知开关或服务异常；停止签收和列表请求，核对同一律师资料或进入授权内的真实页面核验 |
| `status=downloaded` | 所有文书通过基础下载检查；仍需文书解析与送达证据核对 |

错误后四位只提交一次，不自动猜测或遍历身份。取列表失败时保留原会话和已下载文件；浏览器核验以当前页面字段为准，同一律师可通过“切换输入手机号后四位”进入手机号模式。确认核验成功并取得文件后才报告下载/归档完成，不把手机号核验成功或签收接口响应直接作为法律送达日期。

## 来源与验证边界

- [法院公开页面入口](https://zxfw.court.gov.cn/zxfw/)。
- [公开入口脚本 index.98125694.js](https://zxfw.court.gov.cn/zxfw/static/js/index.98125694.js)：配置 `getSfhyKg`、`checkSdryxx` 等端点。
- [送达共用脚本 c1821102.js](https://zxfw.court.gov.cn/zxfw/static/js/pagesAjkj-app-wssd-index~pagesAjkj-common-wssd-index.c1821102.js)：四位输入、方式切换、请求字段与调用逻辑。

资源名称属于本次核对快照，不硬编码为永久浏览器入口。纯合成回归验证配置、参数、会话和操作顺序；真实法院业务响应、具体新版短信及验证码链路仍为 `NOT_VERIFIED`。
