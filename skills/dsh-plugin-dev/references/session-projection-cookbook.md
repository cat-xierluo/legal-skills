# 会话投影 Cookbook（0.2.0-rc.2 重核）

当前依据：匹配 0.2.0-rc.2 的源码与安装 dsh-session-projection/lib/index.js；2026-10-15 六项真实库合成消费者确认注册与释放语义。PR #11 与旧装载实验保留历史来源。投影消费已提交 Session 事件，不替代业务权威或覆盖所有查询需求。

## 服务接入

- `inject = ['sessionProjections']` → `SessionProjectionRegistry`（cordis Service，`super(ctx, "sessionProjections")`）。
- 方法面：`register(definition)` / `onChanged(listener)` / `stateOf(session, key)` / 快照一致性读取。

## register(definition) 契约（逐字段，两处是实测踩坑点）

| 字段 | 要求 | 踩坑 |
|---|---|---|
| `key` | 按业务命名空间稳定命名 | 同 key 同 stateVersion 共享一个定义并引用计数，不是替换；不同版本拒绝，最后一个注册者释放后移除 |
| **`stateVersion`** | **必填非负整数**（`Number.isSafeInteger` 无条件校验，缺失/负数直接 throw） | **缺省 → 装载即抛 "stateVersion must be a non-negative integer, got undefined"，插件不激活**（PR #11 审查阻塞①） |
| `stateSchema` | 满足 restore/materialize 消费接口的 schema | 优先参考官方 Zod 消费者；恒等 parse 不验证数据，不能作为完成证据 |
| `init(header, inheritedEventCount)` | 产初始 state | fork 继承语义的挂点 |
| `apply(state, event)` | fold 一条事件 | **返回同引用跳过后续变化计算**；新 state 还要使 wire 的原始 view 发生 Object.is 变化才通知 |
| `wire` | `{ viewSchema, view }`——**通知只走 wire 路径**（drive 实现里 `changed && wire !== void 0` 才 notify） | **不声明 wire 则 onChanged 永远收不到本单元的通知** |

## 通知机制

- `onChanged(listener)` → `listener(session, key, value, seq)`：session 是宿主 Session 实例（`.id` = `header.id`）、value 是 `wire.viewSchema.parse(wire.view(nextState))`、seq 是事件序号（observedSeq 水位）。
- 驱动顺序：按 `session/event` 日志顺序，带水位去重；同一 state 引用跳过。
- 订阅是 ctx.effect——随调用方 fiber 生命周期。

## 事件形状（易错点）

- **`turn/start` 的 `data.turn` 是数字**（dsh-agent-loop：`turn = phase.turn + 1`，从 1 起；invariant 种子 nextTurn:1）——**不是字符串**。守卫按 `typeof === 'string'` 写会让真实会话静默建不出任何东西（PR #11 审查阻塞②）。当前事件按 number 校验；确有旧来源时才显式兼容 string，并在生成业务键时规范化。
- `turn/end` 带 `data.turn` 与 `data.reason`（dsh-session repair.js）——fold 不依赖也按实际形状记录。
- 已知事件类型集：`KNOWN_SESSION_EVENT_TYPES`（dsh-session/lib/index.js:79）——turn/start、turn/end、step/*、tool/call、tool/result、approval/*、assistant/* 等；无关事件 fold 返回原引用即可零成本。

## 官方已有投影键（避免重复造）

`todos`（dsh-tool-todo，整表替换单 owner）、`subagentCatalog`/`subagent`/`subagentTiming`（dsh-subagent，谱系/状态/耗时）、`sessionStats`（dsh-session-stats，全日志口径统计）。自定义单元先确认没有官方等价物；`todos` 无 revision/人工验收语义——业务契约需自有单元重建（Pilot P09 结论）。

## 验证模式（三层）

1. **单元**：definition 直接测——init/apply 的 fold 语义（同引用断言）、schema parse、wire view。
2. **集成**：mock registry（register/onChanged/手动 emit）+ 真实服务与消费者串接——用**数字 turn 样本**（贴宿主真实形态）+ 非法值防御用例。
3. **宿主**：经真实 Loader 装配后核 Session 事件、投影与消费者结果，日志只是佐证。无模型合成 Session 路径、真实 turn 和 GUI 分别取证；只有依赖该能力的验证才需要模型/窗口。注册库消费者不代替持久重放或 Host 装配。

## 反例记录（实测）

- mock 测试全绿但宿主必炸：mock registry 收任意 definition，掩盖 stateVersion 必填——**mock 必须复刻宿主校验**（或在宿主核过一次再信 mock）。
- 字符串 turnId 测试全绿但真实会话零 link：样本形态必须贴实物（数字）。
