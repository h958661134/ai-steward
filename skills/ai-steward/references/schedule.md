# 建议启用每日整理

内网部署时推荐同一用户每天 18:30 运行。先从技能目录初始化个人库。命令均为单行，不用改系统权限。只在用户同意启用后安装。

| 环境 | 一键安装 | 移除 |
|---|---|---|
| Windows 任务计划程序 | `python -X utf8 scripts/schedule.py install --system windows` | `python -X utf8 scripts/schedule.py remove --system windows` |
| Linux 用户 cron | `python3 -X utf8 scripts/schedule.py install --system cron` | `python3 -X utf8 scripts/schedule.py remove --system cron` |

省略 --system 自动选择平台。加 --preview 只显示，--at 20:15 更改本地时间。任务名带库路径摘要，重装更新同名任务。Windows 用当前登录用户，Linux 保留其他 crontab 行。电脑关机、未登录、cron 停用、路径过长与计划账户缺权限都会漏跑。迁移前先卸载旧任务。脚本固化 Python、整理脚本和库根绝对路径，计划环境中的 dsh、zstd 和网关环境变量需单独确认。

## 收尾和补扫

- 初次部署或升级时先读 `references/deployment.md`。无头、原生格式和可选会话事件需单独验收。
- **主路径**。SKILL.md 最后一步在交付前用当前模型生成经验卡并调用 memory.py archive，不依赖 hook 或 Zstd。
- **定时补扫**。计划执行 `python -X utf8 scripts/curate.py run`，读取 init 明确选择的 sources（兼容旧配置 sessions 与 exports）中从初始化起改动的会话，跳过明确拒绝的会话和已处理、已撤销的旧回合，追加完整回合才续扫。脚本重建索引、标过期、按类型去重聚类、更新风险和案例。GLM 仅提取漏记事实和起草语义合并，结果等下次会话一次确认。查看 _inbox/last-run.json、scan.json、merge-errors.json 与 待确认合并清单.md。退出非零代表有缺口；检查来源和路由后重跑，不影响已经成功的会话。不授权补扫时用 memory.py init ROOT --source none，仍可跑确定性整理。

## 从零或批量回填

默认从零开始。用户指定历史时可用 `python -X utf8 scripts/history.py` 全扫配置范围（忽略 since），或 `python -X utf8 scripts/history.py "授权目录" "导出.zip"`，也可对单个文件执行。加 --project 项目别名 可明确指定。使用独立私有来源目录，不能是库根、祖先或子目录。仅传包含允许整理的会话的目录。

- 未验证原生会话和 Web ZIP 时只用已授权、清理过的文本。
- UTF-8 TXT 或 Markdown 每文件一会话，先清走工具、思考和敏感内容。只认文件开头连续且不重复的元数据行。正文引用同名字段时先用空行隔开。推荐文件开头分三行写 `Session-ID: s01`、`Project: 星舟`、`Date: 2026-12-14`。缺失时依次回退到内容摘要、_global、文件修改日，修改日不代表实际工作日期，白盒前核实。纯文本段号即行号。备份导出时保留真实会话 ID 便于跨入口防重。
- 默认每批 4 个片段，每段最多 16000 字。缓存按会话与内容摘要保存在 _inbox/progress，成功片段立即落盘，单会话全部就绪后才归档。重跑跳过已完成前缀与分片。追加回合保留真实编号，已处理前缀发生变化时核对原始记录。无分隔的文本只算一轮，追加多轮时每轮另起“用户：”行。长文跨片的后续纠正需在使用前回查。scan.json 错误键为路径或任务摘要，不记录敏感原文。
