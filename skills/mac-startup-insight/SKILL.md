---
name: mac-startup-insight
description: 只读排查 macOS 开机自启、登录项和后台常驻，按功能核对启动配置、当前运行、持续占用和可逆调整。适合“哪些能关”“为什么退出还在跑”“上次之后多了什么”。不用于清理磁盘、卸载应用或直接停服务。
license: MIT
metadata:
  version: "1.0.0"
  homepage: https://github.com/cat-xierluo/legal-skills
  author: 杨卫薪律师（微信ywxlaw）
---

# Mac 自启与后台研判

先回答哪个功能值得处理，理由是减少登录干扰、节省资源还是两者兼有。用户已说明常用软件、远程连接、同步或自动化依赖时直接沿用。偏好未知就给有条件的建议，不推断长期不用。

## 权限边界

- 使用登录用户权限，在本地运行 Python 和系统只读命令。仅检查用户与共享启动目录、可见进程、launchd 服务和所选登录登记。解析 plist 与系统输出时仅保留白名单字段。系统工具可能返回其他账号或含环境信息的记录，不回显原始输出。文件名、标签和应用名称都当作数据。
- 快照含登录项显示名、服务标签、进程名、PID 与时间，保存在仓库外私有目录。不要上传、提交、公开原始清单或取进程完整参数、环境变量、令牌和会话正文。只在必要时用可执行文件名和父进程核对具体身份。
- 不提权，不安装，不联网，不写启动配置，不退出应用。不得根据诊断直接重启、卸载、删除 plist 或批量关后台。用户另行要求操作时核对具体对象、依赖和恢复办法，按授权单独执行。尤其保护当前连接、网络、安全、更新、输入法、备份、同步和在途任务。

## 采集

1. 用本技能绝对路径替换 SKILL_DIR。用普通用户新建私有目录，保留快照和退出码。以下写法适用于 zsh 或 bash，目录创建失败时不继续。

   ```sh
   (
     umask 077
     set -C
     mkdir -p "$HOME/.local/state/mac-startup-insight" || exit 2
     dest=$(mktemp -d "$HOME/.local/state/mac-startup-insight/run.XXXXXXXX") || exit 2
     echo "$dest/snapshot.json"
     python3 -B "SKILL_DIR/scripts/inspect_mac.py" --login --samples 12 --interval 5 > "$dest/snapshot.json"
   )
   ```

2. 记录 `uptime` 与 `/usr/sbin/sysctl hw.memsize vm.swapusage`。需要核对后台登记时，初次采集可追加 `--btm`。它会调用 `sfltool dumpbtm`，系统可能请求认证，遇到提示或超时跳过，不反复尝试。可以直接核对“系统设置 → 通用 → 登录项与扩展”中的“登录时打开”和“App 后台活动”。区分界面所见、旧接口 `legacy_login` 和后台登记 `btm`。旧接口可能漏项，后台登记里的辅助程序名称也可能和应用名称不同。
3. JSON schema 1 的 `issues` 非空时脚本退出 1，只使用成功部分。参数或平台错误退出 2。可选来源为 null 代表未请求或读取失败。进程样本不足两次时不判断持续性。检查时间戳与有效样本数，遇到安装、更新、索引或大批任务，在负载变化后再采一轮。不要为测试注销或重启。

## 判断

1. 先按 `domain + label` 对齐 `jobs`。分清用户、全体用户的登录代理和系统守护进程。空文件字典单列，重复项注明来源。RunAtLoad 表示加载时触发，KeepAlive 可能附带条件，StartInterval 表示定时，MachServices 等可能按需唤醒。最后一轮的 `running` 有 PID，`loaded_idle` 已加载但没有 PID，`unseen` 是在该域没看到，`unknown` 是查询失败。覆盖规则 `override`、plist 默认值、登记许可与运行状态分栏，任何一项都不能独自证明下次登录必然启动。
2. 按 `processes` 核对 PID、启动时间、父进程和 `owner`。后者沿父链匹配最近的已知 plist 服务，未匹配、冲突或跨轮归属变化时保留未知。域查询和进程采样之间可能发生退出或 PID 复用，关键项复核。启动器退出后应用可能仍在运行。相同程序名、已打开的应用、后台任务许可均不足以证明开机自启。
3. 对照 `cpu_pct` 出现次数、`mean_pct_seen`（仅出现时的均值）、`cpu_time`（累计处理器时间）与 `elapsed`。单核约为 100%，不要把单次尖峰或累计量当作当前负载。RSS 是最后一次可见的驻留量，不能相加推算释放量。对持续热点可用 `top -l 2 -s 3 -pid 数字PID -stats pid,command,cpu,time,mem` 的第二次结果交叉核对。睡眠问题用 `pmset -g assertions`，仅摘录持有进程、类型和时长。不要停系统进程。
4. 有旧快照时核实同机、同用户、同来源和版本。按域与标签对比新增/消失、触发方式、覆盖规则和运行变化，登录项另比。缺测一侧写未知，配置消失不等于卸载。短时进程退出与永久关闭自启分别验收。

## 交付与复查

给出采样时段、最值得处理的功能、直接证据和建议。按“优先排查负载、可改手动、保留、已禁用或待核”分组。对每个建议说明停用会失去什么、在哪里恢复、如何复查。先考虑应用内开关，再看系统设置。每轮只调整一组，比较相近工作负载下的复测结果。下次自然登录再核实登录行为。

例如，某同步启动器为 loaded_idle，客户端仍在运行。报告为“启动器当前空闲，客户端在运行。依赖自动同步时保留”。若查询失败，不能归为已禁用。若父进程很闲而子进程持续高占用，先排查具体子进程。用 `python3 -B "SKILL_DIR/scripts/check_cases.py"` 复验解析、归属与缺测反例。脚本检查不代表多轮指令稳定性验收。

## 依赖

- 系统需要 macOS 的 launchctl、ps、plutil。可选 sfltool、top、pmset、sysctl，以及已安装的 Swift 工具链（仅 --login 使用随附的 scripts/login_items.swift，依赖已弃用的会话列表接口，缺失时省略 --login 并核对界面）。不涵盖全部系统内置服务、扩展、cron、应用内部任务和上次会话恢复。
- Python 3.9+，仅标准库。缺少解释器时说明缺口，可由用户自行选择 `brew install python`。脚本不安装依赖。
