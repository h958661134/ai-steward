"""按闭区间生成白盒证据包、逐句引用的自评草稿和固定风险清单。"""
import argparse
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
import re
import sys
from urllib.parse import quote

sys.dont_write_bytecode = True
import memory as m
import skill_metrics as metrics
from memory import st, require

ISSUE = r"返工|线上问题|线上故障|生产事故"
ONGOING = r"进行中|交付中|(?:尚?未|待|计划|拟)(?:交付|完成|验收|发布|上线)|尚未|未通过|验收失败|仅计划|只是计划|待验证|未验证|未测试|未测|未提交|计划中"
FINISH = r"已交付|验收通过|已完成|已发布|已关闭"


def dimensions(root):
    data = st.read_json(root/"自评/维度.json")
    require(data and len({d["name"] for d in data}) == len(data), "维度为空或重名")
    for d in data:
        m.line(d["name"])
        m.line(d["guide"])
        require(isinstance(d["match"],list) and d["match"], "缺少维度关键词")
        for word in d["match"]:
            m.line(word)
    return data


def subject(r):
    return " ".join([r["title"],r["type"]]+r["tags"])


def dimension_for(dims,r):
    explicit = next((d for d in dims if d["name"] in r["tags"]),None)
    text = subject(r).lower()
    return explicit or next((d for d in dims if any(w.lower() in text for w in d["match"])),None)


def affirmed(pattern, text):
    """否定、预期和未完成的字样不得充当问题发生或已关闭的证据。"""
    for hit in re.finditer(pattern, text):
        before = text[max(0,hit.start()-12):hit.start()]
        after = text[hit.end():hit.end()+8]
        if re.search(r"(?:无|未|非|没有|未见|未能|未发生|不|尚无|未出现|无需|避免|待|计划|预计|拟|防止)(?:再|发生|出现|正式|达到|任何|已|有|完成|\s)*$",before):
            continue
        if re.match(r"\s*(?:未完成|未通过|待补|待定|尚未|[？?])",after):
            continue
        return True
    return False


def facts(r):
    return subject(r)+"\n"+r["body"]


def usable(r):
    text = facts(r)
    return (r["type"] not in ("未决","上下文卡") and r["confidence"]!="低"
            and bool(m.proofs(r["evidence"])) and m.substantive(r["title"])
            and m.substantive(r["body"]) and not re.search(ONGOING,text)
            and all(m.substantive(x[3:]) for x in r["body"].splitlines() if x.startswith("影响："))
            and not affirmed(ISSUE,text))


def highlight(items):
    for r in items:
        if re.search(r"修复|疑难|攻克|关键提交|交付|流程|沉淀|解决|commit:",subject(r)+" ".join(r["evidence"]),re.I):
            return f' 白盒可记「{r["title"]}」，建议补充前后数据、覆盖范围或实际影响。'
    return ""


def risks(items,dims,today):
    found = []
    if not items:
        return found
    def age(r):
        return (today-date.fromisoformat(r["date"])).days
    if max(map(age,items)) >= 60:
        recent = [dimension_for(dims,r) for r in items if age(r)<60 and usable(r)]
        for d in dims:
            if d not in recent:
                found.append(d["name"]+"近 60 天无凭证，补一条带单号或提交的实际贡献")
    groups = defaultdict(list)
    for r in items:
        groups[r["project"]].append(r)
    for p,group in groups.items():
        if p == "_global":
            continue
        records = [r for r in group if r["type"]=="工作记录"]
        if min(map(age,records),default=max(map(age,group))) >= 14:
            found.append(p+" 工作记录已中断至少 14 天，请核对近期提交并补记结果")
        for r in group:
            text = facts(r)
            refs = set(m.proofs(r["evidence"]))
            later = [facts(x) for x in group if x["date"]>=r["date"] and x!=r
                     and x["type"]!="未决" and refs.intersection(m.proofs(x["evidence"]))]
            label = p+" "+r["id"]
            if affirmed(ISSUE,text) and not any(affirmed(r"完成复盘|已复盘|复盘结论|复盘报告",x) for x in [text]+later):
                found.append(label+" 返工或线上问题未见复盘，补同单号的复盘结论和防再发措施")
            if re.search(r"进行中|交付中|待交付|未交付",text) and re.search("关键|交付|里程碑",text) and age(r)>=7 and not any(
                    affirmed(FINISH,x) for x in later):
                found.append(label+" 关键交付进行中满 7 天，补同单号的验收结果或阻碍和新期限")
    return found


def alerts(root,items):
    warnings = risks([r for r in items if r["status"]!="merged" and r["date"]<=str(date.today())],
                     dimensions(root),date.today())
    m.write(root/"自评/风险.md","# 当前提醒\n\n" + "".join("- "+x+"\n" for x in warnings))
    warnings.sort(key=lambda x: not any(k in x for k in ("返工","关键交付")))
    m.save(root/m.INBOX/"alerts.json",warnings[:2]+(["更多见 自评/风险.md"] if len(warnings)>2 else []))
    return warnings


def usage(root,cfg,start,end):
    # 沿用 weekly-evidence 的编号去重、冲突拒绝和旧记录单列口径。
    known = {}
    for path in [root/".skill-metrics/usage.jsonl"]+[Path(x).expanduser() for x in cfg["metrics"]]:
        for i,r in enumerate(metrics.read_rows(path,False),1):
            uid = r.get("run_id") or "legacy-"+m.key([str(path.resolve()),i])
            require(uid not in known or known[uid]==r, "同一运行编号内容冲突")
            known[uid] = r
    return [dict(run_id=uid,**{k:r[k] for k in ("skill","time","minutes","outputs","accepted")})
            for uid,r in known.items() if start<=datetime.fromisoformat(r["time"]).date()<=end]


def phrase(text):
    return re.sub(r"[。！？!?；;]+|(?<!\d)\.|\.(?!\d)", "，",text).strip("， ").replace("[","【").replace("]","】")


def build(root,cfg,start,end):
    require(start<=end,"起始日期晚于结束日期")
    dims = dimensions(root)
    # 使用原始事实，合并摘要不重复计功。
    items = [r for r in m.rows(root) if str(start)<=r["date"]<=str(end)
             and not r["source"].startswith("merge-")]
    items.sort(key=lambda r:(r["date"],r["id"]))
    logs = usage(root,cfg,start,end)
    folder = root/"自评"/f"{start}_{end}"
    m.write(folder/"usage.jsonl","".join(m.dump(r)+"\n" for r in logs))
    packet = [f"# {start} 至 {end} · 证据包",""]
    draft = [f"# {start} 至 {end} · 自评草稿",""]
    missing = []
    sections = defaultdict(dict)
    for r in items:
        # 周期目录在库根下两层。
        url = "../../"+quote(r["path"])
        ref = f'[{r["id"]}]({url})'
        packet += [f'- {ref} {r["date"]} · {r["project"]} · {r["title"]} · {r["source"]} · '+
                   ("、".join(m.proofs(r["evidence"])) or "缺凭证")]
        dimension = dimension_for(dims,r)
        if not dimension or not usable(r):
            missing.append("- "+ref+" 待核对维度、凭证或结果")
            continue
        title = phrase(re.sub(r"^(助手|用户)[：: ]+", "", r["title"]))
        scope = phrase(r["project"]) if r["project"]!="_global" else "跨项目"
        impact = [phrase(x[3:]) for x in r["body"].splitlines() if x.startswith("影响：")]
        detail = "，"+"，".join(impact) if impact else ""
        sentence = f'- {r["date"]}，在{scope}的工作中，{title}{detail}'
        sections[dimension["name"]].setdefault(sentence,[]).append(ref)
    for d in dims:
        packet.extend(["","## "+d["name"]+" · 写法",d["guide"]])
        if sections[d["name"]]:
            draft += ["","## "+d["name"],""]
            for sentence,refs in sections[d["name"]].items():
                draft.append(sentence+" "+" ".join(refs)+"。")
    if logs:
        packet.extend(["","## 使用明细","[逐行运行记录](usage.jsonl)"])
        draft += ["","## 工具使用","",
                  f'- 本期共记录 {len(logs)} 次运行，其中 {sum(x["accepted"]=="是" for x in logs)} 次明确采纳'
                  f'，累计用时 {sum(x["minutes"] for x in logs):.2f} 分钟[运行明细](usage.jsonl)。']
    packet.extend(["","## 待补"]+missing)
    m.write(folder/"证据包.md","\n".join(packet)+"\n")
    m.write(folder/"草稿.md","\n".join(draft)+"\n")
    return dict(directory=str(folder),sources=len(items),runs=len(logs),pending=len(missing))


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root")
    cli.add_argument("--start",required=True,type=date.fromisoformat)
    cli.add_argument("--end",required=True,type=date.fromisoformat)
    args = cli.parse_args()
    try:
        root,cfg = m.config(args.root)
        with m.lock(root):
            print(m.dump(build(root,cfg,args.start,args.end)))
    except (OSError,ValueError,TypeError,KeyError) as exc:
        sys.exit("自评生成失败："+str(exc))
