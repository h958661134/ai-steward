# $title

**痛点**　$pain。

| 过去 | 使用后 |
|---|---|
| 手工组织材料并逐项找遗漏 | 提供$input，得到带来源的$output |
| 靠记忆检查 | 固定核对：$check |

**怎么用**　将整个 $name 目录放入助手的技能目录并加载。试说“$trigger。$example。”，核对结果后反馈是否采纳。$exclude 时不触发。

**提效怎么算**　在技能目录执行 `python -X utf8 scripts/skill_metrics.py summary`。采纳率为采纳次数除以已反馈次数。已采纳用整次人工基线减含复核的实际分钟，未采纳扣实际分钟，合计除以 60。未知采纳或已采纳缺基线不估工时。先按 references/evaluation.md 试跑，再收集真实数据。
