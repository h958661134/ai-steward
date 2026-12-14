"""按 references/taxonomy.md 的关键词给出候选分类；set 写入模型确认后的分类和标签。"""
import argparse
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402


def hit(word, low):
    word = word.lower()
    if re.fullmatch(r"[a-z0-9@_ .-]+", word):
        return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", low) is not None
    return word in low


def candidates(text, cats):
    low = text.lower()
    rows = []
    for cat in cats:
        hits = [w for w in cat["keywords"] if hit(w, low)]
        if hits:
            rows.append({"category": cat["name"], "hits": hits, "score": len(hits)})
    return sorted(rows, key=lambda r: -r["score"])


def decide(rows):
    """返回 (结论, 建议分类)。结论：RULE 规则可定、CONFIRM 需模型在候选中确认、MODEL 规则无法判断。"""
    if not rows:
        return "MODEL", None
    if rows[0]["score"] >= 2 and (len(rows) == 1 or rows[0]["score"] > rows[1]["score"]):
        return "RULE", rows[0]["category"]
    return "CONFIRM", rows[0]["category"]


def work_text(work):
    parts = [(work / "原话.txt").read_text(encoding="utf-8-sig")] if (work / "原话.txt").is_file() else []
    draft = st.read_json(work / "draft.json", {}) or {}
    parts += [draft.get("slots", {}).get(k, "") for k in ("目标", "输入材料", "输出格式")]
    return "\n".join(parts)


def cmd_suggest(args):
    home = st.home_dir(args.home)
    cats = st.taxonomy(st.load_config(home))
    if args.text:
        text, work = args.text, None
    else:
        work = Path(args.work).resolve()
        text = work_text(work)
    rows = candidates(text, cats)
    verdict, best = decide(rows)
    print("| 候选分类 | 命中关键词 | 命中数 |\n|---|---|---:|")
    for row in rows[:4]:
        print("| {} | {} | {} |".format(row["category"], "、".join(row["hits"]), row["score"]))
    if not rows:
        print("| — | 无 | 0 |")
    notes = {"RULE": "规则可定：{}。模型只需核对一眼，再用 set 写入。".format(best),
             "CONFIRM": "需确认：规则倾向 {}，但命中少或并列。模型读原话后在候选或分类表中选一个。".format(best),
             "MODEL": "规则无法判断：模型读 references/taxonomy.md 的说明列，从表中选一个，选不出写 其他。"}
    print("VERDICT={} {}".format(verdict, notes[verdict]))
    if work:
        draft = st.read_json(work / "draft.json")
        draft["category_candidates"] = rows[:4]
        draft["category_verdict"] = verdict
        st.write_json(work / "draft.json", draft)


def cmd_set(args):
    home = st.home_dir(args.home)
    names = [c["name"] for c in st.taxonomy(st.load_config(home))]
    picked = [args.category] + [s for s in re.split(r"[,，、]", args.secondary or "") if s.strip()]
    for name in picked:
        if name not in names:
            raise ValueError("分类“{}”不在分类表中，可选：{}".format(name, "、".join(names)))
    work = Path(args.work).resolve()
    draft = st.read_json(work / "draft.json")
    draft["category"] = args.category
    draft["secondary"] = [s.strip() for s in picked[1:]]
    if args.tags:
        draft["tags"] = [t.strip() for t in re.split(r"[,，、]", args.tags) if t.strip()]
    hits = {h for row in draft.get("category_candidates", []) if row["category"] in picked for h in row["hits"]}
    draft["tags"] = list(dict.fromkeys(draft.get("tags", []) + sorted(hits)))[:8]
    st.write_json(work / "draft.json", draft)
    print("已设定：主分类 {}；兼类 {}；标签 {}".format(
        args.category, "、".join(draft["secondary"]) or "无", "、".join(draft["tags"]) or "无"))


def cmd_list(args):
    home = st.home_dir(args.home)
    for cat in st.taxonomy(st.load_config(home)):
        print("- {}：{}".format(cat["name"], cat["desc"]))


def main():
    parser = argparse.ArgumentParser(description="分类：suggest 给候选，set 写入确认结果，list 列出分类表")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("suggest", help="按关键词给候选分类")
    p.add_argument("work", nargs="?", help="工作目录，读取 原话.txt 和槽位")
    p.add_argument("--text", help="直接给文本，不写入工作目录")
    st.add_home(p)
    p.set_defaults(func=cmd_suggest)
    p = sub.add_parser("set", help="写入主分类、兼类和标签")
    p.add_argument("work", help="工作目录")
    p.add_argument("--category", required=True, help="主分类，必须在分类表中")
    p.add_argument("--secondary", help="兼类，逗号分隔，可空")
    p.add_argument("--tags", help="标签，逗号分隔，可空")
    st.add_home(p)
    p.set_defaults(func=cmd_set)
    p = sub.add_parser("list", help="列出分类表")
    st.add_home(p)
    p.set_defaults(func=cmd_list)
    args = parser.parse_args()
    if args.cmd == "suggest" and not (args.work or args.text):
        parser.error("suggest 需要工作目录或 --text")
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
