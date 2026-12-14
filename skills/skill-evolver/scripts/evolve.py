"""技能演进：只在本地工作区试验，显式确认后才写目标文档。"""
import argparse
from collections import Counter
from datetime import datetime
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

sys.dont_write_bytecode = True
import cases
import runner
from runner import digest, encode, load, nonempty, require

ROOT = Path(__file__).resolve().parents[1]
LINT = ROOT.parent / "skill-factory/scripts/lint_skill.py"
CAUSES = ("指令含糊", "缺判断规则", "缺反例", "脚本缺功能", "模板缺字段")
LIMIT = 40
SKIP = {".git", ".skill-metrics", "__pycache__"}


def write(path, content):
    """同目录原子替换，不跟随既有文件链接。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as f:
        tmp = Path(f.name)
        f.write(content if isinstance(content, bytes) else content.encode())
    try:
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def save(path, value):
    write(path, json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def lines(data):
    return "".join(encode(x) + "\n" for x in data)


def safe(p):
    s = p.lstat()
    require(not (stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400),
            f"拒绝链接或重解析点：{p}")
    require(stat.S_ISDIR(s.st_mode) or (stat.S_ISREG(s.st_mode) and s.st_nlink == 1),
            f"拒绝硬链接或特殊文件：{p}")


def walk(root, skip=True):
    safe(root)
    for p in sorted(root.iterdir()):
        if skip and p.name in SKIP:
            continue
        safe(p)
        if p.is_dir():
            yield from walk(p, skip)
        else:
            yield p


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def manifest(root):
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in walk(root)}


def editable(key):
    return key == "SKILL.md" or (
        re.fullmatch(r"(?:references|templates)/(?:[\w-]+/)*[\w.-]+\.(?:md|txt|json|csv|tsv|yaml|yml)", key)
        and not any(part.startswith(".") for part in key.split("/")))


def versioned(text):
    match = re.match(r"(\ufeff?---[ \t]*\n)(.*?)(\n---[ \t]*\n)", text, re.S)
    require(match, "缺标准文件头")
    header = match[2]
    versions = list(re.finditer(r"(?m)^([ ]*skill_version:[ \t]*)(['\"]?)(\d+(?:\.\d+)*)(\2)[ \t]*$", header))
    require(len(versions) == len(re.findall(r"(?m)^[ ]*skill_version:", header)) <= 1,
            "版本不唯一或格式不支持")
    flags = set(re.findall(r"--skill-version (\d+(?:\.\d+)*)\b", text))
    require(len(flags) <= 1, "主文件存在多个度量版本，请先人工统一")
    old = versions[0][3] if versions else next(iter(flags), "0")
    require(not flags or old in flags, "度量命令与 skill_version 不一致")
    parts = old.split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    new = ".".join(parts)
    if versions:
        v = versions[0]
        header = header[:v.start(3)] + new + header[v.end(3):]
    else:
        field = f'  skill_version: "{new}"'
        if re.search(r"(?m)^metadata:[ \t]*$", header):
            header = re.sub(r"(?m)^metadata:[ \t]*$", "metadata:\n" + field, header)
        else:
            require(not re.search(r"(?m)^metadata:", header), "metadata 须使用分行映射")
            header += "\nmetadata:\n" + field
    out = match[1] + header + text[match.end(2):]
    if flags:
        out = out.replace("--skill-version " + old, "--skill-version " + new)
    return old, new, out


def render(base, source, proposal, selected):
    """由结构化建议重建候选，不执行 diff 或从候选复制未知文件。"""
    require("stop" not in proposal, "反思请求中止，请先补证或拆分批次")
    require(proposal["cause"] in CAUSES and all(nonempty(proposal[k]) for k in ("why", "counterexample")),
            "需给出标准根因、原因解释与反证")
    edits = proposal["edits"]
    require(isinstance(edits, list), "edits 必须是数组")
    if proposal["cause"] == "脚本缺功能":
        require(not edits and nonempty(proposal["advice"]), "脚本缺口只能给建议")
        return None
    require(0 < len(edits) <= LIMIT, "建议数不在范围内")
    mapped = set()
    changes = {}
    for edit in edits:
        key = edit["path"]
        ids = edit["ids"]
        require(isinstance(ids, list) and ids and set(ids) <= selected, "每处编辑须引用本批失败编号")
        mapped.update(ids)
        require(isinstance(key, str) and key in source and editable(key), f"禁止编辑 {key}，脚本只能生成建议")
        a, b = edit["old"], edit["new"]
        require(nonempty(a) and isinstance(b, str) and a != b and "\r" not in a+b and "\0" not in a+b,
                "请用不同的 LF 文本及非空原文锚点")
        changes.setdefault(key, []).append((a, b))
    require(mapped == selected, "未覆盖全部选中案例，请缩小反思批次")
    changes.setdefault("SKILL.md", [])
    outputs, diff, cost = {}, "", 0
    for key, replacements in sorted(changes.items()):
        raw = (base / key).read_bytes()
        newline = "\r\n" if b"\r\n" in raw else "\n"
        before = raw.decode().replace(newline, "\n")
        require("\r" not in before and "\0" not in before and
                not (newline == "\r\n" and b"\n" in raw.replace(b"\r\n", b"")), "拒绝混合行尾或二进制")
        after = before
        spans = []
        for a, b in replacements:
            require(before.count(a) == 1, f"{key} 锚点缺失或不唯一")
            start = before.index(a)
            spans.append((start, start + len(a), b))
        end = len(before)
        for start, stop, replacement in sorted(spans, reverse=True):
            require(stop <= end, "编辑区域重叠")
            after = after[:start] + replacement + after[stop:]
            end = start
        require(nonempty(after) and (not replacements or before != after), "空白文件或无变化")
        if key == "SKILL.md":
            old, new, _ = versioned(before)
            v0, v1, after = versioned(after)
            require((v0, v1) == (old, new), "不能手改版本")
            metrics = "scripts/skill_metrics.py"
            if metrics in source and b"--skill-version" in (base / metrics).read_bytes():
                # 只补已知的工厂 log 命令，不触碰业务脚本或用户自定义参数。
                after = re.sub(r"(`python(?:3)?(?: -X utf8)? scripts/skill_metrics\.py log)\b([^`\n]*`)",
                               lambda m: m[0] if "--skill-version" in m[2] else
                               m[1] + " --skill-version " + new + m[2], after)
            names = re.findall(r"(?m)^name:[^\n]*", before)
            require(names and names == re.findall(r"(?m)^name:[^\n]*", after), "禁止改名")
        if key.endswith(".json"):
            json.loads(after.lstrip("\ufeff"), object_pairs_hook=runner.unique)
        patch = list(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                         "a/"+key, "b/"+key))
        cost += sum(line.startswith(("+", "-")) for line in patch[2:])
        diff += "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                        for line in patch)
        outputs[key] = after.replace("\n", newline).encode()
    require(cost <= LIMIT and sum(map(len, outputs.values())) <=
            sum((base / k).stat().st_size for k in outputs) + 8192,
            f"超出补丁限制（增删合计 {cost}/{LIMIT} 行，净增最多 8192 字节）")
    return outputs, diff, {"old": old, "new": new, "lines": cost}


def lint(skill):
    p = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(LINT), str(skill)],
                       capture_output=True, timeout=90)
    report = p.stdout.decode("utf-8")
    score = re.search(r"(?m)^\*\*总分 (\d+)/100\*\*", report)
    require(score and p.returncode in (0, 1) and "无法读取或非 UTF-8" not in report,
            "工厂 lint 不存在、版本不兼容或读取失败")
    return int(score[1]), report


def reflect(args, skill, folder, library):
    records = list(cases.rows(library))
    group = [c for c in records if c["failure_type"] == args.kind]
    if args.ids:
        group = [c for c in group if c["id"] in args.ids]
        require({c["id"] for c in group} == set(args.ids), "编号不存在或类型不符")
    require(0 < len(group) <= 8, "请选择同类型 1 至 8 例，使用 --ids 限定")
    source = manifest(skill)
    request = {
        "task": "reflect", "instruction": (ROOT / "references/reflect.md").read_text(encoding="utf-8"),
        "skill_text": (skill / "SKILL.md").read_text(encoding="utf-8-sig"),
        "failures": group, "files": [k for k in source if editable(k)]}
    for key in args.include or []:
        require(key in request["files"] and key != "SKILL.md", "只能补充目标中的参考或模板正文")
        request.setdefault("context", {})[key] = (skill / key).read_text(encoding="utf-8-sig")
    require(len(encode(request)) <= 60000, "反思材料超过 6 万字符，缩小批次或减少附件")
    folder.mkdir(parents=True)
    save(folder / "reflection.json", request)
    save(folder / "selection.json", {"trial": uuid.uuid4().hex,
                                     "source": digest(source), "library": digest(records),
                                     "ids": [c["id"] for c in group], "request": digest(request)})
    print(folder / "reflection.json")
    if args.command:
        with tempfile.TemporaryDirectory() as tmp:
            save(folder / "proposal.json", runner.invoke(args.command, request, tmp))


def build(skill, folder, library, proposal):
    source = manifest(skill)
    selection = load(folder / "selection.json")
    require(selection.get("trial"), "旧批次缺少独立标识，请换新批次重新反思和复测")
    records = list(cases.rows(library))
    request = load(folder / "reflection.json")
    require(digest(source) == selection["source"] and digest(records) == selection["library"]
            and selection["request"] == digest(request), "基线、案例库或反思材料已变，请重新反思")
    ids = selection["ids"]
    require(ids and [c["id"] for c in request["failures"]] == ids and
            all(c in records for c in request["failures"]), "选择不匹配")
    result = render(skill, source, proposal, set(ids))
    if result is None:
        return None
    outputs, diff, version = result
    after = dict(source)
    after.update({k: sha(v) for k, v in outputs.items()})
    suite = cases.originals(skill)
    for case in records:
        suite.append({k: case[k] for k in ("id", "input", "expected", "reject", "rules")})
    require(len({c["id"] for c in suite}) == len(suite), "题号重复")
    plan = {"run": folder.name, "trial": selection["trial"], "target": digest(str(skill)),
            "skill": skill.name, "base": digest(source), "candidate": digest(after),
            "version": version, "selected": ids, "proposal": digest(proposal), "cases": suite,
            "reflection": selection["request"], "library": selection["library"]}
    return plan, outputs, diff


def stage(args, skill, folder, library):
    require(not (folder / "plan.json").exists() and not (folder / "advice.json").exists(),
            "本批候选或建议已锁定，请换批次")
    proposal = load(args.proposal or folder / "proposal.json")
    result = build(skill, folder, library, proposal)
    save(folder / "proposal.json", proposal)
    if result is None:
        save(folder / "advice.json", {"ids": load(folder / "selection.json")["ids"], **proposal})
        print("脚本缺功能，仅生成 advice.json")
        return
    plan, outputs, diff = result
    for side in ("base", "candidate"):
        dest = folder / side / skill.name
        dest.mkdir(parents=True)
        for name in manifest(skill):
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(skill / name, path)
        if side == "candidate":
            for key, content in outputs.items():
                write(dest / key, content)
        require(digest(manifest(dest)) == plan[side], "拷贝不完整")
    write(folder / "patch.diff", diff)
    save(folder / "blank.json", runner.checklist(plan))
    save(folder / "plan.json", plan)
    print(f"候选已生成，{len(plan['cases'])} 题。人工模式请填 blank.json 副本。")


def verify(skill, folder, library):
    proposal = load(folder / "proposal.json")
    plan, outputs, diff = build(skill, folder, library, proposal)
    require(plan == load(folder / "plan.json") and (folder / "patch.diff").read_bytes() == diff.encode(),
            "计划或补丁已改动")
    for side in ("base", "candidate"):
        require(digest(manifest(folder / side / skill.name)) == plan[side], side + " 副本漂移")
    return plan, proposal, outputs


def run(args, plan, folder):
    require(not (folder / "outputs.json").exists(), "本批已有输出，请新建批次复测")
    if args.mode == "manual" and not args.outputs:
        require(not args.command and not args.judge, "导出清单时不执行命令")
        save(folder / "checklist.json", [{"id": c["id"], "input": c["input"]} for c in plan["cases"]])
        print("已导出 checklist.json。逐版执行并回填 blank.json 副本，再用 --outputs 导入。")
        return
    data = runner.execute(plan, folder, args.mode, args.outputs, args.command)
    _, queue = runner.evaluate(plan, data)
    save(folder / "outputs.json", data)
    save(folder / "judge.json", queue)
    save(folder / "grades.json", runner.judge(queue, None))
    if args.judge:
        save(folder / "grades.json", runner.judge(queue, args.judge))
    print(f"共 {2*len(plan['cases'])} 份，去重后语义判分 {len(queue)} 项。请核实 grades.json。")


def gate(plan, proposal, folder):
    data, grades = load(folder / "outputs.json"), load(folder / "grades.json")
    require(data["mode"] in ("manual", "command", "replay"), "未知模式")
    verdicts = runner.combine(plan, data, grades)
    regressions = [key for key, p in verdicts.items() if p["base"]["pass"] and not p["candidate"]["pass"]]
    fixed = [key for key, p in verdicts.items() if key in plan["selected"] and
             not p["base"]["pass"] and p["candidate"]["pass"]]
    scores = {}
    for side in ("base", "candidate"):
        scores[side], report = lint(folder / side / plan["skill"])
        write(folder / ("lint-" + side + ".md"), report)
    passed = not regressions and bool(fixed) and scores["candidate"] >= scores["base"]
    result = {"passed": passed, "mode": data["mode"], "batch": digest(plan), "evidence": digest(data),
              "scores": scores, "regressions": regressions, "fixed": fixed, "verdicts": verdicts}
    ticket = digest(result)[:16]
    v = plan["version"]
    title = "可合入（待人确认）" if passed else "拒绝合入"
    notice = "请复核模型、加载记录与实际产物，排除模拟结果。"
    if data.get("adapter") == "dsh":
        notice = "dsh 的 GLM 路由及事件字段待内网核实。最终文本不能证明技能加载或脚本成功。"
    elif data["mode"] == "replay":
        notice = "回放只验证所给证据，不能证明模型实测效果。"
    report = [f"# {plan['skill']} · {title}", "",
              f"批次 {plan['run']}，版本 {v['old']} → {v['new']}，增删 {v['lines']} 行，模式 {data['mode']}。",
              notice, "",
              f"根因｜{proposal['cause']} · {proposal['why']}",
              f"反证｜{proposal['counterexample']}", ""]
    for e in proposal["edits"]:
        report.append(f"- {e['path']} ← {', '.join(e['ids'])}")
    report += ["", f"- 原通过转失败 {len(regressions)} 项　{'、'.join(regressions)}",
               f"- 本批修复 {len(fixed)}/{len(plan['selected'])}　{'、'.join(fixed)}",
               f"- 工厂 lint {scores['base']} → {scores['candidate']}"]
    remaining = [k for k, p in verdicts.items() if not p["candidate"]["pass"] and k not in regressions]
    if remaining:
        report.append("- 两版均失败　" + "、".join(remaining))
    report += ["", f"共 {len(verdicts)} 题。逐题证据见 gate.json，改动见 patch.diff。"]
    if passed:
        report.append("人工审阅后确认码 " + ticket)
    return result, "\n".join(report) + "\n", ticket


def history(work):
    events = list(cases.rows(work / "history.jsonl")) if (work / "history.jsonl").exists() else []
    stack, prev = [], ""
    for e in events:
        require(e["parent"] == prev and e["hash"] == digest({k: v for k, v in e.items() if k != "hash"}),
                "版本链校验失败")
        if e["action"] == "merge":
            stack.append(e)
        else:
            require(e["action"] == "rollback" and stack and stack.pop()["hash"] == e["undo"],
                    "回滚记录异常")
        prev = e["hash"]
    return events, stack


def publish(skill, work, events, event, changes):
    current = manifest(skill)
    require(digest(current) == event["before"], "目标已变化")
    require(all(k in current and editable(k) for k in changes), "写入越界")
    prior = {k: (skill / k).read_bytes() for k in changes}
    event.update(time=datetime.now().astimezone().isoformat(timespec="seconds"),
                 parent=events[-1]["hash"] if events else "")
    event["hash"] = digest(event)
    chain = events + [event]
    log = "# " + skill.name + " 变更日志\n\n" + "\n".join(
        f"- {e['time']} {e['action']} {e['run']} · {e['from']} → {e['to']} · {e['cause']} · "
        f"{', '.join(e['ids'])} · {e['hash'][:12]}" for e in chain) + "\n"
    changelog = work / "CHANGELOG.md"
    backup = changelog.read_bytes() if changelog.exists() else b""
    pending = work / "pending-transaction.json"
    save(pending, event)
    changed = []
    try:
        for key, content in changes.items():
            require((skill / key).read_bytes() == prior[key], "文档被并发修改")
            write(skill / key, content)
            changed.append(key)
        require(digest(manifest(skill)) == event["after"], "写后校验失败")
        write(changelog, log)
        write(work / "history.jsonl", lines(chain))
    except Exception:
        for key in reversed(changed):
            write(skill / key, prior[key])
        write(changelog, backup)
        pending.unlink()
        raise
    pending.unlink()
    print(f"{event['action']} {event['from']} → {event['to']}，已更新 CHANGELOG.md")


def rollback(args, skill, work):
    events, stack = history(work)
    require(args.confirm == skill.name and stack, "回滚须确认目标名称且存在未撤销的合入")
    e = stack[-1]
    require(valid_id(e["run"]), "版本链批次名异常")
    base = work / "runs" / e["run"] / "base" / skill.name
    old = manifest(base)
    current = manifest(skill)
    require(digest(old) == e["before"] and digest(current) == e["after"] and old.keys() == current.keys(),
            "快照或现场与合入时不符，禁止覆盖")
    changes = {k: (base / k).read_bytes() for k in old if old[k] != current[k]}
    event = {"action": "rollback", "run": e["run"], "before": e["after"], "after": e["before"],
             "from": e["to"], "to": e["from"], "ids": e["ids"], "cause": e["cause"], "undo": e["hash"]}
    publish(skill, work, events, event, changes)


def valid_id(value):
    return re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", value) and not Path(value).is_reserved()


def dispatch(args, skill, work):
    binding = work / "target.json"
    if binding.exists():
        require(load(binding) == {"skill": str(skill)}, "工作区已绑定其他目标")
    else:
        require(args.action == "collect" and not any(p.name != ".lock" for p in work.iterdir()),
                "首次请用 collect 和独立空工作区")
        save(binding, {"skill": str(skill)})
    require(not (work / "pending-transaction.json").exists(), "上次发布中断，先按手册核查")
    library = work / "cases.jsonl"
    if args.action == "collect":
        ready, pending = cases.collect(args, skill, library)
        write(work / "pending.jsonl", lines(pending))
        write(library, lines(ready))
        print(dict(Counter(c["failure_type"] for c in ready)))
        return
    if args.action == "rollback":
        return rollback(args, skill, work)
    require(valid_id(args.run), "批次用小写字母、数字、短横或下划线，首位字母或数字")
    folder = work / "runs" / args.run
    if args.action in ("reflect", "gate", "merge"):
        events, _ = history(work)
        require(not events or events[-1]["after"] == digest(manifest(skill)),
                "目标与历史末版不符，请核查外部改动并按发布说明建立新基线")
    if args.action == "reflect":
        return reflect(args, skill, folder, library)
    if args.action == "stage":
        return stage(args, skill, folder, library)
    if args.action == "gate":
        require(not any(e["run"] == args.run for e in events), "已归档批次禁止重判")
        # 待核、输入损坏或基线漂移时，不能遗留同批的旧放行结论。
        for name in ("report.md", "gate.json"):
            if (folder / name).exists():
                (folder / name).unlink()
    plan, proposal, outputs = verify(skill, folder, library)
    if args.action == "run":
        return run(args, plan, folder)
    result, report, ticket = gate(plan, proposal, folder)
    if args.action == "gate":
        save(folder / "gate.json", result)
        write(folder / "report.md", report)
        print(report)
        return 0 if result["passed"] else 1
    require(result["passed"] and args.confirm == ticket, "门禁未通过或确认码不匹配")
    require(load(folder / "gate.json") == result and
            (folder / "report.md").read_bytes() == report.encode(), "须先生成并复核本轮报告")
    require(not any(e["run"] == args.run for e in events), "已发布过的批次不能重放")
    event = {"action": "merge", "run": args.run, "before": plan["base"], "after": plan["candidate"],
             "from": plan["version"]["old"], "to": plan["version"]["new"], "ids": plan["selected"],
             "cause": proposal["cause"], "ticket": ticket, "fixed": result["fixed"]}
    publish(skill, work, events, event, outputs)


def main():
    parser = argparse.ArgumentParser(description="本地技能自进化。先 collect，再 reflect / stage / run / gate，经人确认 merge。")
    parser.add_argument("--skill", type=Path, required=True, help="目标技能根目录")
    parser.add_argument("--work", type=Path, required=True, help="独立持久工作区，每个目标固定一处")
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("collect", help="合并失败证据并生成待补清单")
    p.add_argument("--metrics", type=Path, help="默认目标下 .skill-metrics")
    p.add_argument("--details", type=Path, help="按 source 与 ref 补录的 JSONL")
    p.add_argument("--feedback", type=Path, help="显式反馈 JSONL")
    p.add_argument("--steward", type=Path, help="仅目标 ai-steward 可选其归档目录")
    for name, help_text in [("reflect", "导出反思请求或调用本地命令"), ("stage", "在副本上生成补丁"),
                            ("run", "导出清单、导入两版输出或运行命令"), ("gate", "计算门禁，拒绝时退出 1"),
                            ("merge", "人工确认后发布"), ("rollback", "撤回最近一次有效合入")]:
        p = sub.add_parser(name, help=help_text)
        if name != "rollback":
            p.add_argument("run", help="唯一批次名，如 r1")
        if name == "reflect":
            p.add_argument("--kind", required=True, help="失败类型")
            p.add_argument("--ids", nargs="+", help="限定本批案例编号")
            p.add_argument("--include", nargs="+", help="可选参考或模板相对路径")
        if name == "stage":
            p.add_argument("--proposal", type=Path, help="反思 JSON，默认批次目录 proposal.json")
        if name == "run":
            p.add_argument("--mode", choices=["manual", "command", "replay"], required=True)
            p.add_argument("--outputs", type=Path, help="已填的配对输出 JSON")
            p.add_argument("--judge", type=Path, help="可选语义裁判命令模板")
        if name in ("run", "reflect"):
            p.add_argument("--command", type=Path, help=(
                "填 dsh 使用无头预设（GLM 路由及事件字段待内网核实），或填本地命令 JSON 文件"
                if name == "run" else "本地反思命令 argv JSON 文件"))
        if name in ("merge", "rollback"):
            p.add_argument("--confirm", required=True, help="合入填本轮报告确认码，回滚填目标技能名")
    args = parser.parse_args()
    try:
        skill, work = args.skill.resolve(strict=True), args.work.resolve()
        require(skill != work and work not in skill.parents and skill not in work.parents and
                work != ROOT and ROOT not in work.parents, "工作区须与技能目录分离")
        require((skill / "SKILL.md").is_file() and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", skill.name),
                "目标不是标准技能目录")
        safe(args.skill)
        if args.work.exists():
            safe(args.work)
        work.mkdir(parents=True, exist_ok=True)
        lock = work / ".lock"
        lock.mkdir()
        try:
            # 已归档目录可能很大，仅检查当前批次与历史快照使用的路径。
            for p in work.iterdir():
                safe(p)
            runs = work / "runs"
            if runs.exists():
                for p in runs.iterdir():
                    safe(p)
                    if p.name == getattr(args, "run", None) or args.action == "rollback":
                        for entry in p.iterdir():
                            safe(entry)
            return dispatch(args, skill, work)
        finally:
            lock.rmdir()
    except (ValueError, OSError, AttributeError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as ex:
        parser.error(str(ex))


if __name__ == "__main__":
    raise SystemExit(main())
