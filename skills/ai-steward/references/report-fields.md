# 使用报告字段（供 weekly-evidence 对接）

report.py 每次输出两个文件，默认在本地库 reports 目录：

- 使用报告-期间.md：人读版。“## AI 提效与推广（供 weekly-evidence 引用）”小节每行固定为“- 中文名（字段名）：值”，可直接摘抄。
- ai-steward-期间.jsonl：机读版，每行一个 JSON 对象。期间为 2026-12 这样的月份，或 2026-12-08_2026-12-14 这样的起止日期（周报用）。

## 每行都有的字段

| 字段 | 说明 |
|---|---|
| source | 固定为 ai-steward |
| schema | 当前为 1，字段有不兼容变化时加 1 |
| kind | summary、category、trend、skill_candidate 之一 |
| period、start、end | 期间标签和起止日期（含两端） |

## kind = summary（每个文件一行）

| 字段 | 说明 | 回答的问题 |
|---|---|---|
| questions | 期间归档的提问数 | 用了多少次 |
| avg_score_before、avg_score_after、score_gain | 标准化前、后平均完整度（0–100）及差值 | prompt 质量提升多少 |
| clarified_questions、clarify_rate、avg_clarify_rounds | 需要问询的提问数、占比（0–1）、这些提问平均问了几轮 | 原话缺信息有多普遍、问询负担多重 |
| template_reuse、reuse_rate、templates_total | 套用模板的次数、占比，期末模板总数 | 重复劳动省了多少、沉淀了多少 |
| digests | 长材料提炼次数 | 提炼能力用得多不多 |
| skill_candidates | 同类提问达阈值的组数 | 哪些值得做成 skill |

## 其他 kind

| kind | 字段 |
|---|---|
| category | category、count、share |
| trend | month（如 2026-12）、count、avg_score_before、avg_score_after；最多近 6 个月 |
| skill_candidate | candidate_id、name、category、count |

## weekly-evidence 建议用法

- 读 kind=summary 一行，写成一句：“本周用 AI 管家标准化提问 {questions} 次，prompt 完整度 {avg_score_before}→{avg_score_after}，套用模板 {template_reuse} 次。”
- 跨同事汇总时按 period 分组：计数字段直接相加；比例和平均字段按 questions 加权（avg_clarify_rounds 按 clarified_questions 加权），不能直接平均。
- 值为 null 表示期间没有数据，不当作 0。
- 节省工时不在本报告里：看 `scripts/skill_metrics.py summary`，需先在 config.json 填 baseline_minutes。
