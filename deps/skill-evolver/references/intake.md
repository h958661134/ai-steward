# 证据从哪里来

所有 JSONL 用 UTF-8，每行一个对象。收集前先在内网去掉姓名、账号、密钥、源码和敏感原文，保留能区分对错的最小情境。工作区会保存可读明文和技能副本。只接收获准材料，工具不负责自动脱敏。

| 来源 | 筛选 | source 与 ref |
|---|---|---|
| 默认目标 .skill-metrics 或 --metrics 指向的目录 | usage.jsonl 只取同名技能，accepted 为否、未采纳或返工，或 rework 为 true，或 status 为返工、未采纳 | usage 与 run_id。旧行缺编号用整行摘要，以待补清单为准 |
| 同一目录 eval.jsonl | 同名技能同 batch 和 case 只看最后一条，result 为不通过 | eval 与 batch/case |
| --feedback 指向显式反馈，见 templates/feedback.jsonl | 一条纠错对应一条记录。未列 skill 默认属于当前目标 | feedback 与稳定 ref。省略 ref 会按内容生成摘要 |
| --steward 指向管家归档，限目标 ai-steward | records.jsonl 的 choice 为放弃或满意度 1 至 2，events.jsonl 中最后一条 rate 覆盖初始值。检查 raw 和 prompt 是否已脱敏 | steward 与 id。仅作线索，需补期望及失败类型 |

工厂 v2 不存任务正文，accepted_count 少于 outputs 也不能推断哪件错。返工、实际输出和失败类型须由获准记录或用户提供。其他技能从管家收到的反馈，先确认归属并转成显式反馈。保留自己的记录，不回写来源。

- 第一次执行 collect 后先复制 pending.jsonl 到独立的 details.jsonl。填写 input、actual、expected 和 failure_type，保留 source 与 ref。按 templates/details.jsonl 操作。无输出时如实描述“执行异常，未生成文件”并附可核实原因，禁止编造答复。显式反馈中没有 expected 时会沿用 feedback 全句，仅在它明确写出正确行为时使用。
- 重跑 collect 须再次提供对应源文件，附 --details details.jsonl。pending.jsonl 每次仅展示当次缺项，不能拿它当持久补录表。cases.jsonl 按目标、来源和 ref 去重，编号以 F 开头。不要把同一次失败从多个入口重复导入。已收录的历史题不会因后来评分变化自动消失。误录先核实，保留旧工作区，在独立工作区用更正的数据重建。
- failure_type 是观察到的偏差，例如“隐含维度漏判”。根因由反思者另判。reject 可选，写明任何一条就足以否决的表现。rules 只写题目真实要求，禁止从候选倒推断言。没有硬规则就省略。
- 规则为大小写敏感的字面值。`{"equals":"不触发"}` 只适用于要求精确全文的输出，忽略首尾空白，直接定通过或失败。`{"must":["恢复"],"forbid":["自动通过"]}` 任一必需项缺失或禁项命中即失败，其余交语义判分。自由文本允许同义表达时不要用关键词规则。
- 原题从 evals/cases.md 顺序编号 E001 起。支持工厂三列表格（输入、期望要点、不合格表现，单元格竖线需转义）或每个标题下按顺序列出三项，支持多行。脚本层自测小节的命令整体算一题。非标准 Markdown 要人工对照数量和正文，解析不全禁止继续。E 编号仅用于本轮，不等同历史日志的 case。

## 反思材料太多或缺少上下文时

同类型超过八例，在 reflect 后加 --ids 和最多八个代表编号，未选案例仍会进入回归。需要模板或参考原文时加 --include 和目标内的相对路径。用 python -X utf8 scripts/cases.py T 预览原题，核对编号与正文。
