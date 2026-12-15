"""归档：add 把本次标准化结果追加到 records.jsonl 并刷新分类视图，rate 记满意度，views 重建视图，list 查看。"""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402
import score_prompt as sp  # noqa: E402
import redact as rd  # noqa: E402

CHOICES = ("执行", "复制", "放弃")


def view_name(category):
    return re.sub(r"[\\/:*?\"<>|]", "-", category) + ".md"


def write_views(home, records, only=None):
    groups = {}
    for row in records:
        groups.setdefault(row["category"], []).append(row)
    for cat, rows in sorted(groups.items()):
        if only and cat != only:
            continue
        lines = ["# {} · 历史提问（{} 条）".format(cat, len(rows)), "",
                 "由 archive.py 自动生成，请勿手改；原始数据在 records.jsonl。", "",
                 "| 编号 | 时间 | 原话 | 完整度 前→后 | 澄清轮 | 满意度 | 标签 | 套用模板 |",
                 "|---|---|---|---|---:|---:|---|---|"]
        for r in rows:
            lines.append("| {} | {} | {} | {}→{} | {} | {} | {} | {} |".format(
                r["id"], r["time"][:16].replace("T", " "), st.cell(r["raw"], 40), r["score_before"], r["score_after"],
                r["clarify_rounds"], r.get("satisfaction") or "—", st.cell("、".join(r["tags"]), 30),
                r.get("template_id") or "—"))
        lines += ["", "## 标准化 prompt", ""]
        for r in rows:
            lines += ["<details><summary>{} {}</summary>".format(r["id"], st.cell(r["raw"], 40)), "",
                      "```text", r["prompt"].rstrip(), "```", "", "</details>", ""]
        st.write_text(home / "views" / view_name(cat), "\n".join(lines))
    counts = Counter(r["category"] for r in records)
    lines = ["# 历史提问总览", "", "共 {} 条。".format(len(records)), "", "| 分类 | 条数 | 视图 |", "|---|---:|---|"]
    lines += ["| {} | {} | {} |".format(c, n, view_name(c)) for c, n in counts.most_common()]
    st.write_text(home / "views" / "index.md", "\n".join(lines) + "\n")


def next_id(records):
    nums = [int(r["id"][1:]) for r in records if re.fullmatch(r"R\d+", r["id"])]
    return "R{:04d}".format(max(nums, default=0) + 1)


def log_metrics(home, cfg, draft, choice, at):
    try:
        start = st.parse_time(draft["start"])
    except (KeyError, ValueError):
        return "未记录用时：草稿缺开始时间"
    minutes = round(max((at - start).total_seconds(), 0) / 60, 1)
    path = Path(cfg["metrics_dir"]) if cfg.get("metrics_dir") else home / ".skill-metrics"
    st.append_jsonl(st.private_path(path) / "usage.jsonl", {"skill": "ai-steward", "minutes": minutes, "outputs": 1,
                                           "accepted": "否" if choice == "放弃" else "是",
                                           "baseline": cfg.get("baseline_minutes"), "time": st.stamp(at)})
    return "已记用时 {} 分钟到 {}".format(minutes, path / "usage.jsonl")


def cmd_add(args):
    if args.choice == "放弃":
        print("已放弃，未写入历史。会话原文仍在本机工作目录。")
        return
    home = st.home_dir(args.home)
    cfg = st.load_config(home)
    work = Path(args.work).resolve()
    draft = sp.load(work)
    if draft.get("archived_id"):
        raise ValueError("本工作目录已归档为 {}，不重复写".format(draft["archived_id"]))
    if not draft.get("category"):
        raise ValueError("还没有分类，先执行 classify.py set")
    result = sp.evaluate(draft, cfg)
    prompt = sp.render_text(draft, result, work)
    path = draft.get("rendered_path")
    if not path or Path(path).read_text(encoding="utf-8-sig") != prompt:
        raise ValueError("请重新 render 并确认当前版本，未归档")
    at = st.parse_time(args.time) if args.time else st.now()
    hist = draft.get("score_history") or [{"score": result["score"]}]
    records = st.load_records(home)
    row = {"schema": 1, "id": next_id(records), "time": st.stamp(at), "raw": draft["raw"],
           "prompt": prompt, "slots": draft["slots"],
           "category": draft["category"], "secondary": draft.get("secondary", []), "tags": draft.get("tags", []),
           "clarify_rounds": sp.rounds_done(draft), "mode": draft.get("mode", "fast"),
           "qa": [{k: q.get(k) for k in ("round", "slot", "question", "recommend", "reply", "adopted")} for q in draft["qa"]],
           "assumptions": draft.get("assumptions", []), "score_before": hist[0]["score"],
           "score_after": result["score"], "satisfaction": args.satisfaction, "choice": args.choice,
           "template_id": draft.get("template_id"), "redacted": False, "redact_hits": {},
           "digest": draft.get("digest") if draft.get("card_verified") else None}
    redact_on = cfg["redact_default"] if args.redact is None else args.redact
    if redact_on:
        hits = {}
        rules = rd.compile_rules(cfg)
        for key in ("raw", "prompt", "slots", "qa", "assumptions", "tags", "category", "secondary"):
            row[key] = rd.redact_obj(row[key], rules, hits)
        row["redacted"], row["redact_hits"] = True, hits
    st.append_jsonl(home / "records.jsonl", row)
    records.append(row)
    write_views(home, records, only=row["category"])
    draft["archived_id"] = row["id"]
    st.write_json(work / "draft.json", draft)
    print("已归档 {}｜{}｜完整度 {}→{}｜澄清 {} 轮｜脱敏 {}".format(
        row["id"], row["category"], row["score_before"], row["score_after"], row["clarify_rounds"],
        "、".join("{}{}处".format(k, v) for k, v in row["redact_hits"].items()) or ("开启，无命中" if redact_on else "关闭")))
    if not (args.no_metrics or args.time):
        print(log_metrics(home, cfg, draft, args.choice, at))
    info = st.status(home, cfg, at)
    st.print_status(info, cfg)
    tip = st.pick_tip(home, cfg, row, draft, info, at)
    if tip:
        print("小贴士：" + tip)


def cmd_rate(args):
    home = st.home_dir(args.home)
    ids = {r["id"] for r in st.load_records(home)}
    if args.id not in ids:
        raise ValueError("没有记录 {}".format(args.id))
    st.append_jsonl(home / "events.jsonl", {"type": "rate", "record_id": args.id, "value": args.value,
                                            "time": st.stamp()})
    records = st.load_records(home)
    write_views(home, records, only=next(r["category"] for r in records if r["id"] == args.id))
    print("已记录 {} 满意度 {}".format(args.id, args.value))


def cmd_views(args):
    home = st.home_dir(args.home)
    records = st.load_records(home)
    write_views(home, records)
    print("已重建 {} 个分类视图：{}".format(len({r["category"] for r in records}), home / "views"))


def cmd_list(args):
    home = st.home_dir(args.home)
    rows = [r for r in st.load_records(home) if not args.category or r["category"] == args.category]
    print("| 编号 | 分类 | 原话 | 完整度 | 满意度 |\n|---|---|---|---:|---:|")
    for r in rows[-args.last:]:
        print("| {} | {} | {} | {} | {} |".format(r["id"], r["category"], st.cell(r["raw"], 40), r["score_after"],
                                                 r.get("satisfaction") or "—"))


def main():
    parser = argparse.ArgumentParser(description="归档：add 追加记录，rate 记满意度，views 重建分类视图，list 查看")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add", help="把工作目录的结果追加到本地库")
    p.add_argument("work", help="工作目录")
    p.add_argument("--choice", required=True, choices=CHOICES, help="用户确认后的选择")
    p.add_argument("--satisfaction", type=int, choices=range(1, 6), help="满意度 1 到 5，未评省略")
    p.add_argument("--redact", dest="redact", action="store_true", default=None, help="强制脱敏")
    p.add_argument("--no-redact", dest="redact", action="store_false", help="本条不脱敏")
    p.add_argument("--time", help="补录或测试时指定归档时间，指定后不记用时")
    p.add_argument("--no-metrics", action="store_true", help="不写 .skill-metrics")
    st.add_home(p)
    p.set_defaults(func=cmd_add)
    p = sub.add_parser("rate", help="追加满意度")
    p.add_argument("id", help="记录编号，如 R0001")
    p.add_argument("value", type=int, choices=range(1, 6), help="1 到 5")
    st.add_home(p)
    p.set_defaults(func=cmd_rate)
    p = sub.add_parser("views", help="重建全部分类视图")
    st.add_home(p)
    p.set_defaults(func=cmd_views)
    p = sub.add_parser("list", help="查看最近记录")
    p.add_argument("--category", help="只看某分类")
    p.add_argument("--last", type=int, default=20, help="最近几条")
    st.add_home(p)
    p.set_defaults(func=cmd_list)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
