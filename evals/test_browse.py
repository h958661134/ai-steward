"""在隔离目录核对读接口和提醒副作用。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

scripts = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(scripts))
import memory as m


def query(*args, error=None):
    proc = subprocess.run([sys.executable, "-B", "-I", "-S", "-X", "utf8",
                           str(scripts / "browse.py"), "--json", *args],
                          capture_output=True, encoding="utf8")
    data = json.loads(proc.stdout)
    assert proc.returncode == int(error is not None) and data.get("error") == error, data
    assert data["api"] == 2 and data["version"] == "2.5.0"
    return data


def snapshot():
    return {p: (p.stat().st_mtime_ns, p.read_bytes())
            for p in base.rglob("*") if p.is_file()}


with tempfile.TemporaryDirectory() as temp:
    base = Path(temp)
    os.environ["AI_STEWARD_HOME"] = str(base / "配置")
    version = subprocess.check_output([sys.executable, "-B", "-I", "-S", "-X", "utf8",
                                       str(scripts / "steward.py"), "version", "--json"])
    assert json.loads(version) == {"version": "2.5.0", "api": 2, "reviewApi": 1}
    assert not list(base.iterdir())
    root = base / "测试 库"
    m.init(root)
    assert query("tree")["groups"] == [] and query("search")["items"] == []
    row = dict(id="EXP-t", title="横屏闪退", type="经验", project="相册", date="2026-10-01",
               tags=[], source="dev#12", evidence=["case-3"], status="confirmed",
               confidence="高", body="延后释放 Surface")
    m.write(m.target(root, row), m.render(row))
    inbox = root / m.INBOX
    m.save(inbox / "alerts.json", ["提醒"])
    m.save(inbox / "shown.json", {"old": 1})
    m.save(inbox / "pins.json", {"EXP-t": ["排障", "旋转"]})
    before = snapshot()
    assert query("tree")["groups"] == [dict(project="相册", task="排障", sub="旋转", count=1)]
    assert query("search", "--text", "surface 闪退", "--sub", "旋转")["items"][0]["id"] == "EXP-t"
    assert not query("search", "--project", "其他")["items"]
    assert query("detail", "--id", "EXP-t")["entry"]["source"] == "dev#12"
    query("detail", "--id", "../", error="NOT_FOUND")
    assert snapshot() == before
    m.save(inbox / "relocate.json", {"moves": [], "edits": {}})
    before = snapshot()
    query("tree", error="RELOCATING")
    assert snapshot() == before
print("只读接口、中文路径、提醒和移动日志通过")
