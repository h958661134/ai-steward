# AI 管家 v2.5.0

给鸿蒙研发人员的个人 AI 工作台，先问清任务，收尾自动记住已核实的做法，下次按代码仓找回经验、验证结果和待办。

## 目录

- 根目录的 `SKILL.md`、`scripts/` 和 `references/` 管理个人经验库、路由、历史导入、白盒自评与风险提醒。
- `subskills/steward-*/` 六个独立入口负责澄清、方案、排障、验证、交接和待办。
- `deps/skill-evolver/` 与 `deps/skill-factory/` 提供改进提案、回归和体检。
- `tests/` 是合成数据离线回归。仓库根运行 `python -X utf8 tests/run.py`，无需真实模型或账号。
- `docs/` 包含[一行反馈](docs/反馈格式.md)、[内网核实清单](docs/内网核实清单.md)和[开发交接](docs/给开发者的上下文.md)。

## 内网安装（Python 3.8+，标准库）

1. 将整个仓库克隆或拷贝到项目的 `.agents/skills/ai-steward/`，确保该目录下直接可见 `SKILL.md`。
2. 对助手说 **“初始化 AI 管家”**。助手会引导建库，探测本机调度、历史来源与会话结束 hook，给出具体方案。你一次确认要开的项目，助手负责配置和验证。

确认历史来源和内网 GLM 后，本轮就扫描。完成后打开个人库的 **总览.md**，先看跨仓库的通用经验，再按工程、任务和主题浏览手册。每页列出结论、复现条件、验证方法和来源。新增为零时看回执里的原因与下一步。中止、报错、截断与多轮输入均按段扫描，坏行单列计数。异常段降低置信度并标记未确认结论，脱敏报错写入踩过的坑。

覆盖安装前请保留外部个人库和配置指针。之后说 **“升级 AI 管家”**，助手会列出尚未完成的步骤、规模和预计耗时。日常启动自动检查，拒绝后同版不再主动提示。

旧库先用 `python -X utf8 scripts/steward.py upgrade --check --json` 查看升级清单。`upgrade --apply --json` 只执行有备份的本地脚本步骤，返回的模型步骤由对话接续。两个命令都可加 `--root` 指定库。

旧版 v2 库在已核实的内网无头环境中执行 `python -X utf8 scripts/handbook.py rebuild --root "个人库绝对路径"`，先在库内 _inbox/backups 备份，再用已有原始记录生成手册，不重读会话。原件移入 _原始记录，库内 Markdown 链接同步更新。外部旧路径可在 _原始记录/旧路径.md 查询。当前会话接力、断点与失败恢复见[历史与手册](references/handbook.md)。原记录接口仍可用于已有脚本。

### 让手册沿用自己的整理习惯

- 初次扫描后核对目录树和页数，在待确认清单确认分类。每次扫描都会报告通用页、工程页与失败组。解决失败原因后再运行 `python -X utf8 scripts/sources.py resume --root "个人库绝对路径"`，已完成的模型步骤可以复用。
- 只补旧会话中的通用经验用 `python -X utf8 scripts/sources.py rescan --general --root "个人库绝对路径"`。范围限当前已授权、已扫描且可核对的历史片段。同题纠正达到三次会生成待审提案。
- 手册接口版本为 2，待确认接口仍为 1。`python -X utf8 scripts/steward.py tree --root "个人库绝对路径" --json` 查看目录。`pages`、`page show` 查阅详情，`page` 和 `folder` 可移动、改名、标记、置顶或合并，`undo` 撤销上次操作。覆盖规则随库保存在 `_配置/分类.json`，合并在下一轮整理时重写并证伪。

从 v2.1 升级时保留技能目录外的个人库，让助手核对旧任务及授权路径，避免新旧任务并行。

默认无需注册子技能。宿主支持独立加载时，也可把 `subskills/` 下六个目录复制到与 ai-steward 同级的位置，保留仓库里的原件。

## 直接这样说

- “AI 管家，帮我把这个横屏闪退的任务说清楚。”
- “查相册仓上次闪退的根因和验证记录。”
- “排障下闪退和白屏分开，先给我看移动清单。”
- “把这两个目录合并，保留原始来源。”
- “按本季度已验收的结果给我写白盒，没证据的列待补。”

首次接入确认具体命令和范围。日常管理决定目录顺序和阈值、隐私与留存范围、白盒维度，审批拆并计划与自进化提案。任务有歧义时集中问一次，附推荐答案。归档、去重、重建索引和已授权的续扫自动完成。

推荐每天整理一次，无可用调度工具时可按[整理入口](references/schedule.md)手动运行。

## 桌面只读接口 v1

初始化后可运行以下命令。默认使用当前个人库，也可在子命令前加 `--root 目录`。手册与原记录分开读取，不更新索引、提醒或移动日志。返回值包含 version、api、ok，业务错误含 error 且退出码为 1。

```sh
python -B -X utf8 scripts/browse.py --json tree
python -B -X utf8 scripts/browse.py --json search --text 横屏 --project 相册 --task 排障 --sub 闪退
python -B -X utf8 scripts/browse.py --json detail --id EXP-demo
```

手册目录、检索、正文和来源使用以下命令。ready 为 false 表示尚未生成手册。目录 count 为页数，列表 count 为去重会话数，默认高频优先。仅允许读取所选手册页引用的原记录，按手册的 sources 返回值传入 record。

```sh
python -B -X utf8 scripts/browse.py --json book-tree
python -B -X utf8 scripts/browse.py --json book-search --text 重连 --task 排障
python -B -X utf8 scripts/browse.py --json book-detail --id KB-示例
python -B -X utf8 scripts/browse.py --json book-source --id KB-示例 --record EXP-示例
```

### 待确认接口 v1

`python -B -X utf8 scripts/review.py pending` 仅读取已有合并提案和目录计划。逐组核对完整原文、合并稿和目录变更。确认后用同一入口执行 `accept` 或 `reject`（整批合并），或 `apply`（目录计划），传入 `--batch` 与 `--library` 两个返回值。仅对当前库生效。STALE 表示必须重新核对，写入异常先查现场，不自动重试。

## 部署边界与第三方许可

内网 dsh 版本、无头 GLM 路由与权限、ZCode 表结构、压缩支持、结束事件及定时权限需在本机核实。[部署说明](references/deployment.md)列出核验方法。历史和个人库只在授权环境保存，切勿提交。

澄清、交接采用 mattpocock/skills 的 MIT 授权内容，方案、排障和验证采用 obra/superpowers 的 MIT 授权内容。待办改编自 anthropics/knowledge-work-plugins，遵循 Apache-2.0。各子目录保留原 LICENSE、NOTICE.md 与改动记录，主入口澄清页保留原声明。这些许可各自适用于对应上游内容。
