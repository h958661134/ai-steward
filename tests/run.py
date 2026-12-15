"""从仓库任意位置运行。所有写操作都在一次性的独立测试副本中。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[1]


def run(*args):
    proc = subprocess.run([sys.executable,"-B","-X","utf8",*map(str,args)],env=env,
                          cwd=str(root),capture_output=True,encoding="utf8")
    if proc.returncode:
        raise RuntimeError(str(args)+"\n"+proc.stdout+proc.stderr)
    return proc.stdout+proc.stderr


def legacy():
    target = Path(folder)/"v1"
    for phase in ("phase1","phase2"):
        run("tests/v1/run.py",phase,target)
    records=[json.loads(x) for x in (target/"store/records.jsonl").read_text(encoding="utf8").splitlines()]
    assert len(records)==len({r["id"] for r in records})==30
    assert [sum(bool(x[k]) for x in records) for k in ("clarify_rounds","template_id")]==[6,4]
    return "v1 30/30，澄清 6，复用 4"


def routing():
    return run("tests/review/回归.py")+run("tests/review/回归.py","--holdout")


def checks():
    count=0
    for f in [root,*sorted((root/"subskills").iterdir()),*sorted((root/"deps").iterdir())]:
        if f.is_dir() and (f/"SKILL.md").is_file():
            assert "100/100" in run("deps/skill-factory/scripts/lint_skill.py",f)
            count+=1
    assert count==9
    return "9 个技能 lint 100/100"


def tests(name):
    if name=="legacy":
        result=legacy()
    elif name=="review":
        result=routing()
    elif name=="checks":
        result=checks()
    else:
        result=run(name)
    print(name,"OK",result.strip(),flush=True)


if __name__=="__main__":
    if not __debug__:
        sys.exit("请勿以优化模式跳过断言")
    with tempfile.TemporaryDirectory(prefix="steward-") as folder:
        root=Path(folder)/".agents/skills/ai-steward"
        shutil.copytree(repo,root,ignore=shutil.ignore_patterns(".git",".skill-metrics",
                "__pycache__","run-*","修复结果","store","colleague-store","metrics","日志","报告","skill素材","run"))
        env=dict(os.environ,AI_STEWARD_HOME=str(Path(folder)/"home"),
                 PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1")
        for name in ("STEWARD_INTERNAL","DSH_SESSION_ID","PYTHONOPTIMIZE"):
            env.pop(name,None)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(tests,["legacy","tests/route/regression.py","review","tests/flow/test.py",
                "evals/test_digest.py","evals/test_archive.py",
                "evals/test_v21.py","evals/test_v22.py","evals/test_browse.py","evals/test_review.py","evals/test_v24.py","evals/test_v25.py","checks"]))
    print("全部离线回归通过")
