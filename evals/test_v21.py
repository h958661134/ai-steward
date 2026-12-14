"""离线验证目录、对话移动、授权来源与断点。"""
import json
from pathlib import Path
import re
import sqlite3
import unittest
from urllib.parse import unquote

import test_archive as base
from test_archive import item, load, save, native


class V21(unittest.TestCase):
    setUp = base.Regression.setUp
    cli = base.Regression.cli
    mem = base.Regression.mem
    arc = base.Regression.arc
    index = base.Regression.index

    def links(self):
        for f in self.root.rglob("*.md"):
            if "_inbox" in f.parts:
                continue
            for url in re.findall(r"\]\(([^)]+)\)",f.read_text(encoding="utf8")):
                self.assertTrue((f.parent/unquote(url.split("#")[0])).is_file(),(f,url))
        for d in (self.root/"_原始记录/projects").rglob("*"):
            if d.is_dir():
                self.assertTrue((d/"INDEX.md").is_file())

    def test_fold_and_order(self):
        self.arc("a",[item("闪退一")])
        self.assertEqual(Path(self.index()[0]["path"]).parent.as_posix(),"_原始记录/projects/相册")
        self.arc("b",[item("白屏二")])
        self.assertTrue(all("相册/排障/EXP" in x["path"] for x in self.index()))
        self.arc("c",[item("闪退三")])
        self.assertEqual(sum("相册/排障/闪退/" in r["path"] for r in self.index()),2)
        save(self.cfg,dict(load(self.cfg),layout="task-first",min_items=1))
        self.mem("index")
        self.assertTrue(all(r["path"].startswith("_原始记录/projects/排障/相册/") for r in self.index()))
        self.links()
        self.assertEqual(len(json.loads(self.mem("search","--project","相册","--text","闪退"))["entries"]),2)

    def test_preview_split_merge_and_references(self):
        self.arc("a",[item("闪退一"),item("白屏二","P2")])
        self.cli("whitebox","--start","2020-01-01","--end","2099-12-31")
        old = self.index()
        a,b = old
        doc=self.root/"链接.md"
        doc.write_text("[跳转]("+a["path"]+"#原文)",encoding="utf8")
        changes = save(self.d/"moves.json",{a["id"]:["排障","闪退"],b["id"]:["排障","白屏"]})
        preview=json.loads(self.cli("layout","plan",changes))
        self.assertEqual(old,self.index())
        self.cli("layout","apply","wrong",code=1)
        self.assertEqual(old,self.index())
        self.cli("layout","apply",preview["batch"])
        self.assertEqual(len({Path(x["path"]).parent for x in self.index()}),2)
        self.assertEqual(sorted(x["source"] for x in self.index()),["a#P1","a#P2"])
        self.links()
        save(changes,{x["id"]:["排障","显示异常"] for x in old})
        plan=json.loads(self.cli("layout","plan",changes))
        self.arc("b",[item("启动闪退")])
        self.cli("layout","apply",plan["batch"],code=1)
        plan=json.loads(self.cli("layout","plan",changes))
        self.cli("layout","apply",plan["batch"])
        self.assertEqual(sum("排障/显示异常/" in x["path"] for x in self.index()),2)
        self.links()
        save(changes,{a["id"]:["排障","../越界"]})
        self.cli("layout","plan",changes,code=1)

    def test_suggestions(self):
        save(self.cfg,dict(load(self.cfg),min_items=1))
        self.arc("a",[item("闪退",tags=["子类=闪退"]),item("闪退","P2",tags=["子类=闪退问题"])])
        self.assertIn("闪退 和 闪退问题",(self.root/"目录合并建议.md").read_text(encoding="utf8"))
        self.assertEqual(len({Path(x["path"]).parent for x in self.index()}),2)

    def test_sources_and_resume(self):
        self.session.write_text(native("s1",[("复现","BUG-01")]),encoding="utf8")
        txt = self.d/"a.txt"
        txt.write_text("Session-ID: s2\nProject: 相册\n用户：白屏\n助手：BUG-02",encoding="utf8")
        md = self.d/"b.md"
        md.write_text("Session-ID: s3\nProject: 相册\n用户：闪退\n助手：BUG-03",encoding="utf8")
        db = self.d/"db.sqlite"
        con=sqlite3.connect(str(db))
        con.executescript("""CREATE TABLE session(id,directory,time_created,parent_id,revert);
        CREATE TABLE message(id,session_id,time_created,data);
        CREATE TABLE part(id,message_id,data);
        INSERT INTO session VALUES('a','相册',1797206400000,NULL,NULL);
        INSERT INTO message VALUES(1,'a',1,'{"role":"user"}'),(2,'a',2,'{"role":"assistant","finish":"stop"}');
        INSERT INTO part VALUES(1,1,'{"type":"text","text":"验收"}'),
        (2,2,'{"type":"reasoning","text":"PRIVATE"}'),(3,2,'{"type":"text","text":"BUG-04"}');""")
        con.close()
        orig=db.read_bytes()
        out=self.mem("init",self.root,"--source","dsh="+str(self.session.parent),
                     "--source","text="+str(txt),"--source","export="+str(md),
                     "--source","zcode="+str(db),code=1)
        self.assertEqual(sum("个片段" in x for x in out.splitlines()),3)
        state=self.root/"_inbox/import.json"
        self.assertFalse(load(state)["complete"])
        self.assertEqual(len(self.index()),3)
        save(self.cfg,dict(load(self.cfg),zcode_verified=True))
        self.cli("sources","resume")
        self.assertTrue(load(state)["complete"])
        self.assertEqual(load(state)["done"],1)
        self.assertEqual(db.read_bytes(),orig)
        self.cli("sources","resume")
        self.assertEqual(load(state)["unchanged"],4)
        calls=self.calls.read_text(encoding="utf8")
        self.assertNotIn("PRIVATE",calls)
        self.assertEqual(sum("lines" in json.loads(line)["data"][0] for line in calls.splitlines()),4)
        self.assertEqual(len(self.index()),4)
        self.mem("init",self.root,"--source","none")
        self.assertEqual(load(self.cfg)["sources"],[])


if __name__=="__main__":
    unittest.main(verbosity=2)
