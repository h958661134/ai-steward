# AI 管家 v2.1

给鸿蒙研发人员的个人 AI 工作台，先问清任务，收尾自动记住已核实的做法，下次按代码仓找回经验、验证结果和待办。

## 目录

- `skills/ai-steward/` 管理个人经验库、路由、历史导入、白盒自评与风险提醒。
- `skills/steward-*/` 六个独立入口负责澄清、方案、排障、验证、交接和待办。
- `skills/skill-evolver/` 与 `skills/skill-factory/` 提供改进提案、回归和体检。
- `tests/` 是合成数据离线回归。仓库根运行 `python -X utf8 tests/run.py`，无需真实模型或账号。
- `docs/` 包含[一行反馈](docs/反馈格式.md)、[内网核实清单](docs/内网核实清单.md)和[开发交接](docs/给开发者的上下文.md)。

## 内网安装（Python 3.8+，标准库）

1. 将 `skills/` 下 9 个目录直接拷到项目的 `.agents/skills/`。进入 `.agents/skills/ai-steward/`，Linux 可将 python 换为 python3。
2. 说“AI 管家，初始化个人库”，推荐先从零开始。命令为 `python -X utf8 scripts/memory.py init "个人库绝对路径" --source none`。目录应为私有空目录。核实来源和离线模型后，可多选 dsh、ZCode、对话导出、文本，[按规则导入](skills/ai-steward/references/rules.md)。默认按代码仓 → 任务类型 → 子任务种类归档。
3. 在允许本机定时整理时先运行 `python -X utf8 scripts/schedule.py install --preview`，检查执行用户和路径，去掉 `--preview` 安装。默认每日 18:30，移除用 `python -X utf8 scripts/schedule.py remove`。未授权来源不会补扫。

## 直接这样说

- “AI 管家，帮我把这个横屏闪退的任务说清楚。”
- “查相册仓上次闪退的根因和验证记录。”
- “排障下闪退和白屏分开，先给我看移动清单。”
- “把这两个目录合并，保留原始来源。”
- “按本季度已验收的结果给我写白盒，没证据的列待补。”

管理上只需决定目录顺序和阈值、隐私与留存范围、白盒维度，审批拆并计划与自进化提案。任务有歧义时集中问一次，附推荐答案。归档、去重、重建索引和已授权的续扫自动完成。

## 部署边界与第三方许可

内网 dsh 版本、无头 GLM 路由与权限、ZCode 表结构、压缩支持、结束事件及定时权限需在本机核实。[部署说明](skills/ai-steward/references/deployment.md)列出核验方法。历史和个人库只在授权环境保存，切勿提交。

澄清、交接采用 mattpocock/skills 的 MIT 授权内容，方案、排障和验证采用 obra/superpowers 的 MIT 授权内容。待办改编自 anthropics/knowledge-work-plugins，遵循 Apache-2.0。各子目录保留原 LICENSE、NOTICE.md 与改动记录，主入口澄清页保留原声明。这些许可各自适用于对应上游内容。
