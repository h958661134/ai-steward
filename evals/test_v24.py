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
        for value in ("来源 1 个","可读会话 3 个","新增条目 3 条","手册共 1 条","合并 1 组"):
            self.assertIn(value,out)
        self.assertEqual(len(self.index()),3)
        self.assertTrue(load(self.root/"_inbox/import.json")["complete"])
        path = self.root/"手册/星舟相册/排障/离线同步/重连-列表重复.md"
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
            if instruction==book.CHECK:
                if len(calls)==2:
                    raise TimeoutError
                return [dict(key=job["key"],same=False,reason="图片缓存与列表主键不同")]
            return [dict(key=job["key"],pages=[page([x["id"] for x in job["items"]],job["items"][0]["body"])])]
        with patch.object(history,"invoke",model):
            with self.assertRaises(TimeoutError):
                book.build(self.root,load(self.cfg))
            self.assertFalse((self.root/"总览.md").exists())
            self.assertEqual(book.build(self.root,load(self.cfg)),dict(pages=2,merged=0))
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
