---
name: case-dashboard
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "0.9.3"
license: CC-BY-NC
description: 律师案件看板。本地看板服务（案件总览、任务三态看板、期限预警、进度写回）＋周研判分析。当用户说"打开看板/dashboard/案件面板/看下案件进度/给我案件周报研判"时使用。案件状态写入与上下文管理用 case-progress（/progress 命令也归它）。不要用于：案件实体分析、文书起草、法律研究。
---

# case-dashboard - 案件看板与项目管理

## 职责边界

| 功能 | 形式 |
| --- | --- |
| 看板生命周期 | `/dashboard`：健康检查 7879 → 未运行则启动 → 打开浏览器；端口占用 / PyYAML 缺失 / 扫描为空排障 |
| 进度分析 | `/dashboard --review`：周研判（停滞案件、期限叠加风险、下一步建议），按下文只读流程执行 |

> 项目管理（`/progress`：新增任务、推进状态、登记期限、更新阶段）自 v0.1.1 起归 **case-progress** skill。

看板读取合法的存量月级法定截止日期（`YYYY-MM`）时保留台账原字面并显示“日期待核”，不补日、不计算剩余天数、不分级为正常或紧急，不放入具体日历日期格；今日焦点、概览、案件卡和详情显示待核计数/记录，其他有效期限继续可见。已完成或抵消的期限不计入活动待核项。非法日历月份/日期仍明确返回读取错误；期限的真实截止日由人工回原始材料核对，不由看板推断。

## 周研判（只读）

`/dashboard --review` 是交给 Agent 的研判请求，勿把 `--review` 传给 `scripts/dashboard_server.py`。

1. 明确研判周起止日期和数据截至时间。只读用户授权的案件快照或 v4.0 台账，按完整案件短码（含后缀）逐卷核对。缺卷、重码、日期不明、同步过期等列入待核，不把缺少记录推断为无风险或停滞。
2. 按卷列明最近一次有据可查的进展、未完任务与到期日，分别列出已逾期、本周期限叠加和需跟进的停滞事项。每条注明短码、记录日期和依据，区分已核事实、风险判断与下一步建议。
3. 只输出研判，不启动服务、不改任务或日历、不发通知。需要执行建议时另取用户确认，交 `case-progress` 处理。

## 看板任务写回

用户手动切换时，向 `POST /api/v1/task/toggle` 传回总览或详情中同一任务的 `case_id`、原样的 `source_ref`（`kind=case_store`、`task_id`、`revision`）和 `target_status`（`todo` 或 `done`）。服务端绕过展示缓存，核对唯一卷目录、唯一台账、短码、任务及读取版本，再交写端。缺少短码、来源类型或状态无效返回 400，重码、任务缺失、版本缺失或过期、写端拒绝等返回 409。依提示核对案卷、刷新后重新确认，不自动重试。

读取版本与案卷、台账文件、内容和任务绑定。同一进程串行复核和调用。写端没有预期版本参数，复核后到写端加锁前仍可能发生外部变更。

庭期提醒只包含待举行的有效场次；日历保留历史并标注取消或已进行，详情保留变更历史与原通知入口。期限按每次请求的本地业务日期计算，跨日刷新缓存。台账日期无效时接口返回错误，核对台账后重试。

若台账解析失败，先检查报错中的案件短码和文件格式。若提示 PyYAML 不兼容，用启动看板的解释器执行 `python3 -c "import yaml; print(yaml.__version__, yaml.safe_load('ok: true'))"`。若只有加上 `PYTHONNOUSERSITE=1` 才能正常解析，可用同一环境启动看板和写入引擎。扫描失败时不能据此判断没有开庭安排。

## 开发红线（符号链接安装的硬约束）

1. **路径解算禁止依赖 `__file__.resolve()`**：本 skill 以符号链接安装（如 SuitAgent `.claude/skills/case-dashboard` → 本目录），`resolve()` 会穿透链接回到本仓库。项目根一律通过 **cwd 向上发现**（找到含 6 位数字开头案件目录的祖先）或 `--root` 参数 / `SUITAGENT_ROOT` 环境变量指定。
2. **运行时数据绝不入 skill 目录**：本仓库公开，case.yaml、`.audit.jsonl`、看板产物等全部落消费项目案件目录；skill 目录仅代码与文档。
3. **端口参数化**：默认 7879（`DASHBOARD_PORT` 可覆盖），与 content-registry(8765)、idle-task-runner(7878) 互让。
4. **单一写入实现**：一切对 case.yaml 的写入经 **case-progress skill** 的 case_store CLI（本 skill 的 server 经 subprocess 调用，禁跨 skill import）——schema 校验 → 行级 source 保护 → flock → 原子替换。
5. **零构建**：前端为单文件 HTML，不引入 node_modules 构建链。

## 目录结构

- `scripts/dashboard_server.py` 提供 HTTP 路由，写回调用 case-progress 的 case_store CLI。
- `assets/dashboard.html` 是单文件前端。
