# 发布与恢复

- 工作区 W 只服务一个目标绝对路径，不放入技能包。保存 W 的完整离线备份，包括 runs、history.jsonl、CHANGELOG.md、案例库和绑定文件。禁用并行写入。W 与目标均须可信、无链接，不放无关或敏感文件。快照忽略 .git、.skill-metrics、__pycache__。
- 只支持改 SKILL.md 或 references、templates 下已有的 UTF-8 文档、数据模板（md、txt、json、csv、tsv、yaml、yml），路径组件用文字、数字、下划线、短横，文件名可含点。禁止改脚本、评测、版本号、文件名或新增文件。拒绝链接、重复锚点、重叠编辑。每轮增删合计最多 40 行，含版本变更，净增不超过 8192 字节。人工审阅须同时检查模板含义、可执行指令、泄密和越权，静态检查不能识别全部风险。
- proposal.json 是编辑源，patch.diff 是由脚本生成的统一 diff。stage 即在副本预置新版本，确保评测与将发布的文件相同。skill_version 为整数或点分数字，末位加一。缺字段时从主文件唯一的 --skill-version 数字读取，仍缺按 0 处理，在文件头 metadata 下新增 skill_version。主文件对应的数值参数同步更新。若目标度量脚本支持该参数，标准行内 log 命令缺少参数时一并补上。版本格式不支持时停交维护者处理。
- 人工明确批准后，merge 从原文和结构化编辑重新生成候选，复验哈希、完整题集、判分、lint、报告和确认码。确认码只绑定结果，没有身份认证能力。实际发布权限由人和本机文件权限控制。若有外部修改，先保留旧 W 核查差异。确认接受外部基线后，用新工作区重新导入经核实的案例，重跑全套测试，不删除旧链。
- rollback 撤销最近一次未撤销合入，核对完整现场和旧副本摘要后恢复受控文档及原版本。重复命令可继续向前回退。合入和撤销均追加历史事件，记录批次、版本、案例、父摘要与前后快照摘要，回滚不会覆盖已发布的批次。保留工作区，不要重复提交同一批。
- 写入使用单文件原子替换，普通异常会尝试还原。跨文件不保证断电原子性。若 .lock 或 pending-transaction.json 残留，确认无进程运行，备份现场，按事件的 run、before、after 对照该批 base 和 candidate、history.jsonl 及 CHANGELOG.md。已完整提交时保留提交后现场，未提交时由维护者按写前副本恢复所涉文档和日志。核实一致后再移走残留状态，禁止强制覆盖未知改动。摘要可检出意外漂移，无法防止有权限者同时篡改证据和摘要。

## 真实使用的度量

在本技能根目录执行 `python -X utf8 scripts/skill_metrics.py log --minutes M --outputs N --accepted A --skill-version 1`。M 含核对与返工，未知时交付补录命令。N 为实际交付报告或建议数，A 为是、否、未知。门禁通过不等于已采纳。隐私要求可加 --no-user-id。用 `python -X utf8 scripts/skill_metrics.py summary` 核对本技能 .skill-metrics。演示和评测不记业务账。
