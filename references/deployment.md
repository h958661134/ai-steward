# 主机探测与授权

首次部署或升级时，由助手在用户本机只读核对宿主版本、帮助、当前用户的配置提示与候选路径是否存在。只查元数据，不遍历无关目录，不读取真实会话、账号文件或令牌。用合成样本核对接口。将推荐来源、路径、筛选范围、留存方式、执行命令及无头权限与调度方案一次列出，逐项确认后才读数据、改配置和验证。未确认的来源留空，模型未核实保持 headless_verified=false。旧版 sessions、exports 字段仅作候选，不自动导入。

## 可选会话结束 hook

- 先查本机 dsh 或其他宿主是否有会话持久化完成后的事件，确认字段、调用方式和权限。回合停止信号不能证明会话已完成。没有确定事件则不配置，保留直接收尾和已授权的定时补扫。
- 根据本机能力展示实际配置位置、事件名、路径过滤、参数和回退步骤。调用接口为 `["Python绝对路径","-X","utf8","history.py绝对路径","--root","库绝对路径","单个已完成会话的绝对文件路径"]`。仅传解析后确属已批准目录的文件，拒绝越界、链接、无头内部任务。未结束轮次仍可由授权历史扫描提取为未决。宿主若不能保证这些条件，不启用。不得把示意数组当成宿主配置。
- 将该方案作为独立选项确认一次，由助手实施。读回配置，用合成会话验证完成事件只收一次，重复触发不新增，拒绝留存样本不入库，中断样本在历史扫描中作为未决处理。未通过则报告实际状态并按已确认方案撤回本次配置。

## 无头接入

command 初始为空数组。只使用本机已确认的命令参数数组，首项为启动器绝对路径。公开默认 provider 不保证是内网 GLM，模板本身也不提供权限隔离。由助手核对离线 GLM 5.3 目的地、禁外联、禁工具调用、日志和遥测策略，使用合成样本核对 stdin、stdout JSONL 及权限，再在个人 _config.json 把 headless_verified 设为 true。未核实时保持 false，语义任务留待重跑，不阻塞确定性整理。不得把真实会话发送给未核实 provider。

校验进程退出 0，首条 session 带 sessionId，末条 final 同 ID、reason.kind 为 completed、text 为纯 JSON 数组，错误、工具、超时和错位批次停止。内部请求带 AI_STEWARD_INTERNAL_V2 和环境标记，禁注册自身 hook。计划任务建议给 GLM 使用独立会话根并从扫描范围排除。

## 来源与解析边界

- dsh 候选为 DSH_HOME 下的 sessions 或用户主目录 .dsh/sessions，以实际版本、配置与授权为准。脚本不推断路径。自动按每会话最高数字代读取 session.vN.jsonl.zstd 或明文 JSONL，v0 省略 .vN。先尝试 Python 3.14+ 的 compression.zstd，再探测 PATH 的 zstd 命令。缺少时改用 ZIP/文本。不安装依赖，不拼代、不回退未知版本。
- Web ZIP 只读根层 session.vN.jsonl 或 session.jsonl，忽略附件和 subagents，不释放文件。原生与 ZIP 都逐行解码，坏行计数，保留截断前后的可用输入。先用合成会话核实映射，核对工具伪指令未进入正文，中断轮保留未决。

公开快照 bb6cdc3 中，[会话头与事件](https://github.com/deepseek-ai/deepseek-harness/blob/bb6cdc38265d7e445b9ae6e18ff025cc918a9b87/packages/core/session/src/types.ts#L92-L101)规定 createdAt 为 Unix 毫秒。[导出头](https://github.com/deepseek-ai/deepseek-harness/blob/bb6cdc38265d7e445b9ae6e18ff025cc918a9b87/packages/session-query/session-log-export/src/archive.ts#L110-L135)用 id。[可见消息](https://github.com/deepseek-ai/deepseek-harness/blob/bb6cdc38265d7e445b9ae6e18ff025cc918a9b87/packages/session-query/session-log-export/src/markdown.ts#L105-L126)只接受 surfaceOp=append、data.source.kind=user 的真人输入与最终助手可见文本。v4 分别取 data.content 和 data.message.content 的 text 块，时间按本机日期；带继承前缀的会话在 end-seed 后开始，输入按用户消息分段。aborted、error、缺结束事件和多次输入均保留。报错按脱敏规则处理后放在踩过的坑，未完成结论标未决、低置信度。合成样本只做离线验证。

**旧版扁平事件。** format 中 versions 留作历史版本记录，按已有映射识别可见输入。调研快照最新为 v4，低代未必同构，请用合成样本核对。version、id、cwd、date 对应头行版本、逻辑会话号、工作目录和 ISO 日期。seq、kind、origin、content、result、inherited、turn 为事件字段路径，可用点号逐层取值，如 payload.text、reason.kind。human 和 completed 为允许的来源与结束值数组。start、end、user、assistant 为事件名称。final 为空时仅取当前段最后一条可见 assistant/message；有明确布尔字段就填写其路径。文本必须是字符串，不支持的嵌套内容改走人工清理的文本导出。禁止为通过而放松来源、轮次与版本校验。

验收顺序：用同一 ID 的两轮合成会话测试原生与 Web ZIP，核对真人输入、最终答案、拒绝留存、终止轮、重复扫描、第二轮纠正和跨来源防重。若来源不符或压缩不可读，仅导入手动清理的 UTF-8 导出，不得关闭来源验证。

## ZCode 独立 CLI（本机格式待内网核实）

[官方存储说明](https://github.com/zai-org/ZCode/blob/main/NOTICE.md) 列出的独立 CLI 候选位置为 `~/.zcode/cli/db/db.sqlite`，桌面版和服务端位置依启动配置而异。[表结构参考](https://daiw.org/manual/zcode/session-store) 介绍 session、message 和 part。[官方迁移问答](https://zcode.z.ai/cn/docs/qa) 涉及其他设备文件，禁止整目录导入。无需账号或登录文件。

指定实际文件名，不传目录。仅使用本人授权、离线、已通过 SQLite 备份得到的一致副本。不要只复制正在写入的主库，也不要指向活动库。脚本以只读 immutable 模式读取副本，需有 session(id,directory,time_created,parent_id,revert)、message(id,session_id,time_created,data)、part(id,message_id,data)。先用合成会话核对毫秒时间、角色、文本块、完成标记、回退和子会话。仅提取顶层 user 与 assistant 的可见 text，排除工具、思考和合成块。缺完成、失败和回退的回合仅作未决。核实后才在个人配置设 zcode_verified 为 true，必要时改 zcode_completed。未核实时使用 text，保留相同的 zcode-会话号和段号以去重。
