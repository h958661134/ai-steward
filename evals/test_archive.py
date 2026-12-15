# coding: utf-8
"""合成输入，临时私有库，无网络、无真实定时任务。python -X utf8 evals/test_archive.py"""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve()
SKILL = HERE.parents[1]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    return path


def fake():
    request = json.loads(sys.stdin.buffer.read())
    with Path(os.environ["TEST_CALLS"]).open("a",encoding="utf8") as f:
        print(json.dumps(request,ensure_ascii=False),file=f)
    out = []
    for job in request["data"]:
        if "items" in job and "candidates" in job["items"][0]:
            out.append(dict(key=job["key"],targets={r["id"]:r["candidates"][0]["id"] for r in job["items"]}))
            continue
        if "vocabulary" in job:
            out.append(dict(key=job["key"],repo={"甲":"甲仓库","_global":"全局仓库"}.get(job["project"],"星舟相册"),vocabulary=[["排障","离线同步"]],
                            groups=[dict(task="排障",topic="离线同步",reason="独立故障",ids=[x["id"] for x in job["items"]])]))
            continue
        if "draft" in job:
            out.append(dict(key=job["key"],same=True,reason="均由恢复时重复追加导致"))
            continue
        if "items" in job:
            page = dict(ids=[x["id"] for x in job["items"]],repo="星舟相册",task="排障",topic="离线同步",
                        slug="重连-列表重复",title="重连后列表重复",summary="按主键覆盖重放记录。",
                        trigger="断网后恢复连接",cause="重复追加",steps=["按主键合并"],verify="对比主键数",
                        pitfall="不能仅比较标题",scope="离线列表")
            page.update(job["position"])
            out.append(dict(key=job["key"],pages=[page]))
            continue
        entries = []
        for n,text in job["lines"]:
            for proof in re.findall("BUG-[0-9]+",text):
                entries.append(dict(segment=n,title="本轮 "+proof,body=text,type="工作记录",evidence=[proof]))
        out.append(dict(key=job["key"],entries=entries,failures=[]))
    print(json.dumps(dict(type="session",sessionId="mock")))
    print(json.dumps(dict(type="final",sessionId="mock",reason=dict(kind="completed"),text=json.dumps(out))))


def item(title="修复白屏",n="P1",evidence="BUG-1",age=0,body="回读成功",tags=None):
    return dict(type="工作记录",segment=n,title=title,date=str(date.today()-timedelta(days=age)),
                tags=tags or ["质量"],body=body,evidence=[evidence] if evidence else [])


def native(sid, turns):
    rows=[dict(type="session",version=4,id=sid,createdAt=1797206400000,cwd="相册",
               isSeeded=False,delegationDepth=0)]
    def event(kind,**payload):
        row=dict(seq=len(rows)-1,type=kind,data=payload)
        if kind.endswith("/message"):
            row["surfaceOp"]="append"
        rows.append(row)
    for i,(question,answer) in enumerate(turns):
        event("turn/start",turn=i)
        event("user/message",source=dict(kind="user"),content=[dict(type="text",text=question)])
        event("assistant/message",turn=i,step=0,message=dict(content=[
            dict(type="reasoning",text="PRIVATE"),dict(type="text",text=answer)]))
        event("turn/end",turn=i,reason=dict(kind="completed"))
    return "".join(json.dumps(x,ensure_ascii=False)+"\n" for x in rows)


class Regression(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="管家 test ")
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        self.root=self.d/"个人库"
        self.calls=self.d/"calls"
        self.env=dict(os.environ,AI_STEWARD_HOME=str(self.d/"home"),
                      TEST_CALLS=str(self.calls),PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("DSH_SESSION_ID",None)
        self.env.pop("STEWARD_INTERNAL",None)
        self.mem("init",self.root)
        self.session=self.d/"sessions"/"project"/"session.v4.jsonl"
        self.session.parent.mkdir(parents=True)
        self.cfg=self.root/"_config.json"
        save(self.cfg,dict(load(self.cfg),headless_verified=True,
                          sources=[dict(kind="dsh",path=str(self.session.parent))],
                          command=[sys.executable,"-X","utf8",str(HERE),"--mock"]))

    def cli(self,script,*args,code=0):
        cmd=[sys.executable,"-X","utf8","scripts/"+script+".py",*map(str,args)]
        p=subprocess.run(cmd,cwd=SKILL,env=self.env,capture_output=True,encoding="utf8")
        self.assertEqual(p.returncode,code,(cmd,p.stdout,p.stderr))
        return p.stdout.strip()

    def mem(self,*args,**kw):
        return self.cli("memory",*args,**kw)

    def arc(self,sid,items,code=0,**values):
        path=save(self.d/"data.json",dict(session=sid,project="相册",entries=items,**values))
        return self.mem("archive",path,code=code)

    def index(self):
        return load(self.root/"_inbox/index.json")

    def undo(self,receipt):
        self.mem("undo",re.search(r"undo ([a-f0-9]+)",receipt)[1])

    def scan(self,path=None,code=0):
        return json.loads(self.cli("history",path or self.session,code=code))

    def draft(self):
        obj=json.loads(self.cli("whitebox","--start",str(date.today()-timedelta(days=30)),
                                "--end",str(date.today())))
        return (Path(obj["directory"])/"草稿.md").read_text(encoding="utf8")

    def risk(self):
        return (self.root/"自评/风险.md").read_text(encoding="utf8")

    def test_refusal_before_model_or_cache(self):
        self.session.write_text(native("no-store",[("不要归档，本次不留存","BUG-99")]),encoding="utf8")
        result=json.loads(self.cli("curate","run"))
        self.assertEqual(result["scan"]["outside"],1)
        self.assertIn("排除",self.arc("no-store",[item()]))
        self.mem("exclude","--session","other")
        self.session.write_text(native("other",[("普通对话","BUG-25")]),encoding="utf8")
        self.assertEqual(self.scan()["outside"],1)
        txt=self.d/"refused.txt"
        txt.write_text("Session-ID: refuse-text\n用户：复盘\n这次不留存\n助手：BUG-12",encoding="utf8")
        self.assertEqual(self.scan(txt)["outside"],1)
        self.assertFalse(self.calls.exists())
        self.assertFalse((self.root/"_inbox/progress").exists())
        self.assertFalse(self.index())
        self.assertNotIn("no-store","".join(x.read_text(encoding="utf8") for x in (self.root/"_inbox/excluded").iterdir()))

    def test_v4_zip_continuation_and_undo(self):
        turns=[("说明 AI_STEWARD_INTERNAL_V2","BUG-11")]
        text=native("sid",turns)
        z=self.d/"first.zip"
        with zipfile.ZipFile(z,"w",compression=zipfile.ZIP_DEFLATED) as out:
            out.writestr(self.session.name,text)
        self.assertEqual(self.scan(z)["done"],1)
        self.assertTrue(self.index()[0]["date"].startswith("2026-12-"))
        self.session.write_text(native("sid",turns+[("更正上一条","BUG-12")]),encoding="utf8")
        self.assertEqual(self.scan()["done"],1)
        self.assertEqual(self.scan()["unchanged"],1)
        self.assertEqual(sorted(r["title"] for r in self.index()),["本轮 BUG-11","本轮 BUG-12"])
        calls=[x for x in self.calls.read_text(encoding="utf8").splitlines() if "lines" in json.loads(x)["data"][0]]
        self.assertEqual(len(calls),2)
        continuation = json.loads(calls[1])["data"][0]
        self.assertNotIn("BUG-11",str(continuation["lines"]))
        self.assertEqual(continuation["correctionCandidate"],"助手 BUG-11")
        self.assertNotIn("PRIVATE",str(calls))
        self.assertIn("新增 0",self.card("sid","P2"))
        rec=next(x for x in (self.root/"_inbox/sessions").glob("*.json") if "6" in load(x)["segments"])
        self.mem("undo",rec.stem)
        self.assertEqual(self.scan()["unchanged"],1)
        self.assertEqual(len(self.index()),1)

    def card(self,sid,seg):
        f=self.d/"handoff.md"
        f.write_text("---\nid: EXP-20261214-001\ntype: 未决\nproject: 相册\ntitle: 交接"+seg+
                     "\ntags: []\ndate: 2026-12-14\nsource: "+sid+"#"+seg+
                     "\nevidence: [\"BUG-01\"]\nstatus: auto\nconfidence: 低\n---\n待测平板\n",encoding="utf8")
        return self.mem("archive",f)

    def test_card_origin_and_later_turns(self):
        self.env["DSH_SESSION_ID"]="other"
        self.assertIn("已归档 1",self.card("sid","P1"))
        self.env["DSH_SESSION_ID"]="sid"
        self.assertIn("新增 0",self.card("sid","P1"))
        self.assertIn("已归档 1",self.card("sid","P2"))
        self.assertIn("已归档 1",self.card("sid","P5"))
        self.assertEqual(sorted(x["source"] for x in self.index()),["sid#P1","sid#P2","sid#P5"])
        self.session.write_text(native("sid",[("1","BUG-1"),("2","BUG-2"),("3","BUG-3")]),encoding="utf8")
        self.assertEqual(self.scan()["done"],1)
        self.assertEqual(len(self.index()),4)
        self.assertNotIn("BUG-1",self.calls.read_text(encoding="utf8"))

    def test_metadata_only_at_start_and_internal(self):
        p=self.d/"a.md"
        p.write_text("Session-ID: one\nProject: 甲\nDate: 2026-12-01\n用户：举例\n助手：BUG-17\n"
                     "Session-ID: two\nProject: 乙\nDate: 2000-01-01\n",encoding="utf8")
        self.assertEqual(self.scan(p)["done"],1)
        r=self.index()[0]
        self.assertEqual((r["source"],r["project"],r["date"]),("one#5","甲","2026-12-01"))
        p.write_text("Project: 甲\nProject: 乙\nBUG-02",encoding="utf8")
        self.assertEqual(self.scan(p)["bad_lines"],1)
        marker=json.dumps(dict(marker="AI_STEWARD_INTERNAL_V2",instruction="提炼",data=[]))
        self.session.write_text(native("internal",[(marker,"BUG-01")]),encoding="utf8")
        self.assertEqual(self.scan()["outside"],1)
        self.assertEqual(sum("lines" in json.loads(x)["data"][0] for x in self.calls.read_text(encoding="utf8").splitlines()),2)

    def test_flat_control_and_epoch_header(self):
        events=[dict(seq=0,type="turn/start"),dict(seq=1,type="user/message",source="user",text="复测"),
                dict(seq=2,type="assistant/message",text="已交付 BUG-88"),
                dict(seq=3,type="turn/end",reason=dict(kind="completed"))]
        def payload(header):
            return "\n".join(json.dumps(x) for x in [header]+events)
        z=self.d/"public.zip"
        with zipfile.ZipFile(z,"w") as out:
            out.writestr(self.session.name,payload(dict(type="session",version=4,id="public",createdAt=1797206400000)))
        self.assertEqual(self.scan(z)["done"],1)
        cfg=load(self.cfg)
        cfg["format"]["id"]="id"
        save(self.cfg,cfg)
        self.session.write_text(payload(dict(version=4,id="iso",createdAt="2026-12-14")),encoding="utf8")
        self.assertEqual(self.scan()["done"],1)
        self.assertEqual(sorted(x["source"] for x in self.index()),["iso#2","public#2"])

    def test_open_turn_later_completed(self):
        raw=native("again",[("正常","BUG-12")])
        self.session.write_text(raw.rsplit("\n",2)[0],encoding="utf8")
        self.assertEqual(self.scan()["done"],1)
        self.assertEqual(self.index()[0]["confidence"],"低")
        self.assertEqual(self.scan()["unchanged"],1)
        self.session.write_text(raw,encoding="utf8")
        self.assertEqual(self.scan()["done"],1)
        self.assertEqual(self.scan()["unchanged"],1)
        self.assertEqual(len(self.index()),2)

    def test_unsupported_claims(self):
        self.arc("claims",[item("版本验收",body="关键交付进行中，尚未交付",age=10),
                          item("修复成功","P2","待补",body="影响：提效 99%"),
                          item("回归验证","P3",None)])
        draft=self.draft()
        self.assertNotIn("99%",draft)
        self.assertNotIn("版本验收",draft)
        self.assertNotIn("回归验证",draft)
        eid=next(r["id"] for r in self.index() if r["source"]=="claims#P3")
        self.mem("enrich",eid,"--impact","提高 88%","--evidence","待提供",code=1)
        self.assertNotIn("88%",self.draft())
        self.mem("enrich",eid,"--impact","手机回归 20 次未复现","--evidence","单号:TEST-123")
        self.assertIn("手机回归 20 次未复现",self.draft())

    def test_risk_negation_and_closure(self):
        self.arc("p",[item("无返工"),item("线上故障返工，未完成复盘","P2","BUG-2"),
                      item("关键交付进行中","P3","BUG-3",age=9),
                      item("未验收通过","P4","BUG-3")])
        ids={r["source"]:r["id"] for r in self.index()}
        risk=self.risk()
        self.assertNotIn(ids["p#P1"],risk)
        self.assertIn(ids["p#P2"],risk)
        self.assertIn(ids["p#P3"],risk)
        self.arc("q",[item("已复盘","P1","BUG-2"),item("验收通过","P2","BUG-3")])
        self.assertNotIn("未见复盘",self.risk())
        self.assertNotIn("满 7 天",self.risk())

    def test_dimension(self):
        save(self.root/"自评/维度.json",[dict(name="多端",match=["折叠屏"],guide="实测")])
        self.arc("dim",[item("横屏回读",tags=["多端"]),item("冷启动","P2",age=65)])
        self.assertIn("## 多端",self.draft())
        self.assertNotIn("多端近 60 天",self.risk())

    def test_duplicate_placeholder_and_undo(self):
        self.arc("d",[item(),item(),item("待补",None,"待补",body="待补")],code=1)
        self.arc("d",[item(n=None)],code=1)
        self.arc("d",[item("待补",body="待补")],code=1)
        self.assertFalse(self.index())
        self.assertFalse(list((self.root/"_inbox/sessions").glob("*.json")))
        msg=self.arc("d",[item(),item()])
        self.assertEqual(len(self.index()),1)
        self.undo(msg)
        self.assertIn("新增 0",self.arc("d",[item()]))
        self.assertFalse(self.index())
        self.arc("same-seg",[item(),item("平板回归")])
        self.assertEqual(len(self.index()),2)

    def test_retry_and_path(self):
        self.arc("before",[item()])
        f=self.root/self.index()[0]["path"]
        orig=f.read_bytes()
        f.write_text("错误头",encoding="utf8")
        self.arc("after",[item("补测")],code=1)
        f.write_bytes(orig)
        self.arc("after",[item("补测")])
        self.assertEqual(len(self.index()),2)
        self.assertEqual(len(list(self.root.rglob("EXP-*.md"))),2)
        f.rename(f.with_name("renamed.md"))
        self.mem("index")
        self.assertIn("(renamed.md)",(f.parent/"INDEX.md").read_text(encoding="utf8"))
        dims=self.root/"自评/维度.json"
        backup=dims.read_bytes()
        save(dims,[])
        self.arc("late",[item("晚失败")],code=1)
        dims.write_bytes(backup)
        save(self.root/"_inbox/index.json",[])
        self.assertIn("新增 0",self.arc("late",[item("晚失败")]))
        self.assertEqual(len(self.index()),3)

    def test_old_proposal(self):
        for i in range(3):
            f=dict(skill="ai-steward",input="输入"+str(i),actual="旧版",expected="定稿",failure_type="错版")
            msg=self.arc("case"+str(i),[],failures=[f])
        path=self.root/"_inbox/evolution/ai-steward/自进化提案.md"
        self.assertIn("输入2",path.read_text(encoding="utf8"))
        self.undo(msg)
        self.assertNotIn("输入2",path.read_text(encoding="utf8"))
        cases=path.parent/"work/cases.jsonl"
        self.assertTrue((SKILL/"deps/skill-evolver/SKILL.md").is_file())
        self.assertEqual(len(cases.read_text(encoding="utf8").splitlines()),2)


if __name__=="__main__":
    if sys.argv[1:]==["--mock"]:
        fake()
    else:
        unittest.main(verbosity=2)
