"""使用报告：按月或按起止日期统计提问数、分类分布、澄清轮数、完整度趋势、模板复用和 skill 候选。
同时输出 Markdown 和 jsonl，字段见 references/report-fields.md，供 weekly-evidence 的“AI 提效与推广”一节读取。"""
import argparse
from collections import Counter
from datetime import timedelta
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402


def avg(values, digits=1):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), digits) if values else None


def period(args):
    if args.month:
        start = st.parse_time(args.month + "-01")
        nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, nxt, args.month
    start, end = st.parse_time(args.start), st.parse_time(args.end) + timedelta(days=1)
    return start, end, "{}_{}".format(args.start, args.end)


def build(home, cfg, start, end, label):
    records, templates = st.load_records(home), st.load_templates(home)
    rows = [r for r in records if start <= st.parse_time(r["time"]) < end]
    n = len(rows)
    clarified = [r for r in rows if r["clarify_rounds"] > 0]
    reused = [r for r in rows if r.get("template_id")]
    created = {}
    for t in st.read_jsonl(home / "templates.jsonl"):
        created.setdefault(t["id"], t["time"])
    cands = st.skill_candidates(home, cfg, records, templates)
    summary = {
        "questions": n,
        "clarified_questions": len(clarified),
        "clarify_rate": round(len(clarified) / n, 3) if n else None,
        "avg_clarify_rounds": avg([r["clarify_rounds"] for r in clarified], 2),
        "avg_score_before": avg([r["score_before"] for r in rows]),
        "avg_score_after": avg([r["score_after"] for r in rows]),
        "score_gain": None,
        "template_reuse": len(reused),
        "reuse_rate": round(len(reused) / n, 3) if n else None,
        "templates_total": sum(1 for t in created.values() if st.parse_time(t) < end),
        "digests": sum(1 for r in rows if r.get("digest")),
        "skill_candidates": len(cands),
    }
    if summary["avg_score_before"] is not None:
        summary["score_gain"] = round(summary["avg_score_after"] - summary["avg_score_before"], 1)
    months = {}
    for r in records:
        t = st.parse_time(r["time"])
        if t < end:
            months.setdefault(t.strftime("%Y-%m"), []).append(r)
    base = {"source": "ai-steward", "schema": 1, "period": label,
            "start": start.date().isoformat(), "end": (end - timedelta(days=1)).date().isoformat()}
    lines = [dict(base, kind="summary", **summary)]
    lines += [dict(base, kind="category", category=c, count=k, share=round(k / n, 3))
              for c, k in Counter(r["category"] for r in rows).most_common()]
    lines += [dict(base, kind="trend", month=b, count=len(v), avg_score_before=avg([r["score_before"] for r in v]),
                   avg_score_after=avg([r["score_after"] for r in v])) for b, v in sorted(months.items())[-6:]]
    lines += [dict(base, kind="skill_candidate", candidate_id=c["id"], name=c["name"], category=c["category"],
                   count=c["count"]) for c in cands]
    return lines


def fmt(v, pct=False):
    if v is None:
        return "—"
    return "{:.0%}".format(v) if pct else str(v)


def markdown(lines, cfg):
    s = lines[0]
    md = ["# AI 管家使用报告 · {}".format(s["period"]), "",
          "统计区间 {} 至 {}，数据来自本机本地库，未上传。".format(s["start"], s["end"]), "",
          "## AI 提效与推广（供 weekly-evidence 引用）", "",
          "- 提问数（questions）：{}".format(s["questions"]),
          "- prompt 完整度（avg_score_before → avg_score_after）：{} → {}，提升 {} 分（score_gain）".format(
              fmt(s["avg_score_before"]), fmt(s["avg_score_after"]), fmt(s["score_gain"])),
          "- 需要问询的提问（clarified_questions / clarify_rate）：{} 条，占 {}，平均问 {} 轮（avg_clarify_rounds）".format(
              s["clarified_questions"], fmt(s["clarify_rate"], True), fmt(s["avg_clarify_rounds"])),
          "- 模板复用（template_reuse / reuse_rate）：{} 次，占 {}；模板库共 {} 个（templates_total）".format(
              s["template_reuse"], fmt(s["reuse_rate"], True), s["templates_total"]),
          "- 长材料提炼（digests）：{} 次".format(s["digests"]),
          "- 值得做成 skill 的同类提问（skill_candidates）：{} 组".format(s["skill_candidates"]), "",
          "## 分类分布", "", "| 分类 | 条数 | 占比 |", "|---|---:|---:|"]
    md += ["| {} | {} | {} |".format(r["category"], r["count"], fmt(r["share"], True))
           for r in lines if r["kind"] == "category"] or ["| — | 0 | — |"]
    md += ["", "## 完整度趋势（近 6 个月，按归档月份）", "", "| 月份 | 提问数 | 标准化前 | 标准化后 |", "|---|---:|---:|---:|"]
    md += ["| {} | {} | {} | {} |".format(r["month"], r["count"], fmt(r["avg_score_before"]), fmt(r["avg_score_after"]))
           for r in lines if r["kind"] == "trend"]
    md += ["", "## skill 候选（同类提问≥{} 次）".format(cfg["skill_candidate_n"]), ""]
    md += ["- {}「{}」（{}）：{} 次".format(r["candidate_id"], r["name"], r["category"], r["count"])
           for r in lines if r["kind"] == "skill_candidate"] or ["无。"]
    md += ["", "口径：完整度由 score_prompt.py 打分，标准化前取首次打分，标准化后取归档时打分；平均问询轮数只算需要问询的提问。"]
    return "\n".join(md) + "\n"


def main():
    parser = argparse.ArgumentParser(description="生成使用报告：--month 2026-12，或 --from 和 --to 指定日期")
    parser.add_argument("--month", help="月份，如 2026-12")
    parser.add_argument("--from", dest="start", help="起始日期，如 2026-12-08")
    parser.add_argument("--to", dest="end", help="结束日期（含），如 2026-12-14")
    parser.add_argument("--out", help="输出目录，默认本地库 reports")
    st.add_home(parser)
    args = parser.parse_args()
    if not args.month and not (args.start and args.end):
        parser.error("需要 --month，或同时给 --from 和 --to")
    try:
        home = st.home_dir(args.home)
        cfg = st.load_config(home)
        start, end, label = period(args)
        lines = build(home, cfg, start, end, label)
        out = Path(args.out) if args.out else home / "reports"
        jl = out / "ai-steward-{}.jsonl".format(label)
        st.write_text(jl, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in lines))
        md = out / "使用报告-{}.md".format(label)
        text = markdown(lines, cfg)
        st.write_text(md, text)
        print(text)
        print("已写入 {} 和 {}".format(md, jl))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
