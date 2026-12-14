"""复用推荐：search 在模板库和历史提问中找相似项，use 把选中的模板套进本次 槽位.md。"""
import argparse
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402

VAR = re.compile(r"\{[^{}\s]{1,20}\}")


LIMIT = r"禁止|不得|无需|不能|不许|不用|不要|不写|不使用|不允许|避免|仅限|仅输出|只输出|只要|只给|必须"


def restricted(text):
    # 模板整组写入无法可靠合并限制，遇到硬条件时直接走原话路径。
    return bool(re.search(LIMIT, text))


def exclusions(text):
    return re.findall(r"(?:禁止|不得|不用|不要|不使用|不能|不允许|避免)\s*(?:使用|用)?\s*([a-zA-Z][\w.+-]*)", text, re.ASCII)


def raw_of(args):
    if args.text:
        return args.text
    path = Path(args.work).resolve() / "原话.txt"
    if not path.is_file():
        raise ValueError("请先把用户原话写入 {}".format(path))
    return path.read_text(encoding="utf-8-sig").strip()


def search(raw, home, cfg, top=3):
    records, templates = st.load_records(home), st.load_templates(home)
    key = st.norm_text(raw)
    by_id = {r["id"]: r for r in records}
    hits = []
    for tid, tpl in templates.items():
        texts = [by_id[i]["raw"] for i in tpl["sources"] if i in by_id]
        texts += [r["raw"] for r in records if r.get("template_id") == tid]
        texts.append(tpl["slots"].get("目标", "") + " " + tpl["slots"].get("输出格式", ""))
        sim = max(st.similarity(key, st.norm_text(t)) for t in texts)
        stats = st.template_stats(tpl, records)
        good = (stats["avg_score"] is None or stats["avg_score"] >= cfg["recommend_min_score"]) and \
               (stats["avg_satisfaction"] is None or stats["avg_satisfaction"] >= 3.5)
        if sim >= cfg["recommend_threshold"] and good:
            hits.append({"id": tid, "name": tpl["name"], "sim": sim, **stats})
    hits.sort(key=lambda h: (-h["sim"], -h["count"]))
    covered = {i for t in templates.values() for i in t["sources"]}
    history = []
    for r in records:
        if r["id"] in covered or r.get("template_id"):
            continue
        sim = max(st.similarity(key, st.norm_text(r["raw"])), st.similarity(key, st.record_text(r)))
        if sim >= cfg["recommend_threshold"]:
            history.append({"id": r["id"], "raw": r["raw"], "sim": sim, "score": r["score_after"],
                            "satisfaction": r.get("satisfaction")})
    history.sort(key=lambda h: -h["sim"])
    return ([] if restricted(raw) else hits[:top]), history[:top]


def cmd_search(args):
    home = st.home_dir(args.home)
    cfg = st.load_config(home)
    hits, history = search(raw_of(args), home, cfg, args.top)
    print("## 可套用模板（相似度≥{}，平均完整度≥{}）".format(cfg["recommend_threshold"], cfg["recommend_min_score"]))
    if hits:
        print("| 模板 | 名称 | 相似度 | 同类次数 | 平均完整度 | 满意度 |\n|---|---|---:|---:|---:|---:|")
        for h in hits:
            count = "{}（团队包 {}）".format(h["count"], h["team_uses"]) if h.get("team_uses") else h["count"]
            print("| {} | {} | {} | {} | {} | {} |".format(h["id"], h["name"], h["sim"], count,
                                                         h["avg_score"] or "—", h["avg_satisfaction"] or "—"))
    else:
        print("无。")
    print("\n## 历史相似提问（尚未合并成模板）")
    if history:
        for h in history:
            print("- {}（相似度 {}，完整度 {}，满意度 {}）：{}".format(
                h["id"], h["sim"], h["score"], h["satisfaction"] or "—", st.cell(h["raw"], 60)))
    else:
        print("无。")
    print("NEXT=" + ("RECOMMEND {}".format(hits[0]["id"]) if hits else "NONE"))


def cmd_use(args):
    home = st.home_dir(args.home)
    templates = st.load_templates(home)
    if args.template not in templates:
        raise ValueError("模板 {} 不存在".format(args.template))
    tpl = templates[args.template]
    work = Path(args.work).resolve()
    draft = st.read_json(work / "draft.json")
    if draft is None:
        raise ValueError("{} 不是工作目录".format(work))
    raw = (work / "原话.txt").read_text(encoding="utf-8-sig")
    slots = st.parse_slot_file((work / "槽位.md").read_text(encoding="utf-8-sig"))
    if restricted(raw) or draft.get("qa") or any(not st.is_empty(v) for k in st.SLOTS for v in slots.get(k, [])):
        raise ValueError("本次有明确限制或已有槽位，不覆盖。请按本次原话和回复拆槽")
    draft["template_id"] = tpl["id"]
    st.write_json(work / "draft.json", draft)
    st.write_text(work / "槽位.md", st.slot_file_text(tpl["slots"]))
    print("已把模板 {}「{}」写入 {}".format(tpl["id"], tpl["name"], work / "槽位.md"))
    print("请用原话里的信息替换下列变量；原话里没有的保持 {变量} 原样，check 会把它列入问询：")
    for v in tpl["variables"]:
        print("- {{{}}}：{}".format(v["name"], v["desc"]))


def main():
    parser = argparse.ArgumentParser(description="复用推荐：search 找相似模板和历史提问，use 套用模板")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search", help="检索相似模板")
    p.add_argument("work", nargs="?", help="工作目录，读取 原话.txt")
    p.add_argument("--text", help="直接给原话")
    p.add_argument("--top", type=int, default=3, help="最多显示几条")
    st.add_home(p)
    p.set_defaults(func=cmd_search)
    p = sub.add_parser("use", help="套用模板到本次槽位")
    p.add_argument("work", help="工作目录")
    p.add_argument("template", help="模板编号")
    st.add_home(p)
    p.set_defaults(func=cmd_use)
    args = parser.parse_args()
    if args.cmd == "search" and not (args.work or args.text):
        parser.error("search 需要工作目录或 --text")
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
