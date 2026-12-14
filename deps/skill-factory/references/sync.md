# 同步各技能的度量脚本

在工厂根目录执行。把 PARENT 换成技能父目录。先看全量清单，核对范围，再升级获准的副本。以下示例只更新两个技能。

```text
python -X utf8 scripts/sync_metrics.py "PARENT"
python -X utf8 scripts/sync_metrics.py "PARENT" --only requirement-to-cases --only weekly-evidence --apply
python -X utf8 scripts/sync_metrics.py "PARENT"
```

- 递归查找 scripts/skill_metrics.py，含父目录下的工厂标准件及测试、备份副本。未安装的技能不会出现在清单里，也不会自动创建文件。跳过链接目录和 Windows 联接，不执行目标脚本。
- --only 按技能相对目录精确匹配，嵌套用 /，可重复。指定项有缺失时停止。省略 --only 并加 --apply 会更新扫描范围内全部落后副本。
- 一致表示与标准发布版匹配。落后表示完整匹配已登记旧版，包括未带版本头的初版。被本地改过包含哈希不符、未登记版本和链接文件，均保留，需人工核对。只比较内容，不依赖修改日期。
- --apply 报告按写入前状态分组。写入前重读原件，逐个替换并复查。中途报错可能已有部分文件更新，重新只读扫描。工具不会修改业务日志、配置或说明文档。

## 维护发布登记

每次改脚本都更新 METRICS_VERSION。计算 SHA-256 前将 CRLF 统一为 LF，把 CONTENT_SHA256 引号内的值替换为 64 个字符 0，保留其余字节。将小写十六进制摘要填回脚本，并在 sync_metrics.py 的 RELEASES 末尾追加版本和相同摘要，保留历史条目。无标记初版按统一换行后的完整内容计算。工厂自身校验失败时会停止同步。哈希用来识别差异，发布来源仍需人工确认。
