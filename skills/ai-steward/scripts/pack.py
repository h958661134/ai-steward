"""团队模板包：export 把本地模板库导出成可分享的包（自动脱敏，不含原始提问），import 导入同事的包。"""
import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402
import redact as rd  # noqa: E402

FORMAT = "ai-steward-pack"


def cmd_export(args):
    home = st.home_dir(args.home)
    cfg = st.load_config(home)
    records, templates = st.load_records(home), st.load_templates(home)
    pick = set(args.ids.split(",")) if args.ids else None
    rules, hits, items = rd.compile_rules(cfg), {}, []
    for tid, tpl in sorted(templates.items()):
        if pick and tid not in pick:
            continue
        stats = st.template_stats(tpl, records)
        if args.min_count and stats["count"] < args.min_count:
            continue
        item = {"origin_id": tid, "name": tpl["name"], "category": tpl["category"], "variables": tpl["variables"],
                "slots": tpl["slots"], "uses": stats["count"], "avg_score": stats["avg_score"],
                "avg_satisfaction": stats["avg_satisfaction"]}
        items.append(rd.redact_obj(item, rules, hits))
    if not items:
        raise ValueError("没有可导出的模板")
    pack = {"format": FORMAT, "schema": 1, "name": rd.redact_obj(args.name, rules, hits), "exported": st.stamp(), "templates": items,
            "note": "只含模板正文和统计，不含任何原始提问；已按导出方的脱敏规则处理"}
    out = Path(args.out)
    if out.exists():
        raise ValueError("{} 已存在，换个文件名".format(out))
    st.write_json(out, pack)
    md = ["# 团队模板包完整预览", "", "分享前逐项检查项目代号、变量及槽位。", ""]
    md.extend("    " + line for line in out.read_text(encoding="utf-8-sig").splitlines())
    st.write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    print("已导出 {} 个模板到 {}（预览 {}）；脱敏命中：{}".format(
        len(items), out, out.with_suffix(".md"), "、".join("{}{}处".format(k, v) for k, v in hits.items()) or "无"))
    print("导出前请打开预览确认没有项目敏感信息，再发给同事。")


def cmd_import(args):
    home = st.home_dir(args.home)
    cfg = st.load_config(home)
    pack = st.read_json(Path(args.pack))
    if not pack or pack.get("format") != FORMAT:
        raise ValueError("不是 ai-steward 模板包")
    cats = {c["name"] for c in st.taxonomy(cfg)}
    templates = st.load_templates(home)
    nums = [int(t[1:]) for t in templates]
    added = 0
    for item in pack["templates"]:
        goal = item["slots"].get("目标", "")
        dup = next((tid for tid, t in templates.items()
                    if t["name"] == item["name"] or st.similarity(goal, t["slots"].get("目标", "")) >= 0.85), None)
        if dup:
            print("跳过「{}」：与本地模板 {} 重复".format(item["name"], dup))
            continue
        nums.append(max(nums, default=0) + 1)
        tid = "T{:04d}".format(nums[-1])
        row = {"schema": 1, "id": tid, "version": 1, "time": st.stamp(), "name": item["name"],
               "category": item["category"] if item["category"] in cats else "其他", "variables": item["variables"],
               "slots": item["slots"], "sources": [], "cluster": None, "merge_file": None,
               "imported": {"pack": pack.get("name"), "origin_id": item.get("origin_id"), "uses": item.get("uses"),
                            "avg_score": item.get("avg_score"), "avg_satisfaction": item.get("avg_satisfaction")}}
        if not args.dry_run:
            st.append_jsonl(home / "templates.jsonl", row)
        templates[tid] = row
        added += 1
        print("{}「{}」→ {}".format("将导入" if args.dry_run else "已导入", item["name"], tid))
    if added and not args.dry_run:
        import maintain
        maintain.write_template_view(home, st.load_templates(home), st.load_records(home))
        st.append_jsonl(home / "events.jsonl", {"type": "import", "time": st.stamp(), "pack": pack.get("name"),
                                                "added": added})
    print("共 {} 个，{} {} 个。".format(len(pack["templates"]), "可导入" if args.dry_run else "导入", added))


def main():
    parser = argparse.ArgumentParser(description="团队模板包：export 导出（自动脱敏），import 导入")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export", help="导出模板包")
    p.add_argument("--out", required=True, help="输出 .json 路径，不覆盖已有文件")
    p.add_argument("--name", default="团队模板包", help="包名")
    p.add_argument("--ids", help="只导出这些模板，逗号分隔")
    p.add_argument("--min-count", type=int, default=0, help="只导出同类次数不少于该值的模板")
    st.add_home(p)
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("import", help="导入模板包")
    p.add_argument("pack", help="模板包 .json")
    p.add_argument("--dry-run", action="store_true", help="只预览不写入")
    st.add_home(p)
    p.set_defaults(func=cmd_import)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
