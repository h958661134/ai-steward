"""待确认接口在一次性中文库上验证整批操作。"""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

scripts = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(scripts))
import layout
import memory as m


def query(action="pending", packet=None, stale=False):
    argv = [sys.executable, "-B", "-I", "-S", "-X", "utf8", str(scripts/"review.py"), action]
    if packet:
        argv += ["--batch", packet["batches"][0]["batch"], "--library", packet["library"]]
    proc = subprocess.run(argv, capture_output=True, encoding="utf8")
    data = json.loads(proc.stdout)
    assert proc.returncode == int(stale) and data["ok"] == (not stale), data
    if stale:
        assert data["error"] == "STALE"
    return data


with tempfile.TemporaryDirectory() as temp:
    os.environ["AI_STEWARD_HOME"] = str(Path(temp)/"配置")
    root = Path(temp)/"经验"
    m.init(root)
    root, cfg = m.config()
    assert query()["batches"] == []
    for n in range(2):
        r = dict(id="EXP-test"+str(n), project="相册", type="经验", tags=["排障"],
                 date="2026-10-01", source="录屏#"+str(n), evidence=["回归"],
                 status="confirmed", confidence="高", title="旋转预览", body="核对首帧"+str(n))
        m.write(m.target(root,r), m.render(r))
    m.indexes(root)
    originals = m.read_rows(root)
    path = root/m.INBOX/"merge.json"
    plans = [dict(key=m.key(originals), ids=[r["id"] for r in originals],
                  title="旋转预览", body="旋转后核对首帧")]
    m.save(path, plans)
    packet = query()
    assert packet["batches"][0]["groups"][0]["originals"] == originals
    query("accept", dict(packet,library="other"), stale=True)
    m.save(path,[dict(plans[0],body="标题已变更")])
    query("accept",packet,stale=True)
    assert query("reject",query())["count"] == 1
    assert m.read_rows(root) == originals
    m.save(path,plans)
    changed = root/originals[0]["path"]
    m.write(changed,m.render(dict(originals[0],body="修改")))
    assert query()["batches"][0]["stale"]
    query("accept",packet,stale=True)
    m.write(changed,m.render(originals[0]))
    assert query("accept",packet)["count"] == 1
    query("accept",packet,stale=True)
    rows = m.read_rows(root)
    assert len(rows)==3 and sum(r["status"]=="merged" for r in rows)==2
    rid = next(r["id"] for r in rows if r["status"]=="confirmed")
    m.save(root/m.INBOX/"layout-plan.json",layout.plan(root,cfg,{rid:["验证","首帧"]}))
    move = query()
    assert query("apply",move)["count"] >= 1
    assert any("验证/首帧/" in r["path"] for r in m.read_rows(root))
    assert not query()["batches"]
print("核对、退回、合并、移动、跨库和过期拒绝通过")
