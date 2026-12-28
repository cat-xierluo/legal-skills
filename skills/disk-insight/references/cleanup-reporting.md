# 清理研判口径

## 读入

直接把 `disk_probe.py scan` 的结果传给 `cleanup_classifier.py --report`。也可传同一轮可信的监控报告，`measurements` 中每项给 `id` 和本地 `snapshot` 路径，建议绝对路径。汇总报告必须包含非空 `measurements` 和 `comparisons` 数组（无历史时为 `[]`），无效快照和格式错误会拒绝输出。`comparisons` 中仅采用 `status=COMPARABLE` 的 `top_growth`。容量字段可选，缺失时核对同卷实测。没有可比历史时 `growth_status=INSUFFICIENT_EVIDENCE`，不把空增量榜解释为零增长；可比历史的空排行标为 `COMPARABLE`。没有有效测量行时 `occupancy_status=INSUFFICIENT_EVIDENCE`，占用汇总为 null 而非零。

- `growth_ranking` 用于追查变化，`occupancy_ranking` 用于查看当前存量。已长期堆积的资料可能没有近期增长。
- [路径策略](cleanup_policy.json) 按顺序匹配。保护和待核规则先于通用缓存，未知对象默认保留。每项保留判断原因与恢复条件。
- `decision=candidate` 为可优先核实的可再生类别，`review` 先核用途和依赖，`keep` 保留。后两者都不进入 `reclaimable_occupancy_gib`。`review_occupancy_gib` 是 `keep_occupancy_gib` 的子集。三类都不构成操作授权。按 [清理流程](cleanup-workflow.md) 核对真实用途。

## 核数

- 同轮跨目标按路径去重，父子只计最深已测行。同一路径数值冲突时排除并复测。若所有已测末级行都冲突，父目录以 `no_consistent_leaf` 列入 `skipped`，保留原测量值供复查，不计入候选或解释为零。父目录直属文件可能未列出，另看 `large_files`，不要叠加。聚合目录内部可能仍含受保护材料。
- 分类只合计完整扫描中达到阈值的末级行。默认每行至少 0.2 GiB，每类列出前 15 项，`path_count` 是截取前数量。先看 `skipped` 和扫描错误，未覆盖、被截断、有挂载排除或缺失的范围不能当零。小文件汇聚、按时间筛选的日志、版本目录需定向检查。
- 路径去重不能消除跨根硬链接与 APFS 共享块，按 inode 去重也不能识别所有克隆。给出测量时点、同卷可用量、分组清单、排除理由与未核范围。未操作时释放量写待实测。
