# -*- coding: utf-8 -*-
"""ai-steward 自测驱动：模拟“GLM + 用户”跑完整流程，所有脚本真实执行，输出写进 日志/。
用法：python -X utf8 run.py phase1 | phase2"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1] / "skills" / "ai-steward"
STORE = HERE / "store"
LOGDIR = HERE / "日志"
import fixtures as fx  # noqa: E402

ENV = dict(os.environ, AI_STEWARD_HOME=str(STORE), PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")


class Log:
    def __init__(self, name):
        LOGDIR.mkdir(exist_ok=True)
        self.path = LOGDIR / name
        self.f = self.path.open("w", encoding="utf-8", newline="\n")

    def h(self, text):
        self.f.write("\n" + text + "\n\n")

    def run(self, *args, ok=(0,), show=True, home=None):
        cmd = [sys.executable, "-X", "utf8", str(SKILL / "scripts" / args[0])] + [str(a) for a in args[1:]]
        env = dict(ENV, AI_STEWARD_HOME=str(home)) if home else ENV
        p = subprocess.run(cmd, cwd=str(SKILL), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace").rstrip()
        shown = " ".join(['python -X utf8 scripts/' + args[0]] + [('"%s"' % a if (" " in str(a) or not str(a)) else str(a))
                                                                   for a in args[1:]])
        shown = shown.replace(str(STORE), "$STORE").replace(str(HERE), "$TEST")
        if show:
            self.f.write("```text\n$ {}\n{}\n[退出码 {}]\n```\n\n".format(shown, out.replace(str(STORE), "$STORE").replace(str(HERE), "$TEST"), p.returncode))
            self.f.flush()
        if p.returncode not in ok:
            print(out)
            raise SystemExit("命令失败：{}".format(shown))
        return out


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def slot_text(item):
    lines = ["{}：{}".format(k, item["slots"].get(k, "无")) for k in
             ["目标", "背景", "输入材料", "约束", "输出格式", "验收标准", "不要做的事"]]
    for slot, issue in item.get("amb", []):
        lines.append("歧义：{}｜{}".format(slot, issue))
    if item.get("tags"):
        lines.append("标签：" + item["tags"])
    return "\n".join(lines) + "\n"


def process(log, item, verbose):
    log.h("## 第 {} 条：{}".format(item["no"], item["raw"]))
    args = ["steward.py", "session"] + (["--deep"] if item.get("deep") else [])
    work = Path(log.run(*args, show=verbose).splitlines()[-1].strip())
    write(work / "原话.txt", item["raw"] + "\n")
    rec = log.run("recommend.py", "search", work, show=verbose or item.get("reuse"))
    if item.get("reuse"):
        m = re.search(r"NEXT=RECOMMEND (T\d+)", rec)
        if not m:
            raise SystemExit("第 {} 条期望命中模板，但没有命中".format(item["no"]))
        log.f.write("（用户回复：用这个模板）\n\n")
        log.run("recommend.py", "use", work, m.group(1))
        text = (work / "槽位.md").read_text(encoding="utf-8")
        for k, v in item["fill"].items():
            text = text.replace("{" + k + "}", v)
        write(work / "槽位.md", text)
        log.f.write("（模型用原话填变量后的 槽位.md）\n\n```text\n{}```\n\n".format(text))
    else:
        write(work / "槽位.md", slot_text(item))
        if verbose:
            log.f.write("（模型写的 槽位.md）\n\n```text\n{}```\n\n".format(slot_text(item)))
    if item.get("digest"):
        write(work / "材料.txt", fx.MATERIAL)
        log.run("digest.py", "prep", work)
        log.f.write("（模型读 材料-编号.md 与 实体.md 后写出第一版卡片，故意含一个改错的数字和一条无出处的话）\n\n")
        write(work / "关键信息卡.md", fx.CARD_BAD)
        log.run("digest.py", "verify", work, ok=(0,))
        log.f.write("（模型按 NEXT=FIX 只改不通过的两条后重跑）\n\n")
        write(work / "关键信息卡.md", fx.CARD_GOOD)
        log.run("digest.py", "verify", work)
    out = log.run("score_prompt.py", "check", work, show=verbose)
    for questions, reply in item.get("grill", []):
        m = re.search(r"NEXT=GRILL round=\d+ slots=(\S+)", out)
        if not m:
            raise SystemExit("第 {} 条期望问询，实际：{}".format(item["no"], out[-200:]))
        want = m.group(1).split(",")
        got = [q[0] for q in questions]
        if sorted(want) != sorted(got):
            raise SystemExit("第 {} 条问询槽位不符：脚本要 {}，脚本稿 {}".format(item["no"], want, got))
        order = {s: i for i, s in enumerate(want)}
        questions = sorted(questions, key=lambda q: order[q[0]])
        q_text = "".join("Q{}｜{}｜{}｜{}\n".format(i, s, q, r) for i, (s, q, r) in enumerate(questions, 1))
        write(work / "问询.md", q_text)
        log.f.write("（模型写的 问询.md）\n\n```text\n{}```\n\n".format(q_text))
        log.run("score_prompt.py", "ask", work)
        log.f.write("（用户回复：{}）\n\n".format(reply))
        out = log.run("score_prompt.py", "answer", work, "--reply", reply)
    if "NEXT=READY" not in out and "可以 render" not in out:
        raise SystemExit("第 {} 条未就绪：{}".format(item["no"], out[-300:]))
    log.run("score_prompt.py", "render", work, show=verbose)
    sug = log.run("classify.py", "suggest", work, show=True)
    args = ["classify.py", "set", work, "--category", item["cat"]]
    if item.get("sec"):
        args += ["--secondary", item["sec"]]
    if item.get("tags"):
        args += ["--tags", item["tags"]]
    log.run(*args, show=True)
    args = ["archive.py", "add", work, "--choice", item["choice"]]
    if item.get("sat"):
        args += ["--satisfaction", item["sat"]]
    if item.get("time"):
        args += ["--time", item["time"]]
    log.run(*args)
    return sug


def phase1():
    if STORE.exists():
        shutil.rmtree(str(STORE))
    if (HERE / "metrics").exists():
        shutil.rmtree(str(HERE / "metrics"))
    log = Log("阶段1-归档与扫描.md")
    log.h("# 阶段 1：11 月 20 条提问 → 标准化 → 归档 → 维护提醒 → 扫描")
    log.run("steward.py", "init")
    import json
    cfg = json.loads((STORE / "config.json").read_text(encoding="utf-8"))
    cfg["metrics_dir"] = str(HERE / "metrics")
    write(STORE / "config.json", json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
    log.f.write("（测试把 metrics_dir 指到 $TEST/metrics，避免写进技能目录）\n\n")
    verdicts = {}
    for item in fx.ITEMS[:20]:
        verbose = item["no"] in (1, 3, 5, 11, 20)
        sug = process(log, item, verbose)
        verdicts[item["no"]] = re.search(r"VERDICT=(\w+)", sug).group(1)
    log.h("## 维护提醒（模拟 12 月 1 日调用）")
    log.run("steward.py", "status", "--now", "2026-12-01T09:00:00+08:00")
    log.h("## 用户说“整理一下”：确定性扫描")
    log.run("maintain.py", "scan", "--now", "2026-12-01T09:05:00+08:00")
    log.f.close()
    print("分类判定：", verdicts)
    print("日志：", log.path)


def phase2():
    log = Log("阶段2-合并复用候选月报.md")
    log.h("# 阶段 2：合并模板 → 12 月 10 条提问（复用、问询、提炼）→ skill 候选 → 报告 → 团队模板包")
    log.h("## 模型写的合并稿（$TEST/merge.fixture）")
    log.f.write("```markdown\n{}```\n\n".format((HERE / "merge.fixture").read_text(encoding="utf-8")))
    log.run("maintain.py", "apply", HERE / "merge.fixture", "--now", "2026-12-01T09:20:00+08:00")
    verdicts = {}
    for item in fx.ITEMS[20:]:
        verbose = item["no"] in (21, 22, 24, 26, 27)
        sug = process(log, item, verbose)
        verdicts[item["no"]] = re.search(r"VERDICT=(\w+)", sug).group(1)
    log.h("## 满意度补评")
    log.run("archive.py", "rate", "R0029", "4")
    log.h("## 当前提醒（skill 候选）")
    log.run("steward.py", "status")
    log.h("## 导出 skill 访谈素材")
    tid = re.search(r"模板 (T\d+)「[^」]*」同类提问", log.run("steward.py", "status", show=False)).group(1)
    log.run("steward.py", "skill-material", "--template", tid, "--out", HERE / "skill素材")
    log.f.write("```text\n{}```\n\n".format((HERE / "skill素材" / "访谈素材.md").read_text(encoding="utf-8")))
    log.h("## 定时任务用的安静扫描")
    log.run("maintain.py", "scan", "--quiet")
    log.h("## 月报")
    log.run("report.py", "--month", "2026-11", "--out", HERE / "报告")
    log.run("report.py", "--month", "2026-12", "--out", HERE / "报告")
    log.h("## 团队模板包：导出（自动脱敏）并导入到同事的空库")
    pack = HERE / "团队模板包.json"
    if pack.exists():
        pack.unlink()
        pack.with_suffix(".md").unlink()
    log.run("pack.py", "export", "--out", pack, "--name", "鸿蒙组模板包")
    colleague = HERE / "colleague-store"
    if colleague.exists():
        shutil.rmtree(str(colleague))
    log.run("pack.py", "import", pack, home=colleague)
    log.run("pack.py", "import", pack, home=colleague)
    log.run("recommend.py", "search", "--text", "给 AlbumModel 的 sortByTime 写单元测试", home=colleague)
    log.h("## 脱敏规则试跑")
    log.run("redact.py", "--text", "联系 test"+chr(64)+"example.invalid 或 13"+"0"*9+"，服务器 192.0.2.20，工号：A12345678，token="+"x"*8+"")
    log.h("## 归档视图抽样")
    log.f.write("```text\n{}```\n\n".format((STORE / "views" / "index.md").read_text(encoding="utf-8")))
    log.h("## .skill-metrics 汇总")
    log.run("skill_metrics.py", "--dir", HERE / "metrics", "summary")
    log.f.close()
    print("分类判定：", verdicts)
    print("日志：", log.path)


if __name__ == "__main__":
    {"phase1": phase1, "phase2": phase2}[sys.argv[1]]()
