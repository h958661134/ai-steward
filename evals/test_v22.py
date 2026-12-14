"""安装目录、无隐式来源、任务中断和补跑，用合成资料验证。"""
import json
import os
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

import test_archive as base
from test_archive import load,save,native,item,SKILL

sys.dont_write_bytecode = True
sys.path.insert(0,str(SKILL/"scripts"))
import curate
import memory
import route


class Installation(unittest.TestCase):
    setUp = base.Regression.setUp
    cli = base.Regression.cli
    mem = base.Regression.mem
    arc = base.Regression.arc
    index = base.Regression.index

    def logs(self):
        return [json.loads(x) for x in (self.root/"_inbox/curate.jsonl").read_text(encoding="utf8").splitlines()]

    def test_embedded(self):
        main = (SKILL/"SKILL.md").read_text(encoding="utf8")
        self.assertTrue(main.startswith("---\nname: ai-steward\ndescription:"))
        for name in route.SKILLS.values():
            path = "subskills/"+name+"/SKILL.md"
            self.assertIn(path,main)
            self.assertTrue((SKILL/path).is_file())
        for name in ("skill-evolver","skill-factory"):
            path = "deps/"+name+"/SKILL.md"
            self.assertIn(path,main)
            self.assertTrue((SKILL/path).is_file())
        self.assertFalse((SKILL/"scripts/schedule.py").exists())
        self.assertEqual(memory.st.skill_factory({}),SKILL/"deps/skill-factory")
        self.arc("x",[],failures=[dict(skill="steward-debug",input="崩溃",actual="跳过复现",
                                     expected="先复现",failure_type="步骤失败")])
        work = self.root/"_inbox/evolution/steward-debug/work/cases.jsonl"
        self.assertEqual(len(work.read_text(encoding="utf8").splitlines()),1)

    def test_no_implicit_discovery(self):
        self.env["DSH_HOME"]=str(self.d)
        self.root = self.d/"空白库"
        self.mem("init",self.root)
        cfg = load(self.root/"_config.json")
        self.assertEqual((cfg["sources"],cfg["command"]),([],[]))
        self.session.write_text(native("do-not-read",[("未授权","BUG-01")]),encoding="utf8")
        self.cli("curate","run","--root",self.root)
        cfg.pop("sources")
        cfg.update(sessions=str(self.d/"sessions"),exports=[str(self.session)])
        save(self.root/"_config.json",cfg)
        self.cli("curate","--root",self.root,"run")
        self.assertEqual([x["status"] for x in self.logs()],["ok","ok"])
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.index())

    def test_retry_old_import_and_one_line_log(self):
        txt=self.d/"old.txt"
        txt.write_text("Session-ID: old\n用户：核对\n助手：BUG-10",encoding="utf8")
        os.utime(txt,(1000000000,1000000000))
        save(self.cfg,dict(load(self.cfg),headless_verified=False))
        self.mem("init",self.root,"--source","text="+str(txt),code=1)
        self.cli("curate","run","--root",self.root,code=1)
        save(self.cfg,dict(load(self.cfg),headless_verified=True))
        for _ in range(2):
            self.cli("curate","run","--root",self.root)
        self.assertEqual([x["status"] for x in self.logs()],["incomplete","ok","ok"])
        self.assertEqual(len(self.index()),1)
        self.assertTrue(load(self.root/"_inbox/import.json")["complete"])
        self.assertTrue((self.root/"总览.md").is_file())
        self.assertNotIn("BUG-10",str(self.logs()))

    def test_interrupt_and_restore_links(self):
        self.arc("info",[item("闪退一"),item("闪退二","P2")])
        doc=self.root/"资料.md"
        doc.write_text("[跳转]("+self.index()[0]["path"]+")",encoding="utf8")
        cfg=load(self.cfg)
        cfg["min_items"]=5
        save(self.cfg,cfg)
        real=Path.rename
        def stop(src,dst):
            real(src,dst)
            raise KeyboardInterrupt
        with patch.object(Path,"rename",stop),self.assertRaises(KeyboardInterrupt):
            curate.run(self.root,cfg)
        self.assertTrue((self.root/"_inbox/relocate.json").is_file())
        self.cli("curate","run","--root",self.root)
        self.assertEqual([x["status"] for x in self.logs()],["interrupted","ok"])
        self.assertFalse((self.root/"_inbox/relocate.json").exists())
        self.assertEqual(len(self.index()),2)
        from urllib.parse import unquote
        link=doc.read_text(encoding="utf8").split("](")[1].rstrip(")")
        self.assertTrue((self.root/unquote(link)).is_file())


if __name__=="__main__":
    unittest.main(verbosity=2)
