# 执行适配器

命令前缀均为 `python -X utf8 scripts/evolve.py --skill T --work W`。同一批的基线、候选、输入、判据和模型配置应固定。每轮独立绑定目标、批次名和随机标识，不能复用上轮回填、判分或确认码。旧版未发布的批次需重新反思和复测。一次只跑一个批次，保留模型名、参数、批次、时间、观察材料和证据出处。一个会话只执行一个版本的一题，保持两个版本的条件一致。

## 反复跑两版时用 dsh 预设

**待内网核实**：headless 的 GLM 5.3 路由、遥测与离线策略、项目技能发现、JSONL 事件字段及权限策略。先用合成材料确认路由只走获准内网，排除用户目录的同名技能。不要把交互界面选中的模型当作 headless 路由凭证。未核实走人工模式。

```text
python -X utf8 scripts/evolve.py --skill T --work W run r1 --mode command --command dsh
```

- 每题每版新建临时项目，仅在 .agents/skills/目标名 下放该版副本。去掉副本中的 evals/cases.md 和 evals/expected.json，保留样例。临时项目根是进程工作目录。先核查技能及测试输入是否可信，临时目录不提供权限隔离。涉及外部工程或需留存产物时走人工清单。
- 预设执行 `dsh --profile headless --approval-policy never --json -`。never 拒绝需要人批准的动作。标准输入只传原题，不强制点名技能，保留负例的自动匹配行为。不复用会话。退出码须为零，JSONL 末条 type=final、reason.kind=completed、text 非空，取 final.text 作为 actual。字段待内网核实。首尾会话不一致、工具调用异常（含预期失败）、超时（540 秒）或格式异常时整批不判分，转人工核验。
- 此预设仅执行 run。反思和语义复核仍按主文档执行。最终文字不能证明加载成功或脚本执行结果。需要加载证据却无法观察时停止放行，改用人工核验。若启动入口不同，复制 templates/dsh.json，仅改 argv 的程序路径和获准参数，改用 --command 文件路径。若事件结构不同，用下方通用适配器转换。

## 人工模式

1. 后接 `run r1 --mode manual` 导出 checklist.json，按 id 和 input 分派。R/base/目标名 与 R/candidate/目标名 逐次复制到两个干净的临时区，每轮只允许自动匹配其中一版。不要向执行者揭示期望和失败记录。需附件的题按原题准备同样文件，不带评测答案、历史结果、业务日志或其他同名技能。
2. 复制 R/blank.json 为 filled.json，保留 batch 和全部编号，逐题在 base 和 candidate 填实际输出字符串，附可观察的加载记录、文件和检查结果。以下仅示意一题，不可只填通过与否。
   `{"batch":"保留原值","outputs":{"E001":{"base":"原版回答与观察","candidate":"候选回答与观察"}}}`
3. 后接 `run r1 --mode manual --outputs filled.json` 导入。漏题、空值、重复 JSON 键和错误批次拒收。失败中断后如已写 outputs.json 就换新批次复测，不手改已测输出。

## 历史回放

后接 `run r1 --mode replay --outputs history.json`。结构同 filled.json。两版输出必须分别来自对应快照与题目。用相同文件回放可复核判分，不能借旧版单份输出推导候选表现。脚本校验批次绑定，但不能鉴定原始来源。模拟材料只做机制演示。无对应历史时转人工实跑。

## 其他助手或自定义命令

仅用已审查的内网离线命令。命令配置文件是一个 UTF-8 JSON 参数数组，例如 `["python","-X","utf8","bridge.py","--task","{task}"]`。示例中的桥接程序由内网环境提供，不假设特定助手有非交互功能。使用绝对路径，勿填外发命令或令牌。无 shell 拼接。每次启动读取标准输入上的一个 UTF-8 JSON 对象，标准输出只能是一个 JSON 对象，诊断写 stderr。单次超时 600 秒，非零退出立即停。命令继承本机权限和环境，临时目录不能提供安全隔离，仅可信目标和适配器可用。

| 入口与 task | 输入 | 适配器输出 |
|---|---|---|
| `reflect r1 --kind 隐含维度漏判 --command reflect.json`，reflect | reflection.json 全文，含 instruction、skill_text、files、failures 和可选 context | 按 reflect.md 返回反思对象，脚本落盘 proposal.json |
| `run r1 --mode command --command run.json --judge judge-cmd.json`，run | task、skill（本题临时副本绝对路径）、input。命令参数也可用 {skill}。逐题逐版新建临时目录 | `{"actual":"答复、加载和产物观察"}`。桥接应自动匹配，禁止查看评测答案，临时文件会清理，必须返回必要证据 |
| 三种导入模式均可附 --judge，judge | task、instruction、input、expected、reject、actual，不提供版本名 | `{"pass":true,"evidence":"引用具体观察并说明满足哪些条件"}`。失败填 false，不能验证填 null |

## 语义复核

先按 intake.md 的规则判。未决题按判据和实际输出去重，judge.json 的键是绑定批次、输入、判据及输出的摘要，相同观察只判一次。未配 --judge 时在独立 GLM 会话分批读取每个对象，遵循 instruction，用原键回填 grades.json。勿将反思结论、版本和补丁透露给裁判。不得替换规则结论。每个 pass 必须为真实布尔值，附非空 evidence。证据缺失、null 或不同裁判意见未消解，停止发布。模型提出的命令不得自动执行。

回填后运行 gate。核对 gate.json 的逐题方法、结果和证据，关注旧版失败仍失败、新题从未复现和两版答案相同的情况。重复测量另建批次并保留全部结果。
