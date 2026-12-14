"""读取工厂格式的评测题与失败证据。"""
import argparse
import json
from pathlib import Path
import re
import sys
sys.dont_write_bytecode = True
from runner import check_rules, digest, encode, nonempty, require, unique


def rows(path):
    if path is None:
        return
    for i, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if line.strip():
            try:
                row = json.loads(line, object_pairs_hook=unique)
                require(isinstance(row, dict), "需要 JSON 对象")
                yield row
            except ValueError as exc:
                raise ValueError(f"{path} 第 {i} 行：{exc}") from exc


def originals(skill):
    text = (skill / "evals/cases.md").read_text(encoding="utf-8-sig")
    result = []
    table = False
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            table = False
            continue
        values = [x.strip().replace(r"\|", "|") for x in
                  re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if values[:3] == ["日期", "模型", "用例"]:
            table = "log"
        elif table == "log":
            continue
        elif "输入" in values and any(re.search("期望|预期", x) for x in values):
            labels = ("输入", "期望|预期", "不合格|失败表现")
            require(all(sum(bool(re.search(p, x)) for x in values) == 1 for p in labels),
                    "评测表缺列或列名有歧义")
            cols = [next(i for i, v in enumerate(values) if re.search(p, v)) for p in labels]
            width, table = len(values), True
        elif table and not all(re.fullmatch(r":?-+:?", x) for x in values):
            require(len(values) == width, "评测表列数错误：" + line)
            result.append([values[i] for i in cols])
        elif not table:
            raise ValueError("未识别的评测表：" + line)
    pattern = r"(?m)^[ \t]*(?:(?:[-*+]|\d+[.)、])[ \t]+)?(?:\*\*)?(输入|期望要点|期望|预期要点|预期|不合格的?表现|失败表现)(?:\*\*)?[:：](?:\*\*)?"
    for block in re.split(r"(?m)^#{1,6}[ \t]+", text):
        parts = re.split(pattern, block)
        if len(parts) == 1:
            prose = "\n".join(line for line in block.splitlines() if not line.lstrip().startswith("|"))
            looks_like_case = (re.search(r"输入(?:\*\*)?[ \t]*[:：]", prose)
                               and re.search(r"期望|预期", prose))
            require(not looks_like_case and not re.match(r"(?:[A-Z]\d+|用例\s*\d+)", block),
                    "无法解析用例 " + block[:60])
            continue
        if len(parts) == 3 and "脚本层自测" in parts[0]:
            result.append([parts[0].strip(), parts[2].strip(), "任一命令结果偏离期望"])
            continue
        require(len(parts) == 7 and parts[1] == "输入" and parts[3].startswith(("期望", "预期"))
                and parts[5].startswith(("不合格", "失败")), "用例字段或顺序异常：" + parts[0][:60])
        result.append([x.strip() for x in parts[2::2]])
    require(result and all(all(row) for row in result), "原评测为空或字段缺失")
    return [{"id": f"E{i:03}", "input": a, "expected": b, "reject": c}
            for i, (a, b, c) in enumerate(result, 1)]


def signals(args, skill):
    logs = args.metrics or skill / ".skill-metrics"
    if args.metrics:
        require(any((logs / x).is_file() for x in ("usage.jsonl", "eval.jsonl")), "未找到指定日志")
    usage, evaluations = logs / "usage.jsonl", logs / "eval.jsonl"
    seen = {}
    for row in rows(usage if usage.exists() else None):
        if row.get("skill") != skill.name:
            continue
        key = row.get("run_id") or digest(row)[:16]
        require(key not in seen or seen[key] == row, "使用编号冲突 " + key)
        seen[key] = row
        if row.get("accepted") in ("否", "未采纳", "返工", False) or row.get("rework") is True or (
                row.get("status") in ("返工", "未采纳")):
            yield "usage", key, row
    latest = {}
    for row in rows(evaluations if evaluations.exists() else None):
        if row.get("skill") == skill.name:
            latest[(row["batch"], row["case"])] = row
    for (batch, case), row in latest.items():
        if row["result"] == "不通过":
            yield "eval", f"{batch}/{case}", row
    for row in rows(args.feedback):
        if row.get("skill", skill.name) == skill.name:
            if "feedback" in row and not row.get("expected"):
                row["expected"] = row["feedback"]
            yield "feedback", row.get("ref") or digest(row)[:16], row
    if args.steward:
        require(skill.name == "ai-steward", "管家归档仅能作为管家本身的证据")
        events = args.steward / "events.jsonl"
        ratings = {e["record_id"]: e["value"] for e in rows(events if events.exists() else None)
                   if e.get("type") == "rate"}
        for row in rows(args.steward / "records.jsonl"):
            rating = ratings.get(row["id"], row.get("satisfaction"))
            if row.get("choice") == "放弃" or rating in (1, 2):
                yield "steward", row["id"], {"input": row["raw"], "actual": row["prompt"]}


def collect(args, skill, library):
    info = {}
    for row in rows(args.details):
        key = (row["source"], row["ref"])
        require(key not in info, "补录表编号重复 " + str(key))
        info[key] = row
    known = {row["id"]: row for row in rows(library if library.exists() else None)}
    old = len(known)
    pending = {}
    fields = ("input", "actual", "expected", "failure_type")
    for source, ref, row in signals(args, skill):
        require(nonempty(ref), "缺来源编号")
        row = dict(row, **info.get((source, ref), {}))
        case = {k: row.get(k, "") for k in fields}
        case.update(source=source, ref=ref)
        case["id"] = "F" + digest([skill.name, source, ref])[:16]
        if case["id"] in known and not (source, ref) in info and source != "feedback":
            continue
        if not all(nonempty(case[k]) for k in fields):
            pending[(source, ref)] = case
            continue
        check_rules(row.get("rules", {}))
        case["rules"] = row.get("rules", {})
        case["reject"] = row.get("reject", "")
        require(isinstance(case["reject"], str), "reject 应为字符串")
        require(case["id"] not in known or known[case["id"]] == case, "编号冲突，禁止覆盖 " + ref)
        known[case["id"]] = case
    print(f"新增 {len(known)-old}，累计 {len(known)}，待补 {len(pending)}")
    return list(known.values()), list(pending.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只读预览被测技能的评测题及顺序编号")
    parser.add_argument("skill", type=Path)
    print(encode(originals(parser.parse_args().skill)))
