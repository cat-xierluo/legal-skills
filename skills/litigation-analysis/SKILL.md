---
name: litigation-analysis
homepage: https://github.com/cat-xierluo/legal-skills
author: 杨卫薪律师（微信ywxlaw）
version: "1.6.0"
license: CC-BY-NC
disable-model-invocation: true
description: litigation-analysis 旧调用名的迁移提示。仅在用户显式调用或已有配置引用旧名时使用，转至 judgment-analysis（判决书深度分析）。普通判决分析直接选择新入口；本入口不维护独立分析流程。
---

# 旧调用名迁移提示

正式入口已更名为 **`judgment-analysis`（判决书深度分析）**。使用 [新入口](../judgment-analysis/SKILL.md)；新入口围绕一份判决解读事实认定、裁判理由与主文。

1. 保留用户的目标判决、关注问题、立场和读者上下文；不要为迁移额外索要卷宗。
2. 当前环境已安装新 Skill 时，读取并按其指令完成任务；只在实际读取或调用后说明已转入新入口。
3. 只有旧 Skill 或已发布旧包时，说明需要安装新 Skill 或更新完整套件，保留原任务输入；不要从历史变更记录重建旧流程，不伪称已经完成分析。
4. 综合案件评估使用 `legal-case-analysis`；纯法律检索使用当前可用检索 Skill。

本入口仅帮助旧配置和已有用户找到新名称。分析流程、模板和参考的唯一维护源是 `judgment-analysis`。
