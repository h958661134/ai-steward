"""发布前扫描工作树，发现疑似个人数据只报文件和行号，不输出命中内容。"""
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[1]
rules = {
    "邮箱": r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
    "本机路径": r"(?i)(?<![a-z])[a-z]:[\\/](?!/)|/(?:Users|home|root|mnt|tmp|opt)/[\w.-]+",
    "手机号": r"(?<!\d)1[3-9]\d{9}(?!\d)",
    "凭据": r"(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}|BEGIN [A-Z ]*PRIVATE KEY",
    "测试人名": r"[王张赵李郑杨陈黄宋吴韩孙周徐刘林](?:工|经理|老师)|[小老][王张赵李郑杨陈黄宋吴韩孙周徐刘林]",
}
files = bad = 0
for path in root.rglob("*"):
    rel = path.relative_to(root)
    if ".git" in rel.parts or "__pycache__" in rel.parts or path.is_dir():
        continue
    files += 1
    if path.is_symlink() or any(part in ("_inbox",".skill-metrics",".agents","工作区") for part in rel.parts):
        print("未授权路径",rel)
        bad += 1
        continue
    for n,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
        for label,pattern in rules.items():
            if re.search(pattern,line):
                print(rel,n,label)
                bad += 1
for folder in (root/"subskills").glob("steward-*"):
    assert all((folder/f).is_file() for f in ("LICENSE","NOTICE.md")),folder
print(f"扫描 {files} 个文件，命中 {bad} 处。另需人工核对业务标识和上游版权。")
sys.exit(int(bool(bad)))
