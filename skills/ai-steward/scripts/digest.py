"""关键信息提炼的确定性部分。
prep：长材料分段编号、折叠重复、抽数字/日期/版本/编号/角色，并标出结论、待决、行动线索，压缩后再交给模型。
verify：核对模型写的 关键信息卡.md，每条都要有出处编号，数字、编号、引号原文都必须能在出处段落里找到。"""
import argparse
import hashlib
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402

SECTIONS = ["结论或目的", "关键事实", "数字和约束", "待决问题", "行动项"]
LOG_LINE = re.compile(r"\d{1,2}:\d{2}:\d{2}|\b(?:ERROR|WARN|INFO|DEBUG|FATAL|Exception|Error)\b|^\s*at\s|"
                      r"^\s*[EWIDF]/|hilog|Caused by", re.I)
PATTERNS = [
    ("日期", r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?|\d{1,2}月\d{1,2}[日号]|(?:下|本|上)?(?:周|星期)[一二三四五六日天]"),
    ("时间", r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)"),
    ("版本", r"(?<![\w.])[vV]?\d+\.\d+(?:\.\d+)+(?![\w.])|API\s?\d{1,2}\b"),
    ("编号", r"\b[A-Z][A-Z0-9]{1,9}-\d{1,8}\b|\bDTS\d{6,}\b|(?<![\w#])#\d{2,7}\b|错误码\s*[:：]?\s*\d{3,9}|"
             r"\b(?:code|errno|errCode)\s*[:=]\s*-?\d+\b|\b[0-9a-f]{8,40}\b"),
    ("数量", r"(?<![\w.])-?\d+(?:\.\d+)?\s?(?:%|％|ms|毫秒|秒|s\b|分钟|min\b|小时|h\b|天|周|个月|月|年|MB|GB|KB|M\b|G\b|"
             r"万|亿|元|人天|人|次|个|行|条|页|fps|帧|倍|台|版)(?![\d日号])"),
    ("角色", r"@[\w一-鿿]{1,12}|(?:产品经理|项目经理|架构师|测试|开发|前端|后端|设计师|组长|主管|领导|客户|SE|PM|QA|TL|UX)"
             r"(?=[：:\s,，、的说负])|[一-鿿](?:工|总|经理|老师)(?=[：:\s,，、的说负])"),
]
CUES = [
    ("结论", r"结论|决定|确定|同意|定下|目的|目标是|最终|拍板|共识"),
    ("待决", r"待定|待确认|待讨论|TBD|是否|还没定|未定|有争议|需要确认|[?？]"),
    ("行动", r"负责|跟进|截止|deadline|TODO|Action|行动项|下一步|之前完成|前完成|请.{0,6}(?:提供|确认|输出|修改)"),
]


def split_long(text, limit=400):
    if len(text) <= limit:
        return [text]
    parts, buf = [], ""
    for piece in re.split(r"(?<=[。！？!?；;])", text):
        if buf and len(buf) + len(piece) > limit:
            parts.append(buf)
            buf = ""
        buf += piece
    return parts + ([buf] if buf else [])


def segment(text):
    """按行分段；只把硬换行折断的长句拼回去，空行、标题、列表项和日志行各自成段。"""
    segs, buf = [], ""
    for line in text.replace("\r\n", "\n").split("\n"):
        line = line.rstrip()
        if not line.strip():
            if buf:
                segs.append(buf)
            buf = ""
            continue
        starts_item = re.match(r"^\s*(?:>+\s*)?(?:[-*•]|\d+[.、)）]|[一二三四五六七八九十]+、|#)", line)
        if buf and not starts_item and not LOG_LINE.search(line) and not LOG_LINE.search(buf) and len(buf) >= 30 and \
                not re.search(r"[。！？.!?：:；;）)」”]$", buf):
            buf += line.strip()
            continue
        if buf:
            segs.append(buf)
        buf = line.strip()
    if buf:
        segs.append(buf)
    out = []
    for seg in segs:
        out.extend(split_long(seg))
    return out


def prep(text):
    segs = segment(text)
    seen, rows = {}, []
    for i, seg in enumerate(segs, 1):
        sid = "P{}".format(i)
        # 仅忽略邮件转引符，日志中的时间、状态、重试序号和延迟均有意义。
        key = seg if LOG_LINE.search(seg) else re.sub(r"^\s*>+\s*", "", seg)
        if key in seen:
            seen[key]["dups"].append(sid)
            rows.append({"id": sid, "text": seg, "dup_of": seen[key]["id"]})
            continue
        row = {"id": sid, "text": seg, "dup_of": None, "dups": []}
        seen[key] = row
        rows.append(row)
    entities = {}
    for row in rows:
        if row["dup_of"]:
            continue
        for kind, pat in PATTERNS:
            for m in re.finditer(pat, row["text"]):
                val = m.group(0).strip()
                entities.setdefault((kind, val), []).append(row["id"])
        row["cues"] = [name for name, pat in CUES if re.search(pat, row["text"], re.I)]
    return rows, entities


def cmd_prep(args):
    work = Path(args.work).resolve()
    src = Path(args.file) if args.file else work / "材料.txt"
    if not src.is_file():
        raise ValueError("找不到材料文件 {}。用户贴的材料请逐字写入工作目录 材料.txt，或用 --file 指向用户给的文件".format(src))
    text = src.read_text(encoding="utf-8-sig", errors="replace")
    rows, entities = prep(text)
    out = ["# 材料（已编号、折叠重复）", "", "来源：{}。引用时写段落编号，如〔P3〕。".format(src.name), ""]
    for row in rows:
        if row["dup_of"]:
            continue
        mark = "（同样内容另见 {}）".format("、".join(row["dups"][:8]) + ("等" if len(row["dups"]) > 8 else "")) if row["dups"] else ""
        cue = "〈{}〉".format("/".join(row["cues"])) if row["cues"] else ""
        out.append("[{}]{} {}{}".format(row["id"], cue, row["text"], mark))
    st.write_text(work / "材料-编号.md", "\n".join(out) + "\n")
    ent = ["# 实体清单（脚本抽取，供写“数字和约束”参考）", "", "| 类型 | 值 | 出现段落 |", "|---|---|---|"]
    for (kind, val), where in sorted(entities.items(), key=lambda kv: (kv[0][0], kv[1][0])):
        ent.append("| {} | {} | {} |".format(kind, st.cell(val, 40), "、".join(dict.fromkeys(where))))
    st.write_text(work / "实体.md", "\n".join(ent) + "\n")
    st.write_json(work / "segments.json", {"source": str(src.resolve()), "source_hash": fingerprint(text),
                                           "segments": [{"id": r["id"], "text": r["text"],
                                           "dup_of": r["dup_of"]} for r in rows]})
    kept = [r for r in rows if not r["dup_of"]]
    chars_out = sum(len(r["text"]) for r in kept)
    info = {"chars_in": len(text), "chars_out": chars_out, "segments": len(rows), "kept": len(kept),
            "folded": len(rows) - len(kept), "entities": len(entities)}
    draft_path = work / "draft.json"
    if draft_path.is_file():
        draft = st.read_json(draft_path)
        draft["digest"] = info
        draft["material_pasted"] = not args.file
        draft["card_verified"] = False
        st.write_json(draft_path, draft)
    print("原文 {} 字 → 编号后正文 {} 字（{:.0%}），共 {} 段，折叠重复 {} 段，实体 {} 个".format(
        info["chars_in"], chars_out, chars_out / max(info["chars_in"], 1), info["segments"], info["folded"],
        info["entities"]))
    for name in ("结论", "待决", "行动"):
        ids = [r["id"] for r in kept if name in r.get("cues", [])]
        print("{}线索段落：{}".format(name, "、".join(ids[:15]) or "无"))
    print("已写入 {}、{}。下一步：模型只读这两个文件，按 templates/key-card.md 写 关键信息卡.md，再执行 verify。".format(
        work / "材料-编号.md", work / "实体.md"))


CITE = re.compile(r"[\[〔【(（]\s*(P\d+(?:\s*[-~～]\s*P?\d+)?(?:\s*[、,，/]\s*P\d+(?:\s*[-~～]\s*P?\d+)?)*)\s*[\]〕】)）]")


def expand(spec):
    ids = []
    for part in re.split(r"[、,，/]", spec):
        m = re.match(r"\s*P(\d+)\s*(?:[-~～]\s*P?(\d+))?", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            ids += ["P{}".format(i) for i in range(a, min(b, a + 50) + 1)]
    return ids


def card_items(text):
    section, items, heads, filled = None, [], [], set()
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line == "# 关键信息卡" or re.fullmatch(r"<!--.*?-->", line):
            continue
        if line.startswith("## ") and line[3:] in SECTIONS:
            section = line[3:]
            heads.append(section)
            continue
        item = re.match(r"^\s*(?:[-*]|\d+[.、])\s+(.*)$", line)
        if not section or not item:
            items.append({"line": no, "section": "格式错误", "text": line})
            continue
        filled.add(section)
        if item.group(1).strip() not in ("无", "无。", "（无）"):
            items.append({"line": no, "section": section, "text": item.group(1).strip()})
    if heads != SECTIONS or filled != set(SECTIONS):
        items.append({"line": 0, "section": "格式错误", "text": "按模板保留五节，空节写“- 无”"})
    return items


NUMBER = re.compile(r"-?\d+(?:\.\d+)*(?:\s*(?:%|％|ms|毫秒|秒|s\b|分钟|min\b|小时|天|周|个月|月|年|日|"
                    r"MB|GB|KB|万|亿|元|人天|人|次|个|行|条|页|fps|帧|倍|台|版(?!本)|项|张))?")


def numbers(text):
    return [re.sub(r"\s+", "", x) for x in NUMBER.findall(text)]


def context_errors(body, source):
    """只检查可定位的字面冲突。语义仍需对照引文。"""
    if re.search(r"定稿|最终|冻结|已批准|已通过", body) and re.search(r"草案|初稿|旧版|早期安排|暂定", source) \
            and not re.search(r"定稿|最终|冻结|已批准|已通过", source):
        yield "草案或旧版不能作为定稿依据"
    for verb in re.findall(r"(?:不|未|禁止|不得|无需)([一-鿿]{2,8})", source):
        if re.search(r"(?<!不)(?<!未)(?<!禁止)(?<!不得)(?<!无需)" + verb, body):
            yield "核对否定含义：" + verb
    for owner in re.findall(r"(?:^|[，。；、])\s*([一-鿿A-Za-z]{1,12})(?=负责|[：:])", body):
        if owner not in source:
            yield "核对责任人：" + owner
    # 多数值同段时，不能把另一个分句的数字移到当前主体。
    if len(set(numbers(source))) > 1:
        for clause in re.split(r"[，,；;。\n]", body):
            m = re.search(r"([一-鿿]{3,})\s*(" + NUMBER.pattern + ")", clause)
            if not m:
                continue
            label = m[1][-5:]
            anchored = re.findall(re.escape(label) + r"\s*(" + NUMBER.pattern + ")", source)
            if anchored and numbers(m[2])[0] not in numbers(" ".join(anchored)):
                yield "核对主体与数值：" + m[0]


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def evidence(work):
    data = st.read_json(work / "segments.json")
    if not data or not data.get("source_hash"):
        raise ValueError("请先重新执行 prep")
    text = Path(data["source"]).read_text(encoding="utf-8-sig", errors="replace")
    if fingerprint(text) != data["source_hash"] or [(r["id"], r["text"]) for r in data["segments"]] != [
            ("P{}".format(i), seg) for i, seg in enumerate(segment(text), 1)]:
        raise ValueError("材料已变化，重新执行 prep 和 verify")
    card = (work / "关键信息卡.md").read_text(encoding="utf-8-sig")
    return data, card, fingerprint(card + "\0" + data["source_hash"])


def verified_card(work, draft):
    if not draft.get("digest") and not (work / "关键信息卡.md").exists() and not (work / "segments.json").exists():
        return ""
    data, card, stamp = evidence(work)
    if not draft.get("card_verified") or draft.get("card_hash") != stamp:
        raise ValueError("卡片或证据未核验或已变化，请重新执行 digest.py verify")
    return card


def facts_of(text):
    body = CITE.sub("", text)
    nums = numbers(body)
    quotes = re.findall(r"[「“\"]([^」”\"]{2,80})[」”\"]", body)
    ids = []
    for kind, pat in PATTERNS:
        if kind in ("编号", "版本", "角色", "日期"):
            ids += [m.group(0) for m in re.finditer(pat, body)]
    return nums, quotes, ids, body


def cmd_verify(args):
    work = Path(args.work).resolve()
    data, card, stamp = evidence(work)
    segs = {s["id"]: s["text"] for s in data["segments"]}
    items = card_items(card)
    present = {i["section"] for i in items}
    fails, warns, rows = 0, 0, []
    for item in items:
        problems, notes = [], []
        if item["section"] == "格式错误":
            problems.append("按五节模板逐行列出事实")
        cites = [m for m in CITE.findall(item["text"])]
        ids = [i for spec in cites for i in expand(spec)]
        if not ids or not item["text"].endswith(tuple("]〕】)）")) or not CITE.sub("", item["text"]).strip():
            problems.append("行末需要出处编号及对应事实")
        bad = [i for i in ids if i not in segs]
        if bad:
            problems.append("出处不存在：" + "、".join(bad))
        source = "\n".join(segs[i] for i in ids if i in segs)
        flat = re.sub(r"\s+", "", source)
        nums, quotes, codes, body = facts_of(item["text"])
        if ids and not bad:
            problems.extend(context_errors(body, source))
            miss = [n for n in nums if n not in numbers(source)]
            if miss:
                problems.append("数字在出处中找不到：" + "、".join(dict.fromkeys(miss)))
            miss = [q for q in quotes if re.sub(r"\s+", "", q) not in flat]
            if miss:
                problems.append("引号原文在出处中找不到：" + "、".join(miss))
            miss = [c for c in codes if c not in source]
            if miss:
                problems.append("编号、版本或人员在出处中找不到：" + "、".join(dict.fromkeys(miss)))
            tb, ts = st.tokens(body), st.tokens(source)
            overlap = len(tb & ts) / len(tb) if tb else 1
            if overlap < 0.2:
                problems.append("与出处字面重合 {:.0%}，请引用原句复核".format(overlap))
        fails += bool(problems)
        warns += bool(notes) and not problems
        rows.append((item["line"], item["section"], st.cell(item["text"], 40),
                     "不通过" if problems else ("提醒" if notes else "通过"), "；".join(problems + notes) or "—"))
    missing = [s for s in SECTIONS if s not in present]
    print("| 行 | 小节 | 内容 | 结果 | 说明 |\n|---:|---|---|---|---|")
    for row in rows:
        print("| {} | {} | {} | {} | {} |".format(*row))
    print("共 {} 条：不通过 {}，提醒 {}。空小节：{}".format(len(rows), fails, warns, "、".join(missing) or "无"))
    draft_path = work / "draft.json"
    draft = st.read_json(draft_path) if draft_path.is_file() else None
    if fails or not rows:
        print("NEXT=FIX 修正格式或对照原段更正问题项，未证实的关键结论标为待决，重跑 verify。")
        ok = False
    else:
        print("NEXT=OK 字面核对通过。交付前对照原段确认主体、否定、版本和终态。")
        ok = True
    if draft is not None:
        draft["card_verified"] = ok
        draft["card_hash"] = stamp if ok else None
        draft.setdefault("digest", {}).update(facts=len(rows), card_fail=fails, card_warn=warns)
        st.write_json(draft_path, draft)


def main():
    parser = argparse.ArgumentParser(description="关键信息提炼：prep 预处理长材料，verify 核对关键信息卡的出处")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prep", help="分段编号、折叠重复、抽实体")
    p.add_argument("work", help="工作目录")
    p.add_argument("--file", help="材料文件，默认工作目录 材料.txt")
    p.set_defaults(func=cmd_prep)
    p = sub.add_parser("verify", help="核对 关键信息卡.md 的出处")
    p.add_argument("work", help="工作目录")
    p.set_defaults(func=cmd_verify)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
