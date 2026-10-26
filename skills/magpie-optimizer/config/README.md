# 配置样例与私有副本

本目录只公开可复用的样例和 schema。真实配置不要改这里；复制成 `*.local.*` 后填写，`config/.gitignore` 会排除这些本地副本。

| 样例 | 建议复制为 | 用途 | schema |
|---|---|---|---|
| `profile.example.json` | `profile.local.json` | 入口组、角色、硬边界与辅助调用 | `profile.schema.json` |
| `policy.example.json` | `policy.local.json` | 新建路由组的可执行计划输入 | `policy.schema.json` |
| `route-policy.example.json` | `route-policy.local.json` | 单入口嵌套角色组的设计草案 | `route-policy.schema.json` |
| `integration.example.json` | `integration.local.json` | 用户自选的接入记录模板；不是 Magpie 运行必需配置 | `integration.schema.json` |
| `inventory.example.json` | 一般无需复制 | 盘点脚本输出格式参考；真实快照写入 `state/` | `inventory.schema.json` |

## 推荐的起步顺序

先复制 `profile` 和 `route-policy`；后者只用只读检查器核结构：

```sh
cp config/profile.example.json config/profile.local.json
cp config/route-policy.example.json config/route-policy.local.json
python3 scripts/magpie_route_design.py validate \
  --design config/route-policy.local.json --strict
```

确认设计后再复制 `policy` 并生成可执行计划：

```sh
cp config/policy.example.json config/policy.local.json
# 按设计草案填写 policy.local.json
python3 scripts/magpie_route.py plan \
  --policy config/policy.local.json --output state/plan.json
```

`integration` 只在你想保存一份本机接入记录时复制，日常运行不依赖它：

```sh
cp config/integration.example.json config/integration.local.json
```

`inventory` 是盘点脚本的输出格式参考，不需要复制；真实快照由脚本写入 `state/`。

## 规则

- 示例文件只使用 `example/...`、`other-example/...`、`account-*`、`<port>` 等明显占位。
- `*.local.*`、`state/`、日志、回执和密钥类文件不入库；不要把真实账号、密钥、代理地址或具体模型 ID 写进 example、schema、reference 或提交信息。
- 新增公开配置必须提供 `*.example.*` 和对应 schema；新增私有配置直接使用 `*.local.*`，不需要逐名补 ignore 规则。
- `route-policy.local.json` 是设计层输入，只用于结构检查和讨论；不能直接喂给 `magpie_route.py plan`。可执行 policy 是 `policy.local.json`。
