# Magpie 跨设备同步设计

本文用于把一套 Magpie 设计同步到多台电脑，或排查已启用的 WebDAV、S3、GitHub 同步。目标是同步**逻辑配置**，不是复制一台电脑的完整数据目录。

先运行 `magpie --version`，并读取当前安装版的 `magpie webdav help`、`magpie s3 help`、`magpie github help` 与 `magpie backup --help`。命令字段、默认值、文件预算和恢复语义随版本变化；本文只给决策框架，不替代安装版帮助。

## 1. 先划数据域，不整目录复制

| 数据域 | 内容 | 跨设备建议 | 风险边界 |
|---|---|---|---|
| Providers / models | 供应商、模型目录、API key | 常规同步；key 只在密封同步或备份中携带 | API key 是可消费凭据，必须确认存储端与 passphrase 策略 |
| Settings / profiles / agents | 网关设置、模型 profile、各 Agent 指向 | 常规同步 | 地址、代理、自启和本机路径可能需要按设备覆盖 |
| Library | 指令、MCP、Skills、subagents | 常规同步，但要控制体积 | Skill 目录中的运行缓存、归档和本机 registry 可能被同步；`.gitignore` 不是 Magpie Library 的过滤合同 |
| Memory | Magpie Memory | 按隐私边界显式选择 | 可能携带长期工作偏好或业务线索 |
| Usage | 用量账与请求统计 | 可选同步，便于汇总观察 | 体积较大，可能含项目、会话和模型使用画像 |
| Sign-ins | 订阅与插件登录态 | 默认不同步 | 任何拿到密封文件与 passphrase 的人可能使用账号；同一账号在多设备续期可能互相踢下线 |

不要用通用文件同步工具直接同步 Magpie 的 config/cache 目录。这些目录通常混有锁文件、运行索引、本机身份、缓存、用量流水、凭据和登录态；两台活跃机器同时写入容易产生冲突或把一台机器的运行状态覆盖到另一台。

## 2. 选择承载方式

| 方式 | 适合场景 | 前置检查 |
|---|---|---|
| 内置 WebDAV | 已有可信私有 WebDAV 服务或 NAS | 所有设备可达、传输可信、路径可写、服务端认证独立于同步 passphrase |
| 内置 S3 | 已有私有对象存储、NAS 的 S3 兼容服务或云 bucket | endpoint、路径风格、权限、版本/保留策略和泄漏后果 |
| 内置 GitHub | 接受私有仓库承载加密配置，并需要历史版本 | 仓库必须私有；token 权限最小化；历史中旧密封文件仍会保留 |
| 一次性 backup/restore | 新机初始化、灾备或临时迁移 | 不是持续同步；restore 后仍需按设备补本机设置与登录 |

优先使用 Magpie 内置同步，而不是外层文件同步。选择后端时按顺序确认：

1. 存储端是否只为同步对象授予最小权限。
2. 传输是否可信；公网明文 HTTP 不应使用，私网/Overlay 网络也要确认实际加密与暴露面。
3. 每台电脑是否能解析并连到同一端点，且代理、VPN、本地网络权限和地址族不会拦截。
4. 服务端是否支持当前同步所需的读写方法；部分 WebDAV 服务根路径不可写或不允许客户端创建子目录，应使用明确的可写父路径。
5. 是否需要版本保留、历史回滚和误删恢复。

## 3. 信任与凭据

- 服务端登录凭据和同步 passphrase 是两件事。passphrase 用于密封同步内容，不得与 WebDAV/S3/GitHub 凭据相同。
- passphrase 丢失后，远端密封文件不可恢复。应保存在用户认可的密码管理器或其他离线受控备份中；不要写入公开示例、任务卡或聊天。
- 同步 API key 前确认远端文件加密、访问控制和 passphrase 强度。同步订阅登录态必须单独授权，并说明账号被复用和互相续期的影响。
- 远端只应保存密封同步对象。验证时确认对象存在即可，不把密封文件当明文配置检查。

## 4. 首次收敛顺序

1. **冻结 writer**：指定一台权威机器；其他机器在收敛前不做配置修改。
2. **本机留证**：每台机器先做各自可恢复的密封备份，并记录版本、启用的数据域和预期差异。
3. **统一版本**：所有机器使用可互通的 Magpie 版本；版本差异以安装版帮助和回读为准。
4. **权威端初始化**：在权威机器先用最小数据域启用后端；`on` 会立即完成一次初始同步。后续扩大数据域时先修改配置，再 preview，最后 `now`。命令示例：

   ```sh
   magpie webdav on https://dav.example/magpie-parent/ \
     user=<user> keys=no agents=no library=no
   magpie webdav set memory=<yes|no> usage=<yes|no> sign-ins=<yes|no>
   magpie webdav preview
   magpie webdav auto <minutes>
   magpie webdav now
   ```

   S3 与 GitHub 使用对应子命令；地址、bucket、prefix、repo 和凭据均使用实际环境的受控占位，不写入 Skill。
5. ** follower 接入**：其他电脑接入同一端点。首次同步时本地不同部分通常被服务端版本替换；必须保留 CLI 提示的本机备份位置，不要手工覆盖。
6. **确定写入策略**：
   - 权威机 + follower：follower 开启 follow，只接收服务端配置，适合多数“多机使用同一网关设计”的场景。
   - 双向同步：仅在确有多 writer 需求时使用，并约定变更窗口；不要在两台机器同时改同一数据域。
7. **按设备补差**：登录订阅账号、设置本机代理/自启/端口、处理体积超限 Skill，再执行一次同步和真实请求验证。

地址、账号、证书、路径或端口变化可能让已保存凭据失效。重新认证不改变同步 passphrase，也不应触发整目录覆盖。

## 5. 验收矩阵

| 断言 | 方法 | 通过口径 |
|---|---|---|
| 网关健康 | 每台机器运行 status/healthcheck | 运行的是预期版本和本机网关 |
| 同步状态 | 每台机器读取对应 sync 状态 | 最后一次成功时间明确；失败不被 `now` 的后续输出掩盖 |
| 数据域回读 | providers、groups、models、library 状态 | 只比较本次声明的数据域；不把本机-only 差异当失败 |
| 登录边界 | 检查 sign-ins 设置和账号列表 | `sign-ins=no` 时订阅 provider 缺登录是预期，不是同步失败 |
| 大文件边界 | 查看 Skill missing/left 提示 | 明确哪些文件只留在源机器，不误称完整 Skill 已同步 |
| 真实落点 | 通过同步后的具名组发起最小代表性请求 | 请求成功且 served/usage 落点可解释 |
| 回滚路径 | 记录 undo/restore/backup 位置 | 能说明恢复到哪台机器的哪个时点；不删除远端旧对象 |

验证输出不得展开 key、token、账号明文或密封文件内容。

### WebDAV 双栈与代理共存

1. 从 `magpie webdav` 分设备读取最近成功时间、失败阶段、跟随模式和实际拨号地址族。只记录脱敏结果，不贴原始配置。先确认 Tailscale 后端、目标选路及 Magpie 实际代理设置。若隧道关闭或目标误走其他接口，先恢复依赖，保留本地与远端数据。
2. IPv6 拨号超时时，必须查该 IPv6 目标的路由和服务监听。同期对照同一服务的 IPv4 和 IPv6，固定端口、路径、代理策略和超时。macOS 可分别用 `route -n get -inet`、`route -n get -inet6` 加目标地址。域名端点测试保留主机名和 TLS 校验。不要仅因 IPv4 一次成功就改保存的地址，换服务器或用户可能需要重新认证。
3. 逐层区分 TCP 连接、TLS、HTTP 和应用认证。未带凭据返回 401 只证明该路径收到 HTTP 响应。若另一次又超时，记录波动，先查端点和网络。Tailscale 中继可达、Drive 同步或另一台设备成功，均不能代替本机 WebDAV 验证。
4. 连接稳定后用 `magpie webdav preview` 检查双方预期变化。超时、冲突或方向不符就停在读阶段，不用 `on`、`now`、`restore` 或 `upload` 探活。已开自动同步时另核并发写入。获得同步授权且差异符合预期后，再在权威机执行 `magpie webdav now`，核最新成功记录、服务端对象以及跟随端收到的同一项非敏感变更。无新差异时只记录预览结果，不宣称验证过新数据传输。

## 6. 登录态、备份体积与上传语义

### 登录态不随同步走

`magpie webdav` 会显示 `sync carries settings, not sign-ins, unless sign-ins=yes`。默认情况下，订阅和插件登录态不随同步，所以另一台机器缺账号或额度卡时，先核对登录态，不要当成同步失败。

- `sign-ins=yes` 才会同步订阅与插件登录态；拿到服务端文件和 passphrase 的人可以使用这些账号。
- 同一账号在多台机器续期可能互相踢下线。订阅 OAuth（如 `claude`、`codex`）建议用 `sign-ins-except=claude,codex` 排除。
- 每次续期都会变的插件 token 不会被直接复制，需要 `sign-ins-park=yes` 存在服务端，由目标机 `magpie webdav take <computer>` 接管；原机下次同步时放手。
- 不需要同步登录态时，在目标机单独登录（如 `magpie plugin login <provider>`），不要手工复制 token 或凭据文件。

### 备份体积、DERP 中继与 upload 语义

同步持续失败时常见 `the server sent and took nothing for 1m0s (GET)`、`dial tcp ... i/o timeout` 或 `unexpected EOF`。先量链路，不要先改地址或凭据：

1. `tailscale status --json` 中目标 peer 的 `CurAddr` 为空、只有 `Relay`，`tailscale ping` 显示 `via DERP(...)`，说明在走中继。`netcheck` 的 `MappingVariesByDestIP: true` 且 `PortMapping` 为空，常见于对称 NAT、没有 UPnP/NAT-PMP。
2. 经 DERP 的单流吞吐可能只有几 KB/s；同局域网设备可达 MB/s。同一网络里的小请求、长连接增量同步正常，不代表能搬大文件。
3. Magpie 的 WebDAV 同步约 60 秒收不到数据就放弃；10MB 级的备份在慢链路上永远下不完。
4. 修复方向：恢复直连（路由器 UPnP/NAT-PMP，或放行 UDP 41641/3478）；临时把同步对象压小。

**密封格式**：备份是 JSON 信封，字段为 `format`（`magpie-backup`）、`version`、`kdf`（`pbkdf2-sha256`）、`iterations`、`salt`、`nonce`、`data`（base64）。实际为 AES-256-GCM：key 由 PBKDF2-HMAC-SHA256(passphrase, salt, iterations, 32 字节) 派生，nonce 12 字节，**AAD 为 `format/version/kdf/iterations/saltHex`**（salt 先 base64 解码再转小写 hex）。缺 AAD 会得到 `InvalidTag`，不是 passphrase 错。

**体积构成**：解密后的 bundle 顶层包含 providers、groups、settings、agents、library 等。常见大头是 `library.skills`（可占九成以上），providers/settings/groups 只有几十 KB。若 library 由 git 等其他方式管理，可固定 `library=no`，各机不同步该部分。

**压小与上传顺序**（改服务端前先留 0600 副本，并确认哪台是权威机）：

1. 权威机临时把 `~/.config/magpie/sync-server.magpie-backup` 挪开。`magpie webdav upload` 对未同步的 part（如 `library=no`）会从 `sync-state.json` 的 `sum` 对应缓存补回服务端旧内容——不挪缓存会原样把旧 library 传回去，体积几乎不变。
2. 清空服务端对象（0 字节），因为 `upload` 拒绝覆盖能被当前 passphrase 打开的合法备份。
3. 在权威机执行 `magpie webdav upload`（WebDAV 密码与 passphrase 从 stdin 依次给），再用 `PROPFIND` 核服务端对象大小、用 `magpie webdav` 核状态。
4. 其他设备执行 `magpie webdav now` 拉取。三方合并里「服务端变过的 part」会覆盖本机（本机改动留副本），所以不能先让 follower 上传旧配置；要从权威机上传。

**命令语义**：`magpie webdav restore` 是把服务端拉回本机（不是推上去）；`undo` 撤回 restore；`undo-sync` 只在本机回退上次同步带入的内容；`upload` 才是把本机整份 setup 推上服务端。

## 7. 常见故障分层

| 症状 | 优先检查 | 处置边界 |
|---|---|---|
| 已携带预期凭据仍返回 HTTP 401/403 | 服务端用户、权限、应用密码、bucket policy、repo token | 换最小凭据；不要把密码放进命令历史 |
| HTTP 404/405 | 后端地址、父路径、写方法、目录创建权限 | 改用明确的可写父路径或预先创建容器；不要强行覆盖远端 |
| 超时/no route | DNS、代理/TUN 排除、VPN 路由、地址族、防火墙 | 用同一端点做只读连通性对照；不因一次超时改全局路由 |
| 同时开启代理与 Tailscale | [按拨号地址族和应用分层核对](#webdav-双栈与代理共存) | 不把关闭隧道、重建代理缓存或切换地址当作默认修复 |
| 证书失败 | 证书链、主机名、私有 CA、时间 | 优先修受信证书；不为完成同步禁用校验 |
| Skill 提示过大/missing | Skill 目录中的归档、缓存、生成物和二进制 | 把运行产物移出 Skill、改用远端 source，或整 Skill `off-here`；不要假设 `.gitignore` 会生效 |
| 首次同步差异异常 | 权威机是否唯一 writer、follower 是否误开双向 | 停止写入，使用 CLI 的 undo/备份；不手工拼回 config 目录 |
| 远端空/疑似损坏 | 是否新端点、权限误判、历史对象或恢复命令 | 先保留现场和远端对象；只有在确认替换目标并留备份后才 restore/upload |
| passphrase 无效 | 是否误用服务端密码、大小写/输入法、密钥管理器版本 | 无法恢复旧文件；从权威机重新建立新密封版本 |
| 另一台缺账号或登录态 | `sign-ins` 是否为 no；`magpie webdav` 的提示列表 | 不把缺登录态当同步失败；在目标机单独登录，或经授权启用 sign-ins |
| 同步大文件反复超时（60 秒无数据） | 是否走 DERP 中继、实际吞吐、备份体积 | 先修直连或按 §6 压小对象；不要只做 TCP 或 401 探测 |

## 8. 维护约定

- 公开文档只保留抽象方案和占位命令；主机名、内网地址、账号、bucket、repo、真实 passphrase 与本地路径属于本机私有记录。
- 每次扩大同步域都是配置变更：先 preview、再授权、再执行，并记录各机器回读。
- 版本升级后重新核对 help、预算、follow/undo 语义和 Library 文件过滤行为，再处理历史 `missing/left` 项。
- 新增机器按 follower 收敛，不把新机器的空配置或本机实验配置推成权威版本。
