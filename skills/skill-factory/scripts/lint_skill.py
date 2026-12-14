"""只读体检，不导入或运行待检脚本。"""
import argparse
import ast
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
from statistics import mean, median
from urllib.parse import unquote

NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
STEP = r"(?m)^[ \t]*(?:#{1,6}[ \t]+)?(?:步骤[ \t]*)?(\d+)(?:[.、)）．：:]|[ \t]+)"
VAGUE = r"酌情|视情况|适当|自行判断|灵活处理|尽量|必要时"


def read(root, path):
    file = (root / path).resolve()
    file.relative_to(root)
    return file.read_text(encoding="utf-8-sig")


def header(text):
    match = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, re.S)
    if not match:
        return {}, text, 0
    fields = {}
    lines = match[1].splitlines()
    for index, line in enumerate(lines):
        pair = re.match(r"^(name|description):(?:\s+(.*))?$", line)
        if not pair:
            continue
        key, value = pair.groups()
        if key in fields:
            return {}, text[match.end():], match[0].count("\n")
        value = (value or "").strip()
        if re.fullmatch(r"[>|][+-]?", value):
            block = []
            for part in lines[index+1:]:
                if part and not part.startswith(" "):
                    break
                block.append(part.strip())
            value = " ".join(block)
        elif value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                value = ""
        elif value.startswith("'"):
            value = value[1:-1].replace("''", "'") if value.endswith("'") else ""
        else:
            value = re.split(r"\s+#", value)[0]
            if ": " in value or value.lower() in ("null", "~", "true", "false"):
                value = ""
        fields[key] = value.strip()
    return fields, text[match.end():], match[0].count("\n")


def references(body):
    paths = set()
    for link in re.findall(r"\]\(([^)\n]+)\)", body):
        target = re.split(r'\s+["\']', link.strip())[0].strip("<>").split("#")[0]
        if target and not re.match(r"^(?:[a-z]+:|/)", target, re.I):
            paths.add(unquote(target))
    for code in re.findall(r"`([^`\n]+)`", body):
        if re.match(r"python(?:3)?\s", code):
            paths.update(re.findall(r"(?:\./)?(?:scripts|templates|references|evals)/[\w./-]+\.[a-zA-Z0-9]+", code))
            continue
        if re.fullmatch(r"[^:<>|]+\.[A-Za-z0-9]{1,10}", code) and (
                " " not in code or code.startswith(("references/", "scripts/", "templates/", "evals/"))):
            paths.add(code)
    plain = re.sub(r"https?://\S+|\]\([^\n)]*\)|`[^`\n]+`", " ", body)
    paths.update(re.findall(
        r"(?<![\w/])(?:\.{1,2}/|(?:references|scripts|templates|evals)/)"
        r"[\w./-]+\.[a-zA-Z0-9]+", plain.replace("\\", "/")))
    return sorted(paths)


def has_help(source):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if func == "ArgumentParser" and not any(
                kw.arg == "add_help" and not getattr(kw.value, "value", False)
                for kw in node.keywords):
            return True
        if func == "add_argument" and any(getattr(a, "value", "") == "--help" for a in node.args):
            return True
    return any(isinstance(node, ast.Compare) and
               any(getattr(item, "value", None) == "--help"
                   for item in [node.left] + node.comparators) for node in ast.walk(tree))


def count_cases(text):
    blocks = re.split(r"(?m)^#{1,6}\s+", text)[1:]
    count = sum(all(re.search(k, block) for k in ("输入", "期望|预期", "不合格|失败表现"))
                for block in blocks if not re.search(r"(?m)^\s*\|", block))
    rows = [line.strip().strip("|").split("|") for line in text.splitlines()
            if line.lstrip().startswith("|")]
    if rows and all(re.search(k, "".join(rows[0])) for k in ("输入", "期望|预期", "不合格|失败表现")):
        count += sum(len(row) == len(rows[0]) and all(c.strip() for c in row) for row in rows[2:])
    return count


FIXES = {
    "文件头": "首行及末行用 --- 包围文件头，name 与目录同名且为小写短横线格式，补齐 description",
    "触发边界": "写明触发原话和不触发的相邻任务",
    "正文长度": "正文保留 1 至 300 行，细节移到参考文件",
    "步骤编号": "从 1 开始连续编号，如 ## 1. 收集输入",
    "模糊用语": "改成可验证的条件和动作",
    "相对引用": "修正路径或补文件，运行产物标明为动态文件",
    "脚本帮助": "使用 Python argparse 并在可信环境实测 --help",
    "评测用例": "至少三例，每例单独标题，含输入、期望要点、不合格表现",
    "推广卡": "在根目录补一页推广卡.md",
    "参考与模板": "补参考、公司规则占位文件和输出模板",
}


def inspect_skill(root):
    checks = []
    errors = []

    def load(path):
        try:
            return read(root, path)
        except (ValueError, OSError, RuntimeError):
            errors.append(str(path))
            return ""

    def check(title, ok, evidence):
        checks.append((title, 10 if ok else 0, evidence, "—" if ok else FIXES[title]))

    text = load("SKILL.md")
    meta, body, offset = header(text)
    name, desc = meta.get("name", ""), meta.get("description", "")
    check("文件头", name == root.name and len(name) <= 64 and re.fullmatch(NAME, name)
          and 0 < len(desc) <= 1024 and not re.search("[<>]", desc),
          f"名称 {name or '缺失'}，描述 {len(desc)} 字")
    negative = r"不要触发|不应触发|不触发|不适用|不用于|排除场景|禁止触发|不使用"
    positive = re.sub(negative, "", desc)
    check("触发边界", re.search(r"触发|适用|用于|当用户|用户要求", positive)
          and re.search(negative, desc) and re.search("[\u4e00-\u9fff]", desc),
          "检查正、反向场景标记")
    n = len(body.splitlines())
    check("正文长度", body.strip() and n <= 300, f"{n} 行")
    steps = list(re.finditer(STEP, body))
    nums = [int(s[1]) for s in steps]
    check("步骤编号", nums and nums == list(range(1, len(nums)+1)),
          f"识别编号 {nums}")
    vague = [f"第 {i} 行 {word}" for i, line in enumerate(body.splitlines(), offset+1)
             for word in re.findall(VAGUE, line)]
    check("模糊用语", body.strip() and not vague, "、".join(vague) or "未命中")
    paths = references(body)
    missing = []
    for path in paths:
        try:
            file = (root / path.replace("\\", "/")).resolve()
            file.relative_to(root)
            if not file.is_file():
                missing.append(path)
        except (ValueError, OSError, RuntimeError):
            missing.append(path)
    check("相对引用", body.strip() and not missing, f"识别 {len(paths)} 个，缺失或越界 {missing}")
    scripts = sorted(p for p in (root / "scripts").rglob("*") if p.is_file()
                     and "__pycache__" not in p.parts and p.suffix.lower() not in (".md", ".txt", ".json"))
    bad = []
    for file in scripts:
        try:
            ok = file.suffix == ".py" and has_help(load(file.relative_to(root)))
        except (SyntaxError, ValueError, RecursionError):
            ok = False
        if not ok:
            bad.append(file.relative_to(root).as_posix())
    check("脚本帮助", scripts and not bad, f"共 {len(scripts)} 个，待核实 {bad}")
    total = count_cases(load("evals/cases.md"))
    check("评测用例", total >= 3, f"识别 {total} 例")
    card = load("推广卡.md")
    check("推广卡", card.strip(), f"{len(card.strip())} 字")
    missing_dirs = [d for d in ("references", "templates") if not any(
        p.is_file() for p in (root / d).rglob("*"))]
    check("参考与模板", not missing_dirs and (root / "references/company-rules.md").is_file(),
          f"空或缺失目录 {missing_dirs}，公司占位文件{'有' if (root / 'references/company-rules.md').is_file() else '无'}")
    return checks, errors


def lint(root):
    checks, errors = inspect_skill(root)
    score = sum(item[1] for item in checks)
    print(f"# 技能体检 · {root.name}\n\n**总分 {score}/100**（每项 10 分）\n")
    print("| 检查项 | 得分 | 证据 | 修复建议 |\n|---|---:|---|---|")
    for item in checks:
        print("| " + " | ".join(str(x).replace("|", r"\|").replace("\n", " ") for x in item) + " |")
    if errors:
        print("\n无法读取或非 UTF-8 文件：" + "、".join(errors))
    print("\n静态启发式检查，未执行目标脚本。请人工复核触发语义、帮助行为和 GLM 实测结果。")
    return score


def discover(parent, depth=1):
    """父目录本身不计层级，不跟随目录链接和 Windows 联接。"""
    for child in sorted(parent.iterdir(), key=lambda p: p.name):
        info = child.lstat()
        if not stat.S_ISDIR(info.st_mode) or (
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            continue
        if (child / "SKILL.md").is_file():
            yield child
        if depth < 3:
            yield from discover(child, depth + 1)


def scan(parent):
    rows = {}
    for root in discover(parent):
        checks, _ = inspect_skill(root)
        rows[root.relative_to(parent).as_posix()] = {
            "name": root.name,
            "score": sum(c[1] for c in checks),
            "deductions": [c[0] for c in checks if not c[1]],
        }
    return {"version": 1, "skills": rows, "ruleset": "static-10-v1",
            "scope": sha256(str(parent).encode("utf8")).hexdigest(),
            "created_utc": datetime.now(timezone.utc).isoformat()}


def cell(value):
    return value.replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def points(value):
    return "—" if value is None else f"{value:.2f}"


def change(old, new):
    return "—" if old is None or new is None else f"{new - old:+.2f}"


def batch_report(rows):
    scores = [item["score"] for item in rows.values()]
    n = len(rows)
    print("# 技能批量体检\n\n## 总览\n")
    print(f"技能数 **{n}**，平均分 **{points(mean(scores) if n else None)}**，"
          f"中位数 **{points(median(scores) if n else None)}**。\n")
    print("| 分数段 | 技能数 |\n|---|---:|")
    for low, high in [(90, 100), (80, 89), (70, 79), (60, 69), (0, 59)]:
        print(f"| {low}–{high} | {sum(low <= s <= high for s in scores)} |")
    print("\n## 排行表\n")
    print("| 技能名 | 相对路径 | 总分 | 扣分项 |\n|---|---|---:|---|")
    for path, row in sorted(rows.items(), key=lambda pair: (-pair[1]["score"], pair[0])):
        issues = "、".join(row["deductions"]) or "无"
        print(f'| {cell(row["name"])} | {cell(path)} | {row["score"]} | {issues} |')
    print("\n## 问题分布\n")
    print("| 检查项 | 扣分技能数 | 占比 | 通用修复建议 |\n|---|---:|---:|---|")
    counts = {key: sum(key in row["deductions"] for row in rows.values()) for key in FIXES}
    for key, count in sorted(counts.items(), key=lambda pair: -pair[1]):
        rate = f"{count/n:.1%}" if n else "—"
        print(f"| {key} | {count} | {rate} | {FIXES[key]} |")
    print("\n仅统计父目录下第 1 至 3 层技能。占比按技能总数计算，同一技能可命中多项。"
          "静态评分不代表模型实测通过率。")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复 JSON 键 {key}")
        result[key] = value
    return result


def comparable(first, second):
    fields = ("scope", "ruleset", "created_utc")
    if not all(isinstance(d.get(k), str) and d[k] for d in (first, second) for k in fields):
        return False
    if first["ruleset"] != second["ruleset"]:
        raise ValueError("评分快照规则版本不一致")
    if not first["skills"] or not second["skills"]:
        return False
    times = [datetime.fromisoformat(d["created_utc"]) for d in (first, second)]
    if any(x.tzinfo is None for x in times) or times[0] > times[1]:
        raise ValueError("快照时间缺时区或先后顺序错误")
    return first["scope"] == second["scope"]


def load_scores(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("skills"), dict):
        raise ValueError(f"{path} 不是支持的体检快照")
    scores = {}
    for key, row in data["skills"].items():
        if not isinstance(row, dict) or not key or row.get("name") != key.split("/")[-1]:
            raise ValueError(f"{path} 的技能标识无效：{key}")
        value, issues = row.get("score"), row.get("deductions")
        if (type(value) is not int or not isinstance(issues, list)
                or not all(isinstance(k, str) and k in FIXES for k in issues)
                or len(set(issues)) != len(issues) or value != 100 - 10 * len(issues)):
            raise ValueError(f"{path} 的分数与扣分项不符：{key}")
        scores[key] = value
    return data, scores


def compare(left_data, right_data):
    first, old = left_data
    second, new = right_data
    valid = comparable(first, second)
    if not valid:
        print("范围不同或旧快照缺元数据。仅列算术差异，不能认定整改效果。")
    common = old.keys() & new.keys()
    added, removed = new.keys() - old.keys(), old.keys() - new.keys()
    print("# 技能治理前后对比\n")
    print(f"治理前 {len(old)} 个，治理后 {len(new)} 个，共同 {len(common)} 个，"
          f"新增 {len(added)} 个，移除 {len(removed)} 个。\n")
    print("| 统计范围 | 治理前平均分 | 治理后平均分 | 变化（分） |\n|---|---:|---:|---:|")
    for label, left, right in [("全量技能", old, new), ("共同技能", common, common)]:
        before = mean(old[k] for k in left) if left else None
        after = mean(new[k] for k in right) if right else None
        print(f"| {label} | {points(before)} | {points(after)} | {change(before, after)} |")
    print("\n| 技能名 | 相对路径 | 治理前 | 治理后 | 变化（分） | 状态 |\n|---|---|---:|---:|---:|---|")
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key), new.get(key)
        if key in common:
            status = ("提升" if b > a else "下降" if b < a else "持平") if valid else "待核"
        else:
            status = "新增" if key in added else "移除"
        print(f'| {cell(key.split("/")[-1])} | {cell(key)} | {old.get(key, "—")} | '
              f'{new.get(key, "—")} | {change(a, b)} | {status} |')
    print("\n按相对路径匹配。改名或移动视作移除和新增，缺失值不计零分。"
          + ("衡量原有技能的整改效果请看共同技能均分。" if valid else "范围待核。"))


def main():
    parser = argparse.ArgumentParser(description="输出 Markdown 体检报告，--help 查看用法")
    parser.add_argument("skill", type=Path, nargs="?", help="待检技能根目录")
    parser.add_argument("--batch", type=Path, metavar="父目录", help="扫描下方第 1 至 3 层技能")
    parser.add_argument("--json", type=Path, metavar="文件", help="另存批量体检快照，使用新文件名")
    parser.add_argument("--compare", type=Path, nargs=2, metavar=("旧快照", "新快照"), help="对比治理前后")
    args = parser.parse_args()
    if sum(bool(arg) for arg in (args.skill, args.batch, args.compare)) != 1:
        parser.error("请选择单个技能目录、--batch 或 --compare 中的一种")
    if args.json and not args.batch:
        parser.error("--json 只可与 --batch 一起使用")
    try:
        if args.skill:
            if not args.skill.is_dir():
                parser.error("技能目录不存在")
            return 0 if lint(args.skill.resolve()) == 100 else 1
        if args.compare:
            compare(*(load_scores(p) for p in args.compare))
        else:
            if not args.batch.is_dir():
                parser.error("批量体检父目录不存在")
            snapshot = scan(args.batch.resolve())
            if args.json:
                with args.json.open("x", encoding="utf-8", newline="\n") as stream:
                    json.dump(snapshot, stream, ensure_ascii=False, indent=2)
                    stream.write("\n")
            batch_report(snapshot["skills"])
        return 0
    except FileExistsError:
        parser.error("快照已存在，请更换文件名，避免覆盖历史评分")
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(f"体检或对比失败：{exc}")


if __name__ == "__main__":
    raise SystemExit(main())
