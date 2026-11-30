# content_brief — AI 产品上线前的合规节点

```yaml
brief_version: 2
content_job_id: AI-LEGAL-AIGC-ONBOARD-001
position_snapshot:
  source: skills/lawyer-ip-position/assets/position.example.yaml
  version: 2026-08-23
  audience: AI 创业公司法务 / 产品负责人（C 端生成式 AI 产品）
  stance: 公司方
audience: AI 创业公司法务 / 产品负责人（C 端生成式 AI 产品）
positioning: 生成式 AI 产品上线前合规
platform: xhs-card
main_task: 讲清“你的 AI 产品不只归一部规范管”——三部规范各管一段，上线前排哪些合规动作
suggested_angle: 从“以为只归生成式 AI 办法管”的误区切入，再从上线前一晚倒推判断顺序
must_avoid:
  - 不披露具体客户（某 AI 创业公司）名称与产品名
  - 不承诺审批结果与通过概率
  - 不把“做完算法备案”说成“就能上线”
  - 训练数据不得只说“合法就行”，须单独评估知识产权风险
source_materials:
  - material_id: M-001
    source: 生成式人工智能服务管理暂行办法（2023.8 施行）
    follow_strength: excerpt
    publicability: publish
    deidentification: not_needed
    freshness: 2026-08-11
  - material_id: M-002
    source: 互联网信息服务算法推荐管理规定（2022.3 施行）
    follow_strength: excerpt
    publicability: publish
    deidentification: not_needed
    freshness: 2026-08-11
  - material_id: M-003
    source: 互联网信息服务深度合成管理规定（2023.1 施行）
    follow_strength: excerpt
    publicability: publish
    deidentification: not_needed
    freshness: 2026-08-11
  - material_id: M-004
    source: 同类生成式 AI 服务公开通报案例（已脱敏）
    follow_strength: reference_only
    publicability: review
    deidentification: done
    freshness: 待逐例核验
  - material_id: M-005
    source: 客户 某 AI 创业公司产品咨询记录（已脱敏）
    follow_strength: excerpt
    publicability: redact
    deidentification: done
    freshness: 2026-08-11
material_gaps:
  - M-004 不作为公开稿事实依据；如需使用，先核验公开通报原文与类比边界。
  - M-005 仅用于律师内部审阅与情境校验，不进入任何对外稿。
publisher_profile:
  display_name: 示例律师
  professional_tag: 法律 AI · 企业合规
  share_scope: external
master_version: v1
status: needs_master_review
```

## 判断摘要

同一款 C 端生成式 AI 产品，可能同时落入《算法推荐规定》《深度合成规定》《生成式 AI 办法》三部规范，各管一段、监管递进（2022→2023.1→2023.8）。上线前不是“做完算法备案就行”，而要按服务定性逐部履责：算法备案、训练数据来源留痕与知识产权单独评估、内容审核与合成显著标识、上线前安全评估。

## 原文摘录（法源）

- M-001：《生成式人工智能服务管理暂行办法》第 4 条、第 7 条、第 17 条。
- M-002：《互联网信息服务算法推荐管理规定》第 24 条。
- M-003：《互联网信息服务深度合成管理规定》第 16 条、第 17 条。
- M-004 仅为待核验的公开通报线索，不进入公开稿事实链；M-005 仅供内部审阅。

## 风险提醒

- **脱敏**：客户称“某 AI 创业公司”，不出现真实企业名、产品名或对接监管细节。
- **法源时效**：M-001 至 M-003 按 2026-08-11 核验；引用时不得把征求意见稿或旧版当作现行依据。
- **表达边界**：只讲合规顺序与动作节点，不承诺审批结果。

> 本 brief 由 `lawyer-ip-planner` 一次性完成主题与素材判断；`lawyer-ip-draft` 先产母版，再等待律师填写 `律师复核记录.md`。
