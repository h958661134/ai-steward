# 维护者分支

任务单记录模式、路径、授权目标、版本或批次和时间。按下列分支执行，回主文件交付。只读扫描不运行被检脚本。

## 人工评测、汇总或同步度量脚本

- 输入：任务单中的目标、版本或日志目录 DIR。
- 动作：人工评测时，读 `references/evaluation.md` 和目标用例，工厂自身用 `evals/cases.md`。无法运行内网 GLM 时交付测试清单并注明未测。汇总执行 `python -X utf8 scripts/skill_metrics.py --dir "DIR" summary`，评测汇总把 summary 换为 eval-summary。只读汇总及报错定位的行。
- 动作：同步先读 `references/sync.md`，执行 `python -X utf8 scripts/sync_metrics.py "PARENT"`。默认只读。用户明确要求升级时逐个传 --only 指定相对目录再加 --apply，禁止省略范围，完成后再只读扫描一次。
- 产出：验收记录、汇总表或同步前后分类清单。模拟数据只写入单独测试目录，标为演示。
- 完成判据：评测核对批次和漏测，未测不报通过。汇总核对日志口径。同步核对指定副本的版本与哈希，本地改动只报告。


同步失败立即重新预览并列出已变更项。真实计量有可靠依据才补 --skill-version、--accepted-count、--baseline，实测基线与 --pair-ref 配套。匿名策略见 evaluation.md。
