"""按访谈单渲染技能初稿，拒绝覆盖已有目录。"""
import argparse
import json
from pathlib import Path
import re
from string import Template

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = {"skill": "SKILL.md", "cases": "evals/cases.md",
             "card": "推广卡.md", "output": "templates/output.md",
             "company": "references/company-rules.md"}
COPIES = ("scripts/skill_metrics.py", "references/evaluation.md")


def render(spec):
    keys = set(json.loads((ROOT / "templates/interview.json").read_text(encoding="utf-8")))
    if not isinstance(spec, dict) or set(spec) != keys:
        raise ValueError("请逐项填写访谈单，字段为 " + "、".join(sorted(keys)))
    for key, value in spec.items():
        if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError(f"{key} 必须是非空单行文字")
        spec[key] = value.strip()
    def canonical(key):
        return re.sub(r"[\W_]+", "", spec[key]).casefold()
    if canonical("trigger") in (canonical("negative"), canonical("exclude")):
        raise ValueError("触发原话与反例冲突，请明确不同动作或限制条件")
    name = spec["name"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) > 64 or re.fullmatch(
            r"con|aux|prn|nul|com[1-9]|lpt[1-9]|null|true|false|yes|no|on|off|\d+", name):
        raise ValueError("name 请用 1 至 64 位小写英文、数字和单个连接横线，避开系统保留名及纯数字")
    desc = "{title}。触发：用户说“{trigger}”。不触发：{exclude}。".format(**spec)
    if len(desc) > 1024 or re.search("[<>]", desc):
        raise ValueError("描述超过 1024 字或含尖括号，请精简标题、原话和排除场景")
    spec["description"] = json.dumps(desc, ensure_ascii=False)
    spec["columns"] = "\n".join("- " + part.strip() + "：【填写】" for part in
                                re.split("[、，,]", spec["fields"]) if part.strip())
    if not spec["columns"]:
        raise ValueError("fields 至少需要一个字段")
    files = {}
    for key, path in TEMPLATES.items():
        template = (ROOT / "templates" / (key + ".tpl")).read_text(encoding="utf-8")
        files[path] = Template(template).substitute(spec)
    for path in COPIES:
        files[path] = (ROOT / path).read_text(encoding="utf-8")
    return files


def main():
    parser = argparse.ArgumentParser(description="从 UTF-8 访谈单生成初稿，--help 查看用法")
    parser.add_argument("spec", type=Path, help="按 templates/interview.json 填写的文件")
    parser.add_argument("--out", type=Path, required=True, help="新技能的父目录")
    args = parser.parse_args()
    try:
        data = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        files = render(data)
        target = args.out / data["name"]
        if target.exists():
            parser.error(f"目录已存在，未覆盖：{target}")
        target.mkdir(parents=True)
        for path, source in files.items():
            dest = target / path
            dest.parent.mkdir(exist_ok=True)
            with dest.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(source)
        print(f"已生成 {target}，共 {len(files)} 个文件")
        print("\n".join(sorted(files)))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(f"生成失败，请检查访谈单及目标目录，保留已写文件供核对：{exc}")


if __name__ == "__main__":
    main()
