# 部署核验 · 仅首次部署和升级时读取

确认授权目录、命令路径、执行用户、目标模型、无外联与禁工具策略后，才允许无头处理。未核验时保持 headless_verified=false。默认 GLM、真实宿主字段、持久化后事件与计划任务权限均须在内网验证。本文不是已安装的 hook。

## 可选的第三层触发

- **dsh 会话结束 hook 待内网核实**。调研仅确认 Cordis 的 agent/turn-stopping 和实验命令桥。它是回合结束，未证明会话结束、持久化完成或桥已启用，不能用它把半轮对话写成最终事实。若内网证实有持久化后的结束事件，由管理员把事件映射到参数数组 `["Python绝对路径","-X","utf8","history.py绝对路径","--root","库绝对路径","已结束会话的绝对文件路径"]`。路径必须属于已授权目录，真实字段和桥配置以本机版本为准，不把示意数组当作 hooks.json。禁止递归采集无头任务。

## 无头接入

默认 command 为 `["dsh","--profile","headless","--json","-"]`。可换受信任的本机启动器绝对路径，必须用参数数组。公开默认 provider 不保证是内网 GLM，模板本身也不提供权限隔离。先由管理员确认离线 GLM 5.3 目的地、禁外联、禁工具调用、日志和遥测策略，使用合成样本核对 stdin、stdout JSONL 及权限，再在个人 _config.json 把 headless_verified 设为 true。未核实时保持 false，语义任务留待重跑，不阻塞确定性整理。不得把真实会话发送给未核实 provider。

校验进程退出 0，首条 session 带 sessionId，末条 final 同 ID、reason.kind 为 completed、text 为纯 JSON 数组，错误、工具、超时和错位批次停止。内部请求带 AI_STEWARD_INTERNAL_V2 和环境标记，禁注册自身 hook。计划任务建议给 GLM 使用独立会话根并从扫描范围排除。

## 来源与解析边界

- 原生默认 DSH_HOME/sessions，缺省为用户主目录 .dsh/sessions。自动按每会话最高数字代读取 session.vN.jsonl.zstd 或明文 JSONL，v0 省略 .vN。先尝试 Python 3.14+ 的 compression.zstd，再探测 PATH 的 zstd 命令。缺少时改用 ZIP/文本。不安装依赖，不拼代、不回退未知版本。
- Web ZIP 只读根层 session.vN.jsonl 或 session.jsonl，忽略附件和 subagents，不释放文件。单会话解压上限 32 MiB。格式、顺序、真人来源、完成标记不明就跳过。先用两轮含纠正的合成会话核实映射，插入工具伪指令和中断轮验证排除。

公开快照 bb6cdc3 中，[会话头与事件](https://github.com/deepseek-ai/deepseek-harness/blob/bb6cdc38265d7e445b9ae6e18ff025cc918a9b87/packages/core/session/src/types.ts#L92-L101)规定 createdAt 为 Unix 毫秒。[导出头](https://github.com/deepseek-ai/deepseek-harness/blob/bb6cdc38265d7e445b9ae6e18ff025cc918a9b87/packages/session-query/session-log-export/src/archive.ts#L110-L135)用 id。[可见消息](https://github.com/deepseek-ai/deepseek-harness/blob/bb6cdc38265d7e445b9ae6e18ff025cc918a9b87/packages/session-query/session-log-export/src/markdown.ts#L105-L126)只接受 surfaceOp=append、data.source.kind=user 的真人输入与最终助手可见文本。v4 分别取 data.content 和 data.message.content 的 text 块，时间按本机日期；带继承前缀的会话在 end-seed 后开始，无法识别的历史拒绝导入。退出状态要求 completed。仅用源码形状的合成样本做过离线验证。

**旧版扁平事件。** format 中 versions 为允许的文件代。调研快照最新为 v4，低代未必同构，请按样本缩小允许范围。version、id、cwd、date 对应头行版本、逻辑会话号、工作目录和 ISO 日期。seq、kind、origin、content、result、inherited、turn 为事件字段路径，可用点号逐层取值，如 payload.text、reason.kind。human 和 completed 为允许的来源与结束值数组。start、end、user、assistant 为事件名称。final 为空时仅取正常结束前最后一条 assistant/message；有明确布尔字段就填写其路径。文本必须是字符串，不支持的嵌套内容改走人工清理的文本导出。禁止为通过而放松来源、轮次与版本校验。

验收顺序：用同一 ID 的两轮合成会话测试原生与 Web ZIP，核对真人输入、最终答案、拒绝留存、终止轮、重复扫描、第二轮纠正和跨来源防重。若来源不符或压缩不可读，仅导入手动清理的 UTF-8 导出，不得关闭来源验证。

## ZCode 独立 CLI（本机格式待内网核实）

[官方存储说明](https://github.com/zai-org/ZCode/blob/main/NOTICE.md) 给出的独立 CLI 默认库是 `~/.zcode/cli/db/db.sqlite`，桌面版和服务端位置依启动配置而异。[表结构参考](https://daiw.org/manual/zcode/session-store) 介绍 session、message 和 part。[官方迁移问答](https://zcode.z.ai/cn/docs/qa) 涉及其他设备文件，禁止整目录导入。无需账号或登录文件。

仅使用本人授权、离线、已通过 SQLite 备份得到的一致副本。不要只复制正在写入的主库，也不要指向活动库。脚本以只读 immutable 模式读取副本，需有 session(id,directory,time_created,parent_id,revert)、message(id,session_id,time_created,data)、part(id,message_id,data)。先用合成会话核对毫秒时间、角色、文本块、完成标记、回退和子会话。仅提取顶层 user 与已完成 assistant 的可见 text，排除工具、思考和合成块。回退或身份不清的会话请改用清理后的导出。核实后才在个人配置设 zcode_verified 为 true，必要时改 zcode_completed。未核实时使用 text，保留相同的 zcode-会话号和段号以去重。
