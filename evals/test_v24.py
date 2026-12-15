"""隔离安装。通过合成会话测试授权、前台续跑、证伪、链接与迁移。"""
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch
from urllib.parse import unquote

import test_archive as base
from test_archive import load,save,native,item,SKILL

sys.path.insert(0,str(SKILL/"scripts"))
import handbook as book
import history


def reply(output):
    return next(json.loads(s) for s in output.splitlines() if s.startswith('{"reply"'))


def page(ids,tag="列表重复"):
    return dict(ids=ids,repo="云端相册",task="排障",topic="离线同步与重连",slug="重连-"+tag,
                title="断网重连后"+tag,summary="重放记录时按主键覆盖已有行。",
                trigger="网络恢复时",cause="重复追加",steps=["核对主键","改为覆盖"],
                verify="同一批重放两次",pitfall="勿依赖标题去重",scope="离线列表第二版")


class V24(unittest.TestCase):
    setUp = base.Regression.setUp
    cli = base.Regression.cli
    mem = base.Regression.mem
    arc = base.Regression.arc
    index = base.Regression.index

    def test_authorize_now(self):
        self.mem("init",self.root,"--source","none")
        for n in range(3):
            path = self.d/"sessions"/str(n)/self.session.name
            path.parent.mkdir()
            path.write_text(native("s"+str(n),[("断网重连，列表重复","BUG-10")]),encoding="utf8")
        self.assertFalse(self.calls.exists())
        out = self.mem("init",self.root,"--source","dsh="+str(self.d/"sessions"))
        for value in ("来源 1 个","可读会话 3 个","新增条目 3 条","手册 1 页","工程 1"):
            self.assertIn(value,out)
        self.assertEqual(len(self.index()),3)
        self.assertTrue(load(self.root/"_inbox/import.json")["complete"])
        path = self.root/"手册/工程/星舟相册/排障/离线同步/重连-列表重复.md"
        article = path.read_text(encoding="utf8")
        self.assertEqual(article.count("[原会话文件]"),3)
        for s in ("一句话结论","根因","解决步骤","踩过的坑","3 次","来源会话"):
            self.assertIn(s,article)
        for d in path.parents:
            if d==self.root:
                break
            self.assertIn("按主键覆盖",(d/"INDEX.md").read_text(encoding="utf8"))
        for md in [self.root/"总览.md",*(self.root/"手册").rglob("*.md")]:
            for url in re.findall(r"\]\(([^)]+)\)",md.read_text(encoding="utf8")):
                if not url.startswith("file:"):
                    self.assertTrue((md.parent/unquote(url)).is_file())
        calls = self.calls.read_bytes()
        out = self.cli("sources","resume")
        self.assertIn("已处理或已排除",out)
        self.assertEqual(self.calls.read_bytes(),calls)
        self.assertEqual(set(load(self.root/"_inbox/handbook-map.json")),{r["path"] for r in self.index()})

        receipt = next((self.root/"_inbox/sessions").glob("*.json"))
        self.mem("undo",receipt.stem)
        self.assertFalse(path.exists())
        self.assertNotIn("列表重复",(self.root/"总览.md").read_text(encoding="utf8"))

    def test_partial_sessions(self):
        def put(sid,rows):
            path = self.d/"sessions"/sid/self.session.name
            path.parent.mkdir()
            path.write_text("\n".join(json.dumps(x,ensure_ascii=False) if isinstance(x,dict)
                                      else x for x in rows),encoding="utf8")
        def events(sid):
            return list(map(json.loads,native(sid,[("列表同步失败","BUG-10")]).splitlines()))
        for state in ("aborted","error"):
            rows = events(state)
            rows[-1]["data"]["reason"] = dict(kind=state,message="超时 E42 "+state)
            put(state,rows)
        put("cut",events("cut")[:3]+['{"type":"assistant/message"'])
        put("open",events("open")[:-1])
        rows = events("multi")
        rows.insert(3,"坏行")
        rows.insert(4,dict(seq=10,type="user/message",source="human",text="换个话题，旋转 BUG-21"))
        rows.extend(events("multi")[1:])
        put("multi",rows)
        put("empty",events("empty")[:2])
        report = json.loads(self.cli("history",self.d/"sessions"))
        self.assertEqual(report["done"],5)
        self.assertEqual(report["skipped"],1)
        self.assertEqual(report["skip_reasons"],{"空会话":1,"无法读取（权限或编码问题）":0})
        self.assertEqual(report["bad_lines"],2)
        self.assertEqual(report["states"],dict(error=1,aborted=1,unfinished=3,completed=2))
        self.assertEqual(report["errors"],[])
        jobs = [j for line in self.calls.read_text(encoding="utf8").splitlines()
                for j in json.loads(line)["data"] if "lines" in j]
        self.assertEqual(len(jobs),7)
        self.assertTrue(all(sum(t.startswith("用户 ") for _,t in j["lines"])==1 for j in jobs))
        rows = self.index()
        for state in ("aborted","error","open","cut"):
            r = next(x for x in rows if x["source"].startswith(state+"#"))
            self.assertEqual(r["confidence"],"低")
            body = (self.root/r["path"]).read_text(encoding="utf8")
            self.assertIn("未确认结论",body)
            if state in ("aborted","error"):
                self.assertIn("踩过的坑："+state+" 超时 E42 "+state,body)
        self.assertTrue(any(x["title"]=="本轮 BUG-21" for x in rows))
        self.session.write_bytes(b"\xff\xfe\xff")
        bad = json.loads(self.cli("history",self.session,code=1))
        self.assertEqual(bad["skip_reasons"]["无法读取（权限或编码问题）"],1)

    def test_error_to_handbook(self):
        rows = list(map(json.loads,native("e",[("同步报错","BUG-98")]).splitlines()))
        rows[-1]["data"]["reason"] = dict(kind="error",error=dict(message="E42 重试失败"))
        self.session.write_text("\n".join(map(json.dumps,rows)),encoding="utf8")
        self.mem("init",self.root,"--source","dsh="+str(self.session.parent))
        head = json.loads(self.cli("browse","book-search"))["items"][0]
        self.assertIn("未确认结论",head["summary"])
        entry = json.loads(self.cli("browse","book-detail","--id",head["id"]))["entry"]
        self.assertIn("E42 重试失败",entry["pitfall"])
        path = next(p for p in (self.root/"手册").rglob("*.md") if p.name!="INDEX.md")
        self.assertIn("E42 重试失败",path.read_text(encoding="utf8").split("## 踩过的坑")[1])

    def test_upgrade_and_browse(self):
        self.arc("trace",[item("断网重连后列表重复",body="原文仅限来源")])
        r = self.index()[0]
        raw = self.root/"_原始记录"
        for name in ("projects","_global"):
            (raw/name).rename(self.root/name)
        old = r["path"].split("/",1)[1]
        doc = self.root/"引用.md"
        doc.write_text("[旧链接]("+old+"#证据)",encoding="utf8")
        self.assertFalse(json.loads(self.cli("browse","book-tree"))["ready"])
        self.cli("handbook","--root",self.root)
        self.assertFalse((self.root/"projects").exists())
        self.assertFalse((self.root/"_global").exists())
        self.assertIn("手册/INDEX.md",(self.root/"INDEX.md").read_text(encoding="utf8"))
        self.assertIn(r["path"]+"#证据",unquote(doc.read_text(encoding="utf8")))
        self.assertEqual(load(self.root/"_inbox/legacy-paths.json")[old],r["id"])
        self.assertIn(old,(raw/"旧路径.md").read_text(encoding="utf8"))
        mapping = load(self.root/"_inbox/handbook-map.json")
        self.assertEqual(mapping[old],mapping[r["path"]])
        self.assertTrue((self.root/mapping[old]).is_file())
        self.cli("handbook","--root",self.root)
        def snapshot():
            return {p:p.stat().st_mtime_ns for p in self.root.rglob("*") if p.is_file()}
        before = snapshot()
        tree = json.loads(self.cli("browse","book-tree"))
        self.assertEqual(tree["groups"],[dict(project="星舟相册",task="排障",sub="离线同步",count=1)])
        out = json.loads(self.cli("browse","book-search","--text","主键 覆盖","--project","星舟相册"))
        self.assertNotIn("原文仅限来源",str(out))
        head = out["items"][0]
        self.assertEqual(head["count"],1)
        self.assertIn("按主键",head["summary"])
        detail = json.loads(self.cli("browse","book-detail","--id",head["id"]))["entry"]
        self.assertEqual(detail["sources"][0]["id"],r["id"])
        self.assertNotIn("原文仅限来源",str(detail))
        self.assertEqual(detail["steps"],["按主键合并"])
        args = ("browse","book-source","--id",head["id"],"--record")
        self.assertEqual(json.loads(self.cli(*args,r["id"]))["entry"]["body"],"原文仅限来源")
        self.assertEqual(json.loads(self.cli(*args,"EXP-other",code=1))["error"],"NOT_FOUND")
        self.assertEqual(snapshot(),before)

    def test_foreground_only_when_explicit(self):
        save(self.cfg,dict(load(self.cfg),headless_verified=False,command=[],batch_size=1))
        self.session.write_text(native("sample",[("断网重连后列表重复","按主键覆盖")]),encoding="utf8")
        out = self.mem("init",self.root,"--source","dsh="+str(self.session.parent),code=1)
        self.assertIn("未核实内网无头路由",out)
        self.assertIn("sources.py resume",out)
        self.assertNotIn("列表重复",out)
        out = self.cli("sources","resume","--interactive",code=3)
        self.assertEqual(out.count('"reply":'),1)
        data = reply(out)
        job = data["request"]["data"][0]
        self.assertNotIn("PRIVATE",str(job))
        save(Path(data["reply"]),[dict(key=job["key"],entries=[item("列表重复",job["lines"][1][0],
             evidence="按主键覆盖",body="离线列表重放重复")],failures=[])])
        data = reply(self.cli("sources","resume","--interactive",code=3))
        self.assertEqual(len(self.index()),1)
        job = data["request"]["data"][0]
        save(Path(data["reply"]),[dict(key=job["key"],repo="云端相册",vocabulary=[["排障","离线同步与重连"]],
             groups=[dict(task="排障",topic="离线同步与重连",ids=[job["items"][0]["id"]],reason="只有离线恢复受影响")])])
        data = reply(self.cli("handbook","--interactive",code=3))
        job = data["request"]["data"][0]
        save(Path(data["reply"]),[dict(key=job["key"],pages=[page([job["items"][0]["id"]])])])
        self.cli("handbook","--interactive")
        self.assertTrue((self.root/"总览.md").is_file())
        self.assertFalse(self.calls.exists())

    def test_rejected_merge_and_resume(self):
        for n in ("列表重复","图片重复"):
            self.arc(n,[item("断网重连后"+n,body=n)])
        old = self.index()
        calls = []
        def model(cfg,instruction,data):
            job = data[0]
            calls.append(instruction)
            if "vocabulary" in job:
                return [dict(key=job["key"],repo="云端相册",vocabulary=[["排障","离线同步与重连"]],
                     groups=[dict(task="排障",topic="离线同步与重连",ids=[i["id"] for i in job["items"]])])]
            if instruction==book.CHECK:
                if calls.count(book.CHECK)==1:
                    raise TimeoutError
                return [dict(key=job["key"],same=False,reason="图片缓存与列表主键不同")]
            return [dict(key=job["key"],pages=[page([x["id"] for x in job["items"]],job["items"][0]["body"])])]
        with patch.object(history,"invoke",model):
            self.assertEqual(book.build(self.root,load(self.cfg))["retry"],1)
            self.assertFalse((self.root/"总览.md").exists())
            result = book.build(self.root,load(self.cfg))
            self.assertEqual((result["pages"],result["merged"],result["retry"]),(2,0,0))
        self.assertEqual(calls.count(book.DRAFT),3)
        self.assertEqual(old,self.index())
        for r in old:
            self.assertTrue((self.root/r["path"]).is_file())
        for bad in ("其他","misc","topic1","../越界","主题1","123456","20261214-列表"):
            with self.assertRaises(ValueError):
                book.label(bad)
        with self.assertRaises(ValueError):
            book.validate(dict(pages=[page(["a","a"])]),["a","b"])


if __name__=="__main__":
    unittest.main(verbosity=2)
