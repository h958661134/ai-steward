"""标准化 prompt：check 打分并给出下一步，ask 把 问询.md 排成发给用户的消息，answer 解析用户回复并记账，
assume 写假设，render 生成 prompt.md。工作目录里需有 原话.txt 和 槽位.md。
问询默认快速模式：一次列出全部缺项，每项带推荐答案，最多 2 轮；深度模式一次一问，最多 5 轮。"""
import argparse
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import steward as st  # noqa: E402
import digest  # noqa: E402
import recommend  # noqa: E402

ACCEPT = {"按推荐", "推荐", "好", "好的", "可以", "行", "是", "是的", "对", "嗯", "同意", "yes", "y", "ok",
          "全按推荐", "都按推荐", "全部按推荐", "按推荐来", "都可以", "全部同意", "没问题"}
SKIP = {"跳过", "不知道", "不清楚", "你定", "都行", "随意"}
STOP = ("直接做", "别问了", "不用问了", "先这样", "就这样", "直接开始", "开始吧", "不要再问")
VAR = re.compile(r"\{[^{}\s]{1,20}\}")
NUM = re.compile(r"^\s*(?:Q|q|第)?\s*(\d{1,2})\s*(?:题)?\s*(?:[、.．:：)）]\s*|\s+)(.*)$", re.S)


def load(work):
    draft = st.read_json(work / "draft.json")
    if draft is None:
        raise ValueError("{} 下没有 draft.json，先执行 steward.py session".format(work))
    raw_file = work / "原话.txt"
    if not raw_file.is_file() or not raw_file.read_text(encoding="utf-8-sig").strip():
        raise ValueError("请先把用户原话写入 {}".format(raw_file))
    draft["raw"] = raw_file.read_text(encoding="utf-8-sig").strip()
    parsed = st.parse_slot_file((work / "槽位.md").read_text(encoding="utf-8-sig"))
    draft["slots"] = {k: (parsed.get(k) or [""])[-1] for k in st.SLOTS}
    amb = []
    for line in parsed.get("歧义", []):
        parts = re.split(r"[｜|]", line, 1)
        if len(parts) == 2 and parts[0].strip() in st.SLOTS:
            amb.append({"slot": parts[0].strip(), "issue": parts[1].strip()})
    draft["ambiguities"] = amb
    tags = [t.strip() for line in parsed.get("标签", []) for t in re.split(r"[,，、]", line) if t.strip()]
    if tags:
        draft["tags"] = tags
    draft.setdefault("mode", "fast")
    return draft


def save(work, draft):
    st.write_json(work / "draft.json", draft)
    st.write_text(work / "槽位.md", st.slot_file_text(draft["slots"], draft["ambiguities"], draft.get("tags", [])))


def rounds_done(draft):
    return max((q["round"] for q in draft["qa"]), default=0)


def max_rounds(draft, cfg):
    if draft.get("once"):
        return 1
    return cfg["grill_max_rounds_deep"] if draft.get("mode") == "deep" else cfg["grill_max_rounds_fast"]


def evaluate(draft, cfg):
    clarified = {q["slot"] for q in draft["qa"] if q["adopted"] in ("推荐", "假设")}
    declared = {a["slot"] for a in draft["ambiguities"]}
    rows, score, extra = [], 0.0, []
    for name in st.SLOTS:
        value = draft["slots"].get(name, "") or ""
        if st.is_empty(value):
            state, credit = "缺失", 0.0
        elif value.startswith(st.INFER):
            state, credit = "推断", 0.5
        elif value.startswith(st.ASSUME):
            state, credit = "假设", 0.5
        else:
            state, credit = "明确", 1.0
        asked = [q for q in draft["qa"] if q["slot"] == name]
        probe = asked[-1]["reply"] if asked and asked[-1]["adopted"] == "自定义" else value
        words = [] if name in clarified or state in ("缺失", "假设") else [w for w in cfg["vague_words"] if w in probe]
        if words:
            extra.append({"slot": name, "issue": "含模糊词：" + "、".join(words)})
            credit, state = min(credit, 0.5), state + "＋模糊"
        holes = sorted(set(VAR.findall(value)))
        if holes:
            extra.append({"slot": name, "issue": "模板变量未填：" + "、".join(holes)})
            credit, state = min(credit, 0.5), state + "＋变量未填"
        if name in declared:
            credit, state = min(credit, 0.5), state + "＋歧义"
        score += st.WEIGHTS[name] * credit
        rows.append((name, name in st.REQUIRED, state, st.WEIGHTS[name] * credit))
    score = int(round(score))
    amb = draft["ambiguities"] + extra
    queue, seen = [], set()

    def push(slot, reason, key):
        if slot not in seen:
            seen.add(slot)
            queue.append({"slot": slot, "reason": reason, "key": key})
    ordered = sorted(rows, key=lambda r: -st.WEIGHTS[r[0]])
    for name, required, state, _ in ordered:
        if required and state.startswith("缺失"):
            push(name, "必填缺失", True)
    for item in amb:
        push(item["slot"], item["issue"], item["slot"] in st.REQUIRED)
    for name, required, state, _ in ordered:
        if required and state.startswith("推断"):
            push(name, "必填仅为推断，请确认", False)
    for name, required, state, _ in ordered:
        if not required and state.startswith("缺失") and score < cfg["pass_score"] and draft.get("mode") == "deep":
            push(name, "选填缺失且总分未及格", False)
    missing = [r[0] for r in rows if r[1] and r[2].startswith("缺失")]
    # 推断不能把尚未收到的材料说成已经在手。
    if re.search(r"^【推断】.*(?:已提供|已收到|已上传|已附上)", draft["slots"].get("输入材料", "")):
        for item in queue:
            if item["slot"] == "输入材料":
                item["key"] = True
    grill = bool(any(q["key"] for q in queue) or amb or score < cfg["pass_score"])
    if draft.get("mode") != "deep" and rounds_done(draft) >= 1:
        queue = [q for q in queue if q["key"]]
        grill = bool(queue)
    return {"score": score, "rows": rows, "queue": queue, "missing": missing, "ambiguities": amb, "grill": grill}


def report(work, draft, cfg, result):
    done, cap = rounds_done(draft), max_rounds(draft, cfg)
    mode = "深度" if draft.get("mode") == "deep" else "快速"
    print("工作目录：{}".format(work))
    print("完整度分 {}/100（及格线 {}），{}模式，已问 {}/{} 轮".format(result["score"], cfg["pass_score"], mode, done, cap))
    print("| 槽位 | 必填 | 状态 | 得分 |\n|---|---|---|---:|")
    for name, required, state, got in result["rows"]:
        print("| {} | {} | {} | {:g}/{} |".format(name, "是" if required else "否", state, got, st.WEIGHTS[name]))
    if result["ambiguities"]:
        print("歧义：" + "；".join("{}（{}）".format(a["slot"], a["issue"]) for a in result["ambiguities"]))
    left = [q["slot"] for q in result["queue"] if q["key"] or q["reason"] == "必填缺失"]
    if draft.get("stopped"):
        print("NEXT=STOP_USER 用户已叫停问询。" + ("请用 assume 为这些槽位写假设：" + "、".join(left) if left else "可以 render。"))
    elif not result["grill"] or not result["queue"]:
        print("NEXT=READY 可以 render，交用户确认。")
    elif done >= cap:
        print("NEXT=STOP_CAP 已到轮数上限。" + ("请用 assume 为这些槽位写假设：" + "、".join(left) if left else "可以 render。"))
    else:
        ask = result["queue"] if draft.get("mode") != "deep" else result["queue"][:1]
        print("NEXT=GRILL round={} slots={}".format(done + 1, ",".join(q["slot"] for q in ask)))
        for i, q in enumerate(ask, 1):
            print("- Q{}｜{}｜原因：{}".format(i, q["slot"], q["reason"]))
        print("请在 问询.md 为上面每个槽位写一行：Q序号｜槽位｜问题｜推荐答案，然后执行 ask。")


def checkpoint(work, draft, cfg):
    result = evaluate(draft, cfg)
    done = rounds_done(draft)
    hist = draft["score_history"]
    if hist and hist[-1]["round"] == done:
        hist[-1]["score"] = result["score"]
    else:
        hist.append({"round": done, "score": result["score"], "time": st.stamp()})
    draft["last_queue"] = [q["slot"] for q in result["queue"]] if result["grill"] else []
    save(work, draft)
    report(work, draft, cfg, result)
    return result


def context(args):
    work = Path(args.work).resolve()
    home = st.home_dir(args.home)
    return work, st.load_config(home), load(work)


def cmd_check(args):
    work, cfg, draft = context(args)
    if args.deep:
        draft["mode"] = "deep"
    checkpoint(work, draft, cfg)


def parse_questions(work):
    path = work / "问询.md"
    if not path.is_file():
        raise ValueError("请先写 {}，每行：Q序号｜槽位｜问题｜推荐答案".format(path))
    rows = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        parts = [p.strip() for p in re.split(r"[｜|]", line.strip().lstrip("-* "))]
        if len(parts) >= 4 and re.fullmatch(r"[Qq]?\d+", parts[0]):
            rows.append({"slot": parts[1], "question": parts[2], "recommend": "｜".join(parts[3:])})
    return rows


def cmd_ask(args):
    work, cfg, draft = context(args)
    rows = parse_questions(work)
    queue = draft.get("last_queue") or []
    if not queue:
        raise ValueError("当前不需要问询，先执行 check 看 NEXT")
    if draft.get("stopped") or rounds_done(draft) >= max_rounds(draft, cfg):
        raise ValueError("已到轮数上限，请用 assume 写假设")
    want = queue[:1] if draft.get("mode") == "deep" else queue
    errors = [r["slot"] + " 不是槽位名" for r in rows if r["slot"] not in st.SLOTS]
    errors += ["{} 缺推荐答案".format(r["slot"]) for r in rows if not r["recommend"]]
    got = [r["slot"] for r in rows]
    if sorted(got) != sorted(want):
        errors.append("问询.md 的槽位 {} 与待问 {} 不一致".format("、".join(got) or "（空）", "、".join(want)))
    if errors:
        raise ValueError("；".join(errors))
    draft["pending"] = rows
    st.write_json(work / "draft.json", draft)
    r, cap = rounds_done(draft) + 1, max_rounds(draft, cfg)
    print("为了把 prompt 写准，还差 {} 处信息（第 {}/{} 轮），每题附推荐答案：".format(len(rows), r, cap))
    for i, row in enumerate(rows, 1):
        print("{}.【{}】{}\n   推荐：{}".format(i, row["slot"], row["question"], row["recommend"]))
    if len(rows) > 1:
        print("回复「全按推荐」即可。修改请写「题号 答案」，多题用分号或换行分隔，未提到的按推荐处理。"
              "「1 跳过」表示第一题暂用假设，「直接做」停止提问。")
    else:
        print("回复「按推荐」采纳；写别的就按你写的；「跳过」按推荐先做并标为假设；「直接做」不再追问。")


def is_accept(text):
    plain = re.sub(r"\s+", "", text).strip("。！!.，,").lower()
    plain = re.sub(r"^(?:嗯|啊|哦|好的?|行|ok)[，,]?(?=.)", "", plain)
    plain = re.sub(r"^(?:其他|其余|剩下的?|剩余|别的)?的?(?:都|全部?|也)?", "", plain)
    return plain in ACCEPT or text.strip().lower() in ACCEPT


def is_stop(text):
    return text.strip(" \t\n。！!.，,") in STOP


def judge(text, recommend):
    plain = text.strip().strip("。！!. ，,").lower()
    if is_stop(text):
        return "停止", st.ASSUME + recommend
    if is_accept(text):
        return "推荐", recommend
    if plain in SKIP:
        return "假设", st.ASSUME + recommend
    return "自定义", None


def keep_old(old, value, recommend):
    """原槽位已有明确内容、推荐答案只是澄清片段（与原值字面重合不足 30%）时，合并而不覆盖，防止丢掉原意。"""
    if st.is_empty(old) or old.startswith((st.INFER, st.ASSUME)) or "（用户补充：" in value or value != recommend and \
            not value.startswith(st.ASSUME):
        return value
    told = st.tokens(old)
    if told and len(told & st.tokens(recommend)) / len(told) < 0.3:
        prefix = st.ASSUME if value.startswith(st.ASSUME) else ""
        return "{}{}（澄清：{}）".format(prefix, old, recommend)
    return value


def cmd_answer(args):
    work, cfg, draft = context(args)
    rows = draft.get("pending") or []
    if not rows:
        raise ValueError("没有待回答的问题，先执行 ask")
    reply = args.reply.strip()
    if not reply.strip("；;，,。 \n"):
        raise ValueError("未收到回答，保留原问题")
    answers, loose = {}, []
    lead = r"(?:但是?|另外|其中|只是|不过)"
    pieces = re.split(r"[；;\n]|[，,。]\s*(?=" + lead + r"?\s*(?:Q|q|第)?\d{1,2}\s*题?\s*[、.．:：)）\s])"
                      r"|[，,。]\s*(?=(?:其他|其余|剩下|剩余|别的))", reply)
    pieces = [re.sub(r"^\s*" + lead + r"\s*", "", p) for p in pieces if p.strip()]
    # 数字和空格属于正文。只兼容旧式尾部明确的“3 跳过”等控制词。
    pieces = [part for p in pieces for part in re.split(r"\s+(?=\d{1,2}\s+(?:跳过|按推荐)$)", p.strip())]
    for piece in pieces:
        m = NUM.match(piece)
        if m:
            n = int(m.group(1))
            value = re.sub(r"^(?:改成|改为|换成|就用)\s*", "", m.group(2).strip())
            if n in answers or not 1 <= n <= len(rows) or not value:
                raise ValueError("题号重复、越界或答案为空，未写入任何回答")
            answers[n] = value
        else:
            loose.append(piece.strip())
    stop = any(is_stop(p) for p in loose + list(answers.values()))
    custom = [p for p in loose if not is_accept(p) and not is_stop(p)]
    if custom:
        if len(rows) == 1 and not answers:
            answers[1] = " ".join(custom)
        else:
            raise ValueError("这些回复对应不上题号：{}。请把用户回复按「题号 答案」改写格式（不改内容）后重跑 answer".format(
                "；".join(custom)))
    rnd = rounds_done(draft) + 1
    banned = recommend.exclusions(reply)
    if banned:
        previous = draft["slots"].get("不要做的事", "")
        limits = [] if st.is_empty(previous) else [previous]
        draft["slots"]["不要做的事"] = "；".join(limits + ["不用 " + word for word in banned])
    for i, row in enumerate(rows, 1):
        if i in answers:
            adopted, value = judge(answers[i], row["recommend"])
            if value is None:
                old = draft["slots"].get(row["slot"]) or ""
                plain = st.is_empty(old) or old.startswith((st.INFER, st.ASSUME))
                value = answers[i] if plain else "{}（用户补充：{}）".format(old, answers[i])
        elif stop:
            adopted, value = "停止", st.ASSUME + row["recommend"]
        else:
            adopted, value = "推荐", row["recommend"]
        value = keep_old(draft["slots"].get(row["slot"]) or "", value, row["recommend"])
        # 用工具的要求不是源码，覆盖范围也不是输出形式。保留原话，交给下一轮澄清。
        if adopted == "自定义" and row["slot"] == "输入材料" and re.fullmatch(
                r"(?:不用|禁止|不使用|不要用|使用|用)\s*[a-zA-Z][\w+-]*", answers[i], re.ASCII):
            value, adopted = "", "冲突"
        if adopted == "自定义" and row["slot"] == "输出格式" and re.fullmatch(
                r"只(?:测|覆盖|验证)[^，。；]+", answers[i]):
            value, adopted = "", "冲突"
        if adopted != "自定义" and any(word.lower() in value.lower() for word in banned):
            value, adopted = "", "冲突"
        draft["slots"][row["slot"]] = value
        if value.startswith(st.ASSUME):
            draft["assumptions"].append({"slot": row["slot"], "value": row["recommend"]})
        draft["ambiguities"] = [a for a in draft["ambiguities"] if a["slot"] != row["slot"]]
        draft["qa"].append({"round": rnd, "slot": row["slot"], "question": row["question"],
                            "recommend": row["recommend"], "reply": answers.get(i, reply if stop else "（按推荐）"),
                            "adopted": adopted, "time": st.stamp()})
        print("第 {} 轮 Q{} {} → {}".format(rnd, i, row["slot"], adopted))
    draft["stopped"] = draft.get("stopped") or stop
    draft["pending"] = []
    if draft["stopped"] or rnd >= max_rounds(draft, cfg):
        for item in evaluate(draft, cfg)["queue"]:
            if not item["key"]:
                continue
            name = item["slot"]
            current = draft["slots"][name]
            value = "待补充" if st.is_empty(current) or VAR.search(current) else current
            draft["slots"][name] = st.ASSUME + value
            draft["assumptions"].append({"slot": name, "value": value})
            draft["ambiguities"] = [a for a in draft["ambiguities"] if a["slot"] != name]
        for name, value in draft["slots"].items():
            if VAR.search(value):
                draft["slots"][name] = st.ASSUME + VAR.sub("待补充", value)
    checkpoint(work, draft, cfg)


def cmd_assume(args):
    work, cfg, draft = context(args)
    if args.slot not in st.SLOTS:
        raise ValueError("槽位只能是：" + "、".join(st.SLOTS))
    draft["slots"][args.slot] = st.ASSUME + args.value
    draft["assumptions"].append({"slot": args.slot, "value": args.value})
    draft["ambiguities"] = [a for a in draft["ambiguities"] if a["slot"] != args.slot]
    print("已把 {} 写成假设".format(args.slot))
    checkpoint(work, draft, cfg)


def render_text(draft, result, work):
    if draft.get("pending") or result["missing"] or any(q["key"] for q in result["queue"]):
        raise ValueError("仍有未答问题或必填项未确认，请按 check 结果处理")
    if any(VAR.search(v) for v in draft["slots"].values()):
        raise ValueError("模板变量未填，请先补全")
    if draft.get("template_id") and recommend.restricted(draft["raw"]):
        raise ValueError("原话有明确限制，请放弃模板并按原话重新拆槽")
    prohibited = set(recommend.exclusions((draft["raw"] + "\n" + draft["slots"].get("不要做的事", "")).lower()))
    for key, value in draft["slots"].items():
        remaining = prohibited.difference(recommend.exclusions(value.lower()))
        if key != "不要做的事" and any(word in value.lower() for word in remaining):
            raise ValueError("{} 与本次禁令冲突，请按用户要求重写".format(key))
    card = digest.verified_card(work, draft)
    score = result["score"]
    tpl = (st.SKILL_ROOT / "templates/prompt.md").read_text(encoding="utf-8-sig")
    notes = ["- {}：{}".format(n, draft["slots"].get(n, "")) for n in st.SLOTS
             if (draft["slots"].get(n) or "").startswith((st.INFER, st.ASSUME))]
    fill = {"{score}": str(score), "{rounds}": str(rounds_done(draft)),
            "{template}": draft.get("template_id") or "无", "{假设}": "\n".join(notes) or "无"}
    for name in st.SLOTS:
        value = draft["slots"].get(name, "")
        fill["{" + name + "}"] = "（未提供）" if st.is_empty(value) else value
    for key, value in fill.items():
        tpl = tpl.replace(key, value)
    if card:
        tpl = tpl.rstrip() + "\n\n## 附：关键信息卡（由原始材料提炼，出处编号对应材料段落）\n\n" + \
              card.strip() + "\n"
    return tpl


def cmd_render(args):
    work, cfg, draft = context(args)
    result = evaluate(draft, cfg)
    text = render_text(draft, result, work)
    out = Path(args.out) if args.out else work / "prompt.md"
    st.write_text(out, text)
    draft["rendered_path"] = str(out.resolve())
    st.write_json(work / "draft.json", draft)
    print(text)
    print("\n已写入 {}（完整度 {}/100）".format(out, result["score"]))


def main():
    parser = argparse.ArgumentParser(description="标准化 prompt：check 打分并给出 NEXT，ask 生成问询消息，"
                                                 "answer 解析用户回复，assume 写假设，render 生成 prompt.md")
    sub = parser.add_subparsers(dest="cmd", required=True)
    helps = {"check": "读 槽位.md 打完整度分，输出 NEXT=READY/GRILL/STOP_USER/STOP_CAP",
             "ask": "校验 问询.md 并打印发给用户的问询消息", "answer": "解析用户对本轮问询的回复并更新槽位",
             "assume": "把某槽位写成【假设】", "render": "生成标准化 prompt"}
    funcs = {"check": cmd_check, "ask": cmd_ask, "answer": cmd_answer, "assume": cmd_assume, "render": cmd_render}
    for name, func in funcs.items():
        p = sub.add_parser(name, help=helps[name])
        p.add_argument("work", help="steward.py session 打印的工作目录")
        st.add_home(p)
        if name == "check":
            p.add_argument("--deep", action="store_true", help="改用深度问询：一次一问，最多 5 轮")
        if name == "answer":
            p.add_argument("--reply", required=True, help="用户回复原文")
        if name == "assume":
            p.add_argument("--slot", required=True, help="槽位")
            p.add_argument("--value", required=True, help="假设内容，不带【假设】前缀")
        if name == "render":
            p.add_argument("--out", help="输出文件，默认工作目录 prompt.md")
        p.set_defaults(func=func)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, "错误：{}\n".format(exc))


if __name__ == "__main__":
    main()
