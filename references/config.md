# v2 配置

首次运行 `python -X utf8 scripts/memory.py init "ROOT"`，ROOT 为个人空目录或已有的 v2 库。指针写在 AI_STEWARD_HOME（缺省为用户主目录 .ai-steward）的 experience.json。重新连接不覆盖已存设置。v2 命令可在子命令前加 --root 指定已有库。每个系统账号单独配置。个人目录、授权、个人规则和库均放在技能目录外。升级只替换技能文件，保留外部指针和整个个人库。旧版若曾直接在技能目录中写过 .skill-metrics 或自定义规则，覆盖前先另存并核对，在 metrics 或 taxonomy_path 指回外部副本。独立度量脚本默认写入用户主目录 .skill-metrics/技能名，主流程显式写入个人库的 .skill-metrics。整个库和指针仅允许本人修改，尤其保护无头命令配置。不要从聊天、导出或项目仓库复制可执行配置。

| ROOT/_config.json 键 | 用法 |
|---|---|
| aliases | 项目绝对目录或原名映射到唯一短名，如 `{"Apollo":"星舟"}`，绝对路径优先。不同仓库同名时分别映射 |
| top_k、stale_days、threshold | 召回条数 5（1 至 50）、自动复用资料过期 180 天、每个技能未处理反馈 3 条出提案 |
| redact_rules | 初始化时从个人 v1 设置复制，其后独立。按 privacy.md 补规则 |
| layout、min_items | repo-first 或 task-first。默认收拢少于 2 条的自动分类子目录，改完运行 memory.py index |
| sources | 仅用 init --source 设置。只使用用户确认的显式绝对路径，空列表禁用扫描 |
| zcode_verified、zcode_completed | 缺省 false 与 ["stop","end_turn"]。确认本机字段和结束标志后才启用 |
| since | 普通补扫的起始本地时间。旧 sessions、exports 只作候选，由助手探测并一次确认后重新选择 |
| headless_verified、command | 初始为 false 和空数组，核实并确认后写入无头命令参数数组。只在内网核实后启用，见 schedule.md |
| chunk_chars、batch_size | 单片字数和每批片数，乘积不超过 96000 |
| metrics | 额外个人 usage.jsonl 文件绝对路径数组。ROOT/.skill-metrics 自动读取 |
| format | 原生格式适配。版本和内层字段待内网核实，按下段设置 |

宿主格式、无头权限和升级检查见 `references/deployment.md`。未经验证不改默认映射。

## v1 兼容工具配置

本地库目录：环境变量 AI_STEWARD_HOME 优先，否则为用户主目录下的 .ai-steward；v1 工具还可用 --home 参数。
`python -X utf8 scripts/steward.py init` 在本地库生成 config.json（已存在不覆盖），只包含下面这几项；没写的项用默认值。`steward.py config` 打印全部生效值。

| 键 | 默认 | 什么时候改 |
|---|---|---|
| maintain_every_n | 20 | 觉得“整理一下”的提醒太频繁或太少 |
| maintain_every_days | 7 | 同上，按天数 |
| skill_candidate_n | 5 | 觉得“值得做成 skill”的提示太早或太晚 |
| redact_rules | 见 `references/privacy.md` | 内网补充工号格式、内网域名、项目代号 |
| baseline_minutes | null | 想算节省工时：填不用本工具时手写一条完整 prompt 的分钟数 |
| metrics_dir | 空（个人本地库下 .skill-metrics） | 技能目录只读，或要把用时记录集中存放 |

其余参数（及格线 70、快速问询 2 轮、深度问询 5 轮、提炼门槛 500 字、聚类阈值 0.35、推荐阈值 0.3、长期未用 60 天）已按自测调好，一般不需要动；确有需要时在 config.json 里加同名键覆盖，键名用 `steward.py config` 查。
