# 在内网用 GLM 5.3 手工验收

命令从被测技能根目录运行。首次用前用 Python 3.7 及以上版本执行 `python -X utf8 scripts/skill_metrics.py --help`。Linux 上若解释器名为 python3，替换命令首词即可。没有度量脚本的旧技能，可从工厂目录运行同一命令并在 eval 后加 --skill 被测名。

1. 锁定技能版本和模型。为本轮起唯一批次名，如 glm53-v1-r1。复制技能到独立测试区，确保不带历史 .skill-metrics。只用虚构材料，不装同名副本。将测试区作为工作区，使用测试副本的日志目录。业务统计不汇入测试日志。
2. 打开被测技能的 evals/cases.md，列出全部编号。每例启动一个空白会话，启用自动匹配，仅粘贴“输入”，不要给期望或指定技能名。涉及访谈时按用例提供信息。观察实际加载记录、生成文件和命令结果。负例须核对未加载。无法观察加载时标为待核，不计通过。
3. 逐项对照期望，全部满足且没有任何不合格表现才判通过。缺项、错触发或出现任一不合格表现判不通过。把证据写进测试区的 验收记录.md，每例一行。待核先不调用 eval。
4. 把下列示例换成真实编号和判定，每例执行一条。复测使用新批次。录错时在同批次同编号补录，最后一次生效。
5. 对照汇总和用例清单，确认无漏测、无错号、无待核且全部通过，才标记本轮通过。修改后完整重测。报告写明模型、版本和批次。仅有体检高分不能证明模型稳定。

| 批次 | 技能版本 | 模型 | 编号 | 观察结果或证据路径 | 判定 | 失败原因与复测计划 |
|---|---|---|---|---|---|---|
| 示例轮 | 示例版 | GLM 5.3 | T02 | 缺材料却生成成稿 | 不通过 | 补中止条件，下一轮重测 |

```text
python -X utf8 scripts/skill_metrics.py eval --batch glm53-v1-r1 --case T01 --result 通过
python -X utf8 scripts/skill_metrics.py eval --batch glm53-v1-r1 --case T02 --result 不通过
python -X utf8 scripts/skill_metrics.py eval-summary
```

人工评测写入 .skill-metrics/eval.jsonl，业务调用写入 .skill-metrics/usage.jsonl。两者独立。测试副本即使产生使用日志也不纳入业务汇总。

## 业务日志与重传

以下为虚构示例。测试时把 DIR 换成独立目录，使用 --no-user-id 避免创建用户配置。真实使用省略 --dir DIR 时写入本技能日志目录。

```text
python -X utf8 scripts/skill_metrics.py --dir "DIR" log --minutes 15 --outputs 3 --accepted-count 2 --skill-version 1.2.3 --baseline 90 --measured-minutes 75 --pair-ref PAIR-01 --no-user-id
python -X utf8 scripts/skill_metrics.py --dir "DIR" summary
```

- usage.jsonl 每行一次调用。schema_version 为 2，格式版本缺失按旧版 1 读，无须改写原件。skill_version 由 --skill-version 指定，填写实际业务技能版本，默认“未知”。eval.jsonl 沿用原格式。
- run_id 为随机 UUID4，随原始行保存。回传复制原始行，保留时间和编号。同目录重试可给原命令追加 --run-id 和原编号，重复不追加，内容冲突报错。summary 对同编号相同行只计一次。旧日志无编号时逐行计数，避免重复放入副本。
- 默认首次记录在用户主目录 .skill-metrics/anonymous-id 保存随机 UUID4，多个技能共用。--user-id 可单次指定匿名 UUID4，--no-user-id 不读写该配置且 user_id 为空。勿填姓名或工号。换设备或清空配置后会产生新编号，共用系统账户也会影响去重人数。
- accepted_count 可填 0 到 outputs 的整数，正数推导为采纳，0 推导为未采纳。与 --accepted 矛盾时报错。未采纳默认 0，单件采纳默认 1，多件采纳数量不明或未反馈留空。调用率只看已反馈调用，件数率只看件数可判定的产出。
- baseline 是整次人工估计分钟。实测须同时给出 measured_minutes（同规模纯人工计时）和 pair_ref（可回查的匿名凭证号），不写原文。采纳计人工用时减实际用时，弃用扣实际用时，未知反馈或采纳但缺人工用时不计。实测优先，两栏分开汇总，保留负数。示例计实测 1 小时，估算栏不再计入。
