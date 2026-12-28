---
name: print-manager
description: 在 macOS 上发现 USB、Bonjour/AirPrint 和 IP 打印机，排查找不到设备、离线、卡队列、驱动或打印选项异常，并按授权添加或修复 CUPS 队列、恢复作业和提交测试页。适用于纸张打印机与多功能一体机的打印功能。
license: MIT
metadata:
  version: "1.0.2"
  homepage: https://github.com/cat-xierluo/legal-skills
  author: 杨卫薪律师（微信ywxlaw）
---

# 打印机管理

将整个 `print-manager/` 目录放入当前 Agent 的 Skills 目录。Codex 可放入用户级 `~/.codex/skills/` 或项目级 `.agents/skills/`。在 Skill 目录运行 `python3 scripts/printer_doctor.py <命令>`，也可用脚本的绝对路径从任何目录运行。脚本面向 macOS，使用 Python 3 标准库及系统 CUPS、Bonjour 工具。打印机名称、队列及地址从当前环境查得。系统缺少相关工具时，沿「系统设置 → 打印机与扫描仪」和打印中心做对应步骤。

| 现象 | 先做什么 |
| --- | --- |
| 找不到打印机、首次添加 | `discover` 查 Bonjour 和 `lpinfo` 后端。USB 无后端时用 `system_profiler SPUSBDataType` 检查线缆和物理识别。在局域网发现为空前先确认发现命令有结果以及当前 Wi-Fi/VPN。 |
| 离线、连接超时 | `status` 看队列、URI、默认打印机和服务。网络队列用 `resolve` 和 `probe` 验证原协议、资源路径、设备 UUID 与实时状态。 |
| 暂停、作业卡住、出错 | `status --queue QUEUE` 看是否接收作业和活动作业 ID，`logs` 查看近期 CUPS 错误。区分暂停、等待认证、缺纸与过滤器失败。 |
| 相似型号、设备改名、彩色选项消失 | 按[设备身份与彩色模式](references/troubleshooting.md#设备身份与彩色模式)核对实际设备、队列选项和单次作业设置。 |
| 驱动异常、缺少双面或纸盒选项 | `drivers --match MODEL` 查本机型号，读取[诊断与修复](references/troubleshooting.md)中的驱动、PPD 和候选队列流程。 |
| 检查就绪、耗材 | `probe URI` 查看设备自报状态、耗材和功能。缺失或负数耗材值表示未知。 |

同一台设备可能同时有固定 IP 和 Bonjour 队列。以 UUID 核对设备身份，分别验证每条队列实际使用的协议。`offline-report` 和 `idle` 是队列侧线索，优先用该队列的 IPP/IPPS 端点获知实时设备状态。`lpstat` 报连接失败时同时看 `launchctl`，若沙箱拦截本机 socket，依运行时权限复查。短时发现为空、单个端口成功和作业离开活动列表都只能支持各自那一步的结论。

## 执行修复

选择有诊断证据的最小变更。用户已明确授权某项操作和目标时可直接传 `--yes`。仅要求检查时先交回发现。恢复队列可能释放已有作业，先核对积压。

- `resume QUEUE [--accept] --yes` 恢复指定队列。`cancel JOB_ID --yes` 取消指定活动作业。
- `add QUEUE_PREFIX URI --yes` 用 IPP Everywhere 创建带随机后缀的候选队列，也可指定 `--model ID` 或 `--ppd FILE`。后续操作使用命令回报的完整队列名。专用驱动流程见[诊断与修复](references/troubleshooting.md)。
- `set-default QUEUE --yes` 切换当前用户默认，`--system` 用于明确要求系统级默认的场景。
- 日常保留已有黑白默认，需要彩色时在该次作业中选择。仅在用户明确要求更改默认选项时使用 `set-option QUEUE NAME=VALUE --yes`，名称和值取自 `options QUEUE`。
- `test QUEUE --yes` 向明确指定的队列提交一张系统测试页。先核对接收回执与作业 ID，实物出纸与选项效果由现场核对。

对驱动或队列重建，先建候选、对照选项、验证出纸，再切默认。移除旧队列、处理系统级故障或重置打印系统按[诊断与修复](references/troubleshooting.md)执行。CLI 错误或超时后先重新读回状态，避免重复提交作业或覆盖队列。

## 权限与数据

诊断调用本机系统命令。发现使用本地 Bonjour，IPP 查询只访问用户指定或已确认的打印机。`logs --lines N` 读取本机 CUPS 错误日志尾部（默认 25 行，允许 1 至 100 行），只返回已知错误类别及各自命中行数。未识别类别不代表设备正常。读取失败或超时不展示日志原文，结合队列状态复核。队列变更或打印仅对指定目标执行，使用 macOS 本机授权。驱动软件从官方渠道核验，厂商安装器由用户在 macOS 安装流程中授权。
