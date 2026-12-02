# macOS 打印诊断与修复

## 设备、连接与状态

1. 用 `status` 确认队列名称、设备 URI、接收状态、有效默认和活动作业 ID。`launchd` 处于按需等待且 `lpstat` 可用时无需重启。若两者均失败，分别确认本机 CUPS 服务状态与执行环境是否能访问 socket。
2. Bonjour 队列的 `dnssd://` URI 实例名含百分号转义。先用 `discover` 取服务实例和类型，再运行 `resolve '实例名' --service _ipps._tcp`（或 `_ipp._tcp`）。按 TXT `rp` 获取资源路径，保留 IPPS 主机名以便验证证书。多个接口或记录时选与设备 UUID、地址和当前网络一致的一条。
3. 将已核实的端点传给 `probe`。例如 `probe 'ipps://printer.local:631/ipp/print'`。若没有确定资源路径，从 Bonjour 或设备管理页核实。比较 IPP `printer-uuid`、`printer-state`、`printer-is-accepting-jobs` 和 `printer-state-reasons`。检查 IPPS 时，普通 IPP 查询结果仅说明普通 IPP 路径。证书出错时核对主机名、时间和受信证书，保留原队列等待核实。
4. 无 IPP 响应时对照 Mac 的网络和路由，必要时用 `route -n get HOST` 和 `nc -z -G 3 HOST PORT` 分开核对。631 常用于 IPP/IPPS，9100 常用于 Socket，515 常用于 LPD。按配置的实际协议和端口解释结果。USB 队列无候选时先检查供电、线缆、转接器、直连和系统 USB 枚举。
5. 印量、耗材和卡纸优先看设备自报与面板。`marker-levels` 的负数保留原义。计费、部门代码、认证或锁定打印依原有组织配置处理。

### 队列告警与实时连接

在 `status` 的 `local_queues` 中取 CUPS 队列标识和设备 URI。空字典表示尚未配置本机队列，可从 `discover` 开始。Bonjour 设备可以处于已发现、尚未添加的状态。

若队列报告 `offline-report`，先解析它实际使用的 Bonjour 服务类型与资源路径，再对该端点执行 `probe URI`。设备自报在线且接收作业时，继续检查队列是否暂停、作业报错、网络切换或应用选中了另一队列。端点可达仅验证连接。若通过原队列提交仍失败，先找同设备已有的可用队列；证据指向原队列配置故障时，才进入候选队列流程。

## 设备身份与彩色模式

设备名、品牌相近或 Bonjour 列表刷新时，先把队列 URI、TXT 中的 UUID 和设备回报的 `printer-uuid` 对上，再以真实型号、当前地址和机身标签辅助判断。同一台设备可以有固定 IP 与 Bonjour 两个入口。标识缺失或不同、或者连接的是共享打印服务器时，进一步确认实体与队列映射。

| 层级 | 核对方法 |
| --- | --- |
| 设备或共享端点 | `probe URI` 查看 `color-supported`、`print-color-mode-supported` 和耗材。字段缺失表示当前端点未提供该信息，必要时查设备面板或厂商规格。共享队列的声明反映该端点对外提供的能力。 |
| 本机队列 | `options QUEUE` 列出驱动公开的选项。不同驱动可能使用 `ColorModel`、`ColorMode` 或其他选项名。PPD 有 `ColorDevice` 时可交叉核对。没有 PPD 或选项无法读取时，用设备 IPP 属性和应用打印窗口继续确认。 |
| 作业与默认值 | `lpoptions -l` 风格输出中，星号标记当前选择。比如 `*Gray RGB` 表示默认黑白、可选彩色，`*Gray` 说明这个选项只公开了灰度。再核对应用的「黑白打印」开关及所选打印预设。 |

需要时在单次打印中选择彩色，保留用户原先的黑白默认值。只有要求持久更改时才使用 `set-option QUEUE NAME=VALUE --yes`，将占位值替换成当前队列实际列出的选项和值。该设置针对当前登录用户的 CUPS 打印选项，应用预设可以覆盖它。

如果设备和队列都只提供黑白，先核对是否选中了相似型号的另一台设备。若确认同一台设备实际支持彩色，依次检查管理策略、共享队列配置和所用驱动。确认队列能力配置有误时，按下节创建候选队列，保留现有打印入口。

## 驱动与队列

1. 先确认实际型号、macOS 版本和架构（`sw_vers`、`uname -m`），以及要保留的彩色、双面、纸盒、装订和认证能力。用 `system_profiler SPPrintersDataType` 看现用驱动，`options QUEUE` 查看 PPD 的彩色字段和设备选项。给用户概括相关项，避免输出账户或 PIN。
2. `Filter failed` 时从错误日志定位具体过滤器、文件缺失、签名/架构问题或数据格式错误。若有对应 PPD，可按 `status` 中的实际路径用 `cupstestppd -r -W translations PATH` 验证，并读具体失败原因。命名与翻译瑕疵不足以证明正在使用的驱动损坏。缺省纸型、输出尺寸或颜色有误时，同时核对应用打印设置和设备纸盒配置。
3. 支持 AirPrint 的设备可从系统设置添加并在“使用”中选 AirPrint。命令行用 `add QUEUE_PREFIX URI --yes` 创建候选队列，系统队列名由该前缀和随机后缀组成。设备确需专用功能时，`drivers --match MODEL` 查当前安装的型号，并用 `--model ID` 指定精确的 CUPS 型号标识。使用可信的本地 PPD 时传 `--ppd FILE`，核对所需过滤器在本机可用。对仅能通过厂商组件识别的 USB 设备或需要组织认证的共享队列，沿系统设置、厂商或组织的配置入口添加。
4. 缺驱动或过滤器时，从厂商官方支持页或组织批准的分发渠道查匹配机型、macOS 与架构的驱动。核对版本、支持范围、下载来源、签名和厂商提供的校验值。对 `.pkg` 可用 `pkgutil --check-signature FILE.pkg` 辅助核对发布者。安装通过 macOS Installer，按其提示授予管理员权限。安装后重新查 `drivers`，再用新队列验证。
5. 候选创建后使用回报的完整队列名，核对 URI、型号、选项和纸盒，再用 `test QUEUE --yes` 提交一张测试页。结合打印中心和实际纸张确认输出，必要时用获准的样张单独核对装订、双面、彩色或计费。通过后切换默认。候选失败时保留原队列，按候选 URI 和驱动重新排查。移除具名旧队列前记录 URI、驱动、默认项和需要重建的选项，检查活动作业，按授权在「系统设置 → 打印机与扫描仪」移除。

## 服务与系统级故障

- 只有单台出问题时沿设备、协议、队列的证据修复。多个正常可达端点同时失败，且本机 CUPS 确实无法服务时，检查 `launchctl print system/org.cups.cupsd`、CUPS 日志以及是否还有活动作业。需要重启本机服务时先确认影响并获授权，再由管理员使用系统支持的方式处理，回来用 `status` 核对队列与调度状态。
- 只有其他方式已排除且用户确认影响范围时，使用 Apple「系统设置 → 打印机与扫描仪 → 按住 Control 点按列表 → 重置打印系统」。事先记录需要恢复的队列和设置。重置会清空打印机列表、已完成作业信息和预设。逐台重加并验证。

## 官方参考

- [Apple 在 Mac 上添加和管理打印机](https://support.apple.com/guide/mac-help/add-and-manage-printers-mh14004/mac)
- [Apple 解决 Mac 打印问题](https://support.apple.com/guide/mac-help/solve-printing-problems-on-mac-mh14002/mac)
- [Apple 更新打印机软件](https://support.apple.com/guide/mac-help/mchlp1077/mac)
- [Apple 重置打印系统](https://support.apple.com/guide/mac-help/mh14001/mac)
- [OpenPrinting lpadmin](https://openprinting.github.io/cups/doc/man-lpadmin.html)
- [OpenPrinting ipptool](https://openprinting.github.io/cups/doc/man-ipptool.html)
