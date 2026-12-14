# 提炼和提示词兼容流程

命令均在技能目录执行。WORK 是本次独立目录。保留 v1 的核验、分类和模板检索，不把历史问询轮数带入本次任务。

## 材料提炼

运行 `python -X utf8 scripts/digest.py prep "WORK"`，指定文件加 --file "FILE"。读 材料-编号.md 和 实体.md，按 `templates/key-card.md` 写 关键信息卡.md。保留五节，每条单独一行，以“- ”开头，以〔P5〕等段号结尾，空节写“- 无”。数字、单位、责任人照抄，核对主体、否定、定稿、首败和终态。执行 `python -X utf8 scripts/digest.py verify "WORK"`，NEXT=FIX 时对原段修正，至多两次。不能靠删事实过关。卡片改动重新 verify，材料改动从 prep 重来。仅提炼不搜旧模板，交付核对过的卡片或标明无法核实的缺口。

## 标准 prompt

1. 先查 v2，再按 `references/slots.md` 填 WORK 下的 槽位.md。若未拒绝模板，可用 `python -X utf8 scripts/recommend.py search "WORK"` 查 v1 模板，NEXT=RECOMMEND 且无冲突时运行 `python -X utf8 scripts/recommend.py use "WORK" 模板号`，只复用格式并替换所有变量。本次原话与限制优先。未知写“无”，推断标【推断】，歧义另列，已核卡片写“关键信息卡（附后）”。
2. 执行 `python -X utf8 scripts/score_prompt.py check "WORK"`。NEXT=GRILL 时把路由缺项折入对应槽位。按 `references/grill-me.md` 写 问询.md，每个待问槽位一行 Q1｜槽位｜问题｜推荐答案。运行 `python -X utf8 scripts/score_prompt.py ask "WORK"`。收到回复才运行 `python -X utf8 scripts/score_prompt.py answer "WORK" --reply "回复原文"`。题号错位只修格式，空答不代答。路由和槽位共用一轮，不再问第二遍。
3. STOP_USER 或 STOP_CAP 时，对仍缺槽位运行 `python -X utf8 scripts/score_prompt.py assume "WORK" --slot 槽位 --value "待补充"`。READY 或可以 render 时运行 `python -X utf8 scripts/score_prompt.py render "WORK"`。逐项比对原话、问答、关键信息卡和禁令，推断与假设必须单列。引用材料未提供时只交草稿。改槽后重新 check 和 render。按 `templates/prompt.md` 交付正文和未决项，保留 prompt.md 路径。
4. 后台运行 `python -X utf8 scripts/classify.py suggest "WORK"`，按 `references/taxonomy.md` 核对分类。用 `python -X utf8 scripts/classify.py set "WORK" --category 分类 --tags 标签1,标签2`。将分类写入 v2 标签。可复用的 prompt 抽成带变量的模板归档。仅按用户明确的兼容要求追加 v1 记录，使用 archive.py add 时须有真实执行或复制选择，不可推定，v2 同次不带 --work 以免重复记账。

## 旧库按需

只在用户点名整理旧提问时执行 `python -X utf8 scripts/maintain.py scan`，NEXT=MERGE 按 `references/maintenance.md` 生成合并稿，用户同意后 `python -X utf8 scripts/maintain.py apply "合并稿路径"`。询问技能候选用 `python -X utf8 scripts/steward.py status`，指定编号导出素材用 `python -X utf8 scripts/steward.py skill-material --template 模板号`。v1 专用报告与模板包见 `references/报告与分享.md`，不读取 v2 经验。
