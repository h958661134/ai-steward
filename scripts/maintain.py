"""定期维护的确定性部分：scan 聚类近似重复、统计、标记长期未用并输出待合并清单；apply 把模型写的合并稿入模板库。
仅用于旧版模板，原始记录永不删除。个人经验库统一用 curate.py run。"""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402

VAR = re.compile(r"\{([^{}\s]{1,20})\}")


def covered_ids(records, templates):
    ids = {i for t in templates.values() for i in t["sources"]}
    return ids | {r["id"] for r in records if r.get("template_id")}


def owner_map(templates):
    owner = {}
    for tid, tpl in templates.items():
        for rid in tpl["sources"]:
            owner[rid] = tid
    return owner


def cluster(records, threshold, extra=0.15):
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    texts = [st.record_text(r) for r in records]
    toks = [st.tokens(t) for t in texts]
    best = {}
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            union = toks[i] | toks[j]
            if not union or len(toks[i] & toks[j]) / len(union) < 0.12:
                continue
            sim = st.similarity(texts[i], texts[j])
            need = threshold if records[i]["category"] == records[j]["category"] else threshold + extra
            if sim >= need:
                parent[find(i)] = find(j)
                best[i] = max(best.get(i, 0), sim)
                best[j] = max(best.get(j, 0), sim)
    groups = {}
    for i in range(len(records)):
        groups.setdefault(find(i), []).append(i)
    return [g for g in groups.values() if len(g) > 1], best


def cmd_scan(args):
    home = st.home_dir(args.home)
    cfg = st.load_config(home)
    at = st.parse_time(args.now) if args.now else st.now()
    records, templates = st.load_records(home), st.load_templates(home)
    state = st.read_json(home / "state.json", {}) or {}
    covered, owner = covered_ids(records, templates), owner_map(templates)
    groups, best = cluster(records, cfg["cluster_threshold"], cfg["cross_category_extra"])
    clusters = []
    for n, group in enumerate(sorted(groups, key=lambda g: (-len(g), g[0])), 1):
        rows = [records[i] for i in group]
        owners = sorted({owner[r["id"]] for r in rows if r["id"] in owner})
        clusters.append({
            "id": "C{:02d}".format(n),
            "category": Counter(r["category"] for r in rows).most_common(1)[0][0],
            "pending": any(r["id"] not in covered for r in rows),
            "replaces": owners[0] if owners else None,
            "members": [{"id": r["id"], "raw": r["raw"], "goal": r["slots"].get("目标", ""),
                         "score": r["score_after"], "satisfaction": r.get("satisfaction"),
                         "covered": r["id"] in covered, "sim": best.get(i, 0)} for r, i in zip(rows, group)]})
    base = state.get("records_at_maintain", 0)
    counts = Counter(r["category"] for r in records)
    new_counts = Counter(r["category"] for r in records[base:])
    stale_days = cfg["stale_days"]
    stale_tpl = []
    for tid, tpl in sorted(templates.items()):
        info = st.template_stats(tpl, records)
        idle = (at - st.parse_time(info["last_used"])).days
        if idle >= stale_days:
            stale_tpl.append({"id": tid, "name": tpl["name"], "idle_days": idle})
    in_cluster = {m["id"] for c in clusters for m in c["members"]}
    stale_rec = [r["id"] for r in records if r["id"] not in in_cluster and r["id"] not in covered
                 and (at - st.parse_time(r["time"])).days >= stale_days]
    data = {"time": st.stamp(at), "threshold": cfg["cluster_threshold"], "records": len(records),
            "category_counts": dict(counts.most_common()), "new_since_maintain": dict(new_counts.most_common()),
            "clusters": clusters, "stale_templates": stale_tpl, "stale_records": stale_rec}
    name = "merge-" + at.strftime("%Y%m%d-%H%M%S")
    st.write_json(home / "maintain" / (name + ".json"), data)
    st.write_text(home / "maintain" / (name + ".md"), merge_md(data))
    pending = [c for c in clusters if c["pending"]]
    state["last_scan"] = st.stamp(at)
    if not pending:
        state.update(last_maintain=st.stamp(at), records_at_maintain=len(records), applied_merge=name + ".json")
    st.write_json(home / "state.json", state)
    path = home / "maintain" / (name + ".json")
    if args.quiet:
        print("{} 扫描完成：{} 条记录，待合并聚类 {} 个，清单 {}".format(st.stamp(at), len(records), len(pending), path))
        return
    print(merge_md(data))
    print("清单已写入 {}".format(path))
    print("NEXT={} ".format("MERGE" if pending else "DONE") +
          ("请按 references/maintenance.md 为每个待合并聚类写合并稿，再执行 apply。" if pending else "无需合并，已记为完成一次维护。"))


def merge_md(data):
    lines = ["# 维护扫描 {}".format(data["time"][:16].replace("T", " ")), "",
             "记录 {} 条，相似度阈值 {}。原始记录不删除。".format(data["records"], data["threshold"]), "",
             "## 分类统计", "", "| 分类 | 总数 | 上次维护后新增 |", "|---|---:|---:|"]
    for cat, n in data["category_counts"].items():
        lines.append("| {} | {} | {} |".format(cat, n, data["new_since_maintain"].get(cat, 0)))
    lines += ["", "## 待合并清单", ""]
    pending = [c for c in data["clusters"] if c["pending"]]
    if not pending:
        lines.append("无。")
    for c in pending:
        lines += ["### {}｜{}｜{} 条｜{}".format(c["id"], c["category"], len(c["members"]),
                                              "更新模板 " + c["replaces"] if c["replaces"] else "新建模板"), ""]
        for m in c["members"]:
            lines.append("- {}{}：{}（目标：{}；完整度 {}；满意度 {}）".format(
                m["id"], "（已在模板中）" if m["covered"] else "", st.cell(m["raw"], 60), st.cell(m["goal"], 40),
                m["score"], m["satisfaction"] or "—"))
        lines.append("")
    lines += ["## 长期未用（只标记，不删除）", ""]
    lines += ["- 模板 {}「{}」已 {} 天未复用".format(t["id"], t["name"], t["idle_days"]) for t in data["stale_templates"]]
    if data["stale_records"]:
        lines.append("- 孤立且超期的提问 {} 条：{}".format(len(data["stale_records"]), "、".join(data["stale_records"][:10])))
    if not data["stale_templates"] and not data["stale_records"]:
        lines.append("无。")
    return "\n".join(lines) + "\n"


def parse_merge_doc(text):
    sections = re.split(r"(?m)^##\s+", text)[1:]
    out, skips = [], []
    for sec in sections:
        title, _, body = sec.partition("\n")
        title = title.strip()
        if title.startswith("跳过"):
            parts = re.split(r"[｜|]", re.sub(r"^跳过\s*[:：]\s*", "", title), 1)
            skips.append({"cluster": parts[0].strip(), "reason": parts[1].strip() if len(parts) > 1 else ""})
            continue
        if not title.startswith("模板"):
            continue
        fields = st.parse_slot_file(body)
        one = {k: (v[-1] if v else "") for k, v in fields.items()}
        variables = []
        for item in re.split(r"[；;]", one.get("变量", "")):
            if "=" in item or "＝" in item:
                name, desc = re.split(r"[=＝]", item, 1)
                variables.append({"name": name.strip().strip("{}"), "desc": desc.strip()})
        out.append({"name": re.sub(r"^模板\s*[:：]\s*", "", title), "cluster": one.get("聚类", "").strip(),
                    "replaces": one.get("替换", "").strip(), "category": one.get("分类", "").strip(),
                    "variables": variables, "slots": {k: one.get(k, "") for k in st.SLOTS}})
    return out, skips


def write_template_view(home, templates, records):
    lines = ["# 模板库（{} 个）".format(len(templates)), "", "由 maintain.py 自动生成，请勿手改；原始数据在 templates.jsonl。", "",
             "| 编号 | 名称 | 分类 | 变量 | 来源+复用 | 复用 | 平均完整度 | 满意度 | 最近使用 |",
             "|---|---|---|---|---:|---:|---:|---:|---|"]
    for tid, tpl in sorted(templates.items()):
        s = st.template_stats(tpl, records)
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            tid, tpl["name"], tpl["category"], "、".join(v["name"] for v in tpl["variables"]) or "—", s["count"],
            s["reuse"], s["avg_score"] or "—", s["avg_satisfaction"] or "—", s["last_used"][:10]))
    for tid, tpl in sorted(templates.items()):
        lines += ["", "## {} {}（v{}）".format(tid, tpl["name"], tpl["version"]), "",
                  "来源记录：" + "、".join(tpl["sources"]), ""]
        lines += ["- {}：{}".format(k, tpl["slots"].get(k) or "（无）") for k in st.SLOTS]
        lines += ["- 变量：" + ("；".join("{{{}}}={}".format(v["name"], v["desc"]) for v in tpl["variables"]) or "无")]
    st.write_text(home / "templates.md", "\n".join(lines) + "\n")


def cmd_apply(args):
    home = st.home_dir(args.home)
    cfg = st.load_config(home)
    at = st.parse_time(args.now) if args.now else st.now()
    merge_path = Path(args.merge) if args.merge else st.latest_merge(home)[0]
    if not merge_path:
        raise ValueError("没有待合并清单，先执行 scan")
    merge = st.read_json(merge_path)
    clusters = {c["id"]: c for c in merge["clusters"] if c["pending"]}
    docs, skips = parse_merge_doc(Path(args.doc).read_text(encoding="utf-8-sig"))
    cats = {c["name"] for c in st.taxonomy(cfg)}
    templates, records = st.load_templates(home), st.load_records(home)
    errors = []
    for d in docs:
        if d["cluster"] not in clusters:
            errors.append("「{}」的聚类 {} 不在待合并清单中".format(d["name"], d["cluster"] or "（空）"))
            continue
        used = {v for text in d["slots"].values() for v in VAR.findall(text)}
        declared = {v["name"] for v in d["variables"]}
        if used != declared:
            errors.append("「{}」变量不一致：正文用了 {}，声明了 {}".format(d["name"], sorted(used), sorted(declared)))
        for k in st.REQUIRED:
            if st.is_empty(d["slots"].get(k)):
                errors.append("「{}」缺必填槽位 {}".format(d["name"], k))
        if d["category"] and d["category"] not in cats:
            errors.append("「{}」分类 {} 不在分类表".format(d["name"], d["category"]))
        if d["replaces"] not in ("", "无") and d["replaces"] not in templates:
            errors.append("「{}」要替换的模板 {} 不存在".format(d["name"], d["replaces"]))
    done = {d["cluster"] for d in docs} | {s["cluster"] for s in skips}
    left = sorted(set(clusters) - done)
    if left:
        errors.append("这些聚类既没写模板也没写跳过：" + "、".join(left))
    if errors:
        raise ValueError("合并稿未通过校验，未写入任何模板：\n- " + "\n- ".join(errors))
    nums = [int(t[1:]) for t in templates]
    for d in docs:
        c = clusters[d["cluster"]]
        sources = [m["id"] for m in c["members"]]
        tid = d["replaces"] if d["replaces"] not in ("", "无") else (c["replaces"] or None)
        if tid:
            version = templates[tid]["version"] + 1
            sources = list(dict.fromkeys(templates[tid]["sources"] + sources))
        else:
            nums.append(max(nums, default=0) + 1)
            tid, version = "T{:04d}".format(nums[-1]), 1
        row = {"schema": 1, "id": tid, "version": version, "time": st.stamp(at), "name": d["name"],
               "category": d["category"] or c["category"], "variables": d["variables"], "slots": d["slots"],
               "sources": sources, "cluster": d["cluster"], "merge_file": merge_path.name}
        st.append_jsonl(home / "templates.jsonl", row)
        templates[tid] = row
        print("已写入模板 {} v{}「{}」，来源 {} 条".format(tid, version, d["name"], len(sources)))
    for s in skips:
        print("跳过聚类 {}：{}".format(s["cluster"], s["reason"] or "未写原因"))
    write_template_view(home, templates, records)
    state = st.read_json(home / "state.json", {}) or {}
    state.update(last_maintain=st.stamp(at), records_at_maintain=len(records), applied_merge=merge_path.name)
    st.write_json(home / "state.json", state)
    st.append_jsonl(home / "events.jsonl", {"type": "maintain", "time": st.stamp(at), "merge_file": merge_path.name,
                                            "templates": [d["name"] for d in docs], "skipped": len(skips)})
    print("维护完成，模板库视图：{}".format(home / "templates.md"))
    st.print_status(st.status(home, cfg, at), cfg)


def main():
    parser = argparse.ArgumentParser(description="维护：scan 聚类统计并输出待合并清单（旧版模板），"
                                                 "apply 校验并写入模型写的合并稿")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan", help="确定性扫描")
    p.add_argument("--quiet", action="store_true", help="只打印一行摘要，供旧版调用使用")
    p.add_argument("--now", help="测试用：指定当前时间")
    st.add_home(p)
    p.set_defaults(func=cmd_scan)
    p = sub.add_parser("apply", help="写入合并稿")
    p.add_argument("doc", help="模型按 references/maintenance.md 写的合并稿 .md")
    p.add_argument("--merge", help="对应的 merge-*.json，默认最新一份")
    p.add_argument("--now", help="测试用：指定当前时间")
    st.add_home(p)
    p.set_defaults(func=cmd_apply)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
