"""虚构会话与固定应答。覆盖跨仓归属、失败隔离、迁移和目录写操作。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_archive as base
from test_archive import SKILL,load,save

sys.path.insert(0,str(SKILL/"scripts"))
import history
import book_model as model
import memory as m

TITLES = ["预览页一片灰","快照为什么没显示","从后台回来封面空了","首屏只有占位图"]
GROUPS = {
    "图像恢复":("排障","预览缓存","预览恢复时调用 reloadFrame()，核对 E450 和 frame.ts。"),
    "提交检查":("上库与流程","提交前检查","上库前先跑回归，查看 https://example.org/<分支> 和数组 [1,2]。"),
    "核实结果":("常被纠正","完成声明","助手误报成功 → 先回读结果再说完成。"),
    "保留原件":("常被纠正","保留文件","助手覆盖文件 → 另存副本。"),
    "汇报习惯":("我的习惯与偏好","汇报格式","汇报时先写结论，再给证据。")
}


def fixture(folder):
    folder.mkdir(exist_ok=True)
    for n,text in enumerate(TITLES+["上库前要做什么"]*3+["不对，应该先回读结果"]*3+
                            ["别再覆盖原件","我喜欢先看结论"]):
        repo = "星舟相册" if n<4 or n%2 else "云帆笔记"
        prefix = "用户：请处理\n助手：已直接完成\n" if 7<=n<11 else ""
        reply = "error：E450" if n==3 else "助手：已核对"
        body = f"Session-ID: example-{n}\nProject: {repo}\nDate: 2026-12-01\n{prefix}用户：{text}\n{reply}\n"
        (folder/f"示例{n}.txt").write_text(body,encoding="utf8")


def classify(title):
    return "图像恢复" if title in TITLES or title=="本轮 BUG-01" else title


def respond(job,instruction,old=None):
    old = old or {}
    result = dict(key=job["key"])
    if "lines" in job:
        seg,text = job["lines"][0]
        title = text.split("：",1)[1]
        name = {"上库前要做什么":"提交检查","不对，应该先回读结果":"核实结果",
                "别再覆盖原件":"保留原件","我喜欢先看结论":"汇报习惯"}.get(title,title)
        entries = []
        if name!="请处理":
            task,_,body = GROUPS[classify(name)]
            if task=="常被纠正":
                assert job["correctionCandidate"]=="助手：已直接完成"
            entries.append(dict(segment=seg,title=name,scope="repo" if name in TITLES else "general",
                                type="经验",body=body,tags=[task],evidence=[title]))
        return dict(result,entries=entries,failures=[])
    items = job["items"]
    if "draft" in job:
        return dict(result,same=True,reason="逐条核对同一现象和修法，未决结果已注明")
    if "candidates" in items[0]:
        return dict(result,targets={r["id"]:next((p["id"] for p in r["candidates"] if
                    p["title"]==old.get(r["title"],{}).get("title",classify(r["title"]))),"") for r in items})
    if "vocabulary" in job:
        groups = {}
        for r in items:
            known = old.get(r["title"])
            name = known["title"] if known else classify(r["title"])
            task,topic = (known["task"],known["topic"]) if known else GROUPS[name][:2]
            groups.setdefault(name,dict(task=task,topic=topic,ids=[],reason="独立适用条件"))["ids"].append(r["id"])
        vocab = sorted({(g["task"],g["topic"]) for g in groups.values()})
        return dict(result,repo=job["project"] or "通用经验",vocabulary=vocab,groups=list(groups.values()))
    ids = [r["id"] for r in items]
    if "position" not in job:
        return dict(result,general=[],repo=ids)
    name = classify(items[0]["title"])
    if name in old:
        page = dict(old[name],ids=ids)
    else:
        summary = GROUPS[name][-1]
        if name=="提交检查" and "上次校验失败" not in instruction:
            summary = "## 错误标题"
        if name=="保留原件" and os.environ.get("MOCK_FAIL"):
            summary = "[破坏](链接)"
        page = dict(job["position"],ids=ids,slug=name,title=name,summary=summary,
                    trigger=name,cause="忽略了检查条件",steps=[GROUPS[name][-1]],verify="逐项回读",
                    pitfall="保留未决状态",scope="示例环境")
    return dict(result,pages=[page])


def fake(old=None):
    calls = Path(os.environ["TEST_CALLS"])
    data = json.loads(sys.stdin.buffer.read())
    first = not calls.exists()
    with calls.open("a",encoding="utf8") as stream:
        print(json.dumps(data,ensure_ascii=False),file=stream)
    if first:
        sys.exit(7)
    out = [respond(job,data["instruction"],old) for job in data["data"]]
    print(json.dumps(dict(type="session",sessionId="mock")))
    print(json.dumps(dict(type="final",sessionId="mock",reason=dict(kind="completed"),text=json.dumps(out))))


class V25(unittest.TestCase):
    setUp = base.Regression.setUp
    cli = base.Regression.cli
    mem = base.Regression.mem
    arc = base.Regression.arc
    index = base.Regression.index

    def query(self,*args,code=0):
        data = json.loads(self.cli("steward",*args,"--root",self.root,"--json",code=code))
        self.assertEqual(data["ok"],not code)
        return data

    def test_pipeline(self):
        src = self.d/"虚构会话"
        fixture(src)
        save(self.cfg,dict(load(self.cfg),command=[sys.executable,"-B","-X","utf8",str(Path(__file__).resolve()),"--mock"]))
        self.env["MOCK_FAIL"] = "1"
        out = self.mem("init",self.root,"--source","text="+str(src),code=1)
        self.assertIn("手册 4 页（通用 3，工程 1）· 待重试 1 组",out)
        self.assertIn("summary='[破坏](链接)'",out)
        self.assertEqual(len(self.index()),12)
        self.assertIn("summary='## 错误标题'",self.calls.read_text(encoding="utf8"))
        del self.env["MOCK_FAIL"]
        self.assertIn("待重试 0 组",self.cli("sources","resume"))
        nodes = self.query("tree")["nodes"]
        self.assertEqual([(n["name"],n["count"]) for n in nodes],[("通用经验",4),("工程",1)])
        self.assertEqual(nodes[1]["unconfirmed"],1)
        items = self.query("pages")["pages"]
        self.assertLess(len({p["path"] for p in items}),len(self.index())//2)
        self.assertEqual(items[0]["occurrences"],4)
        self.assertEqual(self.query("pages","--status","unconfirmed")["pages"],items[:1])
        hit = self.query("pages","--path","通用经验","--q","example.org")["pages"][0]
        self.assertIn("https://example.org/【分支】",hit["summary"])
        self.assertTrue((self.root/"手册"/hit["file"]).is_file())
        hints = json.loads(self.mem("search","--text","无关","--project","第三仓库"))["guidance"]
        self.assertEqual(len(hints),2)
        self.assertTrue((self.root/"_inbox/evolution/ai-steward/自进化提案.md").exists())
        batch = json.loads(self.cli("review","pending"))
        self.cli("review","apply","--library",batch["library"],"--batch",batch["batches"][0]["batch"])
        self.assertFalse(json.loads(self.cli("review","pending"))["batches"])
        calls = self.calls.read_bytes()
        a,b = items[0]["id"],hit["id"]
        detail = self.query("page","show",a)["entry"]
        self.assertEqual(len(detail["sources"]),4)
        self.query("page","pin",b)
        self.assertEqual(self.query("pages","--limit",1)["pages"][0]["id"],b)
        self.query("page","pin",b,"--off")
        self.query("page","mark",a,"--status","confirmed")
        self.query("page","rename",a,"--title","手工标题")
        target = "工程/星舟相册/验证/首帧"
        self.query("page","move",a,"--to",target)
        self.query("folder","rename",target,"--to","预览")
        self.query("folder","merge",target.rsplit("/",1)[0]+"/预览","--into",hit["path"])
        self.assertEqual(self.query("page","show",a)["entry"]["path"],hit["path"])
        self.query("undo")
        self.query("undo")
        self.query("page","merge",a,b)
        self.assertTrue(self.query("page","show",b)["entry"]["pending"])
        self.query("undo")
        self.query("page","move",b,"--to","工程/../越界",code=1)
        self.assertEqual(calls,self.calls.read_bytes())
        self.cli("handbook","rebuild")
        self.assertTrue(list((self.root/"_inbox/backups").glob("*.zip")))
        detail = self.query("page","show",a)["entry"]
        self.assertEqual((detail["path"],detail["title"],detail["status"]),(target,"手工标题","confirmed"))
        self.query("page","merge",a,b)
        self.cli("handbook")
        self.assertEqual(self.query("pages")["total"],4)

    def test_publication_conflict(self):
        src = self.d/"部分会话"
        fixture(src)
        cfg = dict(load(self.cfg),command=[sys.executable,"-B","-X","utf8",str(Path(__file__).resolve()),"--mock"])
        save(self.cfg,cfg)
        conflict = self.root/"手册/通用经验/常被纠正/完成声明/核实结果.md"
        m.write(conflict,"个人笔记")
        self.calls.touch()
        out = self.mem("init",self.root,"--source","text="+str(src/"示例7.txt"),
                       "--source","text="+str(src/"示例4.txt"),code=1)
        self.assertIn("手册 1 页（通用 1，工程 0）· 待重试 1 组",out)
        self.assertEqual(conflict.read_text(encoding="utf8"),"个人笔记")
        conflict.rename(self.d/"备忘.md")
        calls = self.calls.read_bytes()
        self.assertIn("手册 2 页",self.cli("handbook"))
        self.assertEqual(self.calls.read_bytes(),calls)

    def test_upgrade(self):
        self.assertEqual(self.query("upgrade","--check")["pending"],[])
        self.arc("example",[base.item()])
        config = self.root/"_配置/分类.json"
        config.unlink()
        library = config.with_name("库.json")
        self.assertEqual(load(library)["version"],"2.5.0")
        library.unlink()
        old = self.query("upgrade","--check")
        self.assertEqual((old["skill"],old["library"]),("2.5.0","2.4"))
        self.assertEqual([s["kind"] for s in old["pending"]],["script","model"])
        self.assertFalse(config.exists())
        self.assertFalse(library.exists())
        self.mem("defer-upgrade","2.5.0")
        self.assertEqual(load(library)["dismissed"],old["skill"])
        self.assertEqual(self.query("upgrade","--check"),old)
        result = self.query("upgrade","--apply")
        self.assertTrue((self.root/result["done"][0]["backup"]).is_file())
        self.assertEqual([s["kind"] for s in result["remaining"]],["model"])
        self.assertEqual(load(library)["version"],"2.5.0")
        snapshot = {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertFalse(self.query("upgrade","--apply")["done"])
        self.assertEqual(snapshot,{p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertFalse(self.calls.exists())

    def test_migration_resume(self):
        src = self.d/"旧来源.txt"
        src.write_text("Session-ID: prior\nProject: 星舟相册\n用户：上库前要做什么\n助手：BUG-01",encoding="utf8")
        self.mem("init",self.root,"--source","text="+str(src))
        inbox = self.root/"_inbox"
        cursor = inbox/"cursors"/(m.key("prior")+".json")
        save(cursor,{k:v for k,v in load(cursor).items() if k!="scoped"})
        (inbox/"handbook-report.json").unlink()
        (self.root/"_配置/库.json").unlink()
        page = self.query("pages")["pages"][0]
        target = "工程/星舟相册/验证/检查"
        self.query("page","move",page["id"],"--to",target)
        old = self.query("upgrade","--check")
        self.assertEqual([s["id"] for s in old["pending"]],["catalog","general","rebuild"])
        cfg = load(self.cfg)
        self.query("upgrade","--apply")
        self.assertEqual(load(self.cfg),cfg)
        self.assertEqual(self.query("page","show",page["id"])["entry"]["path"],target)
        save(self.cfg,dict(cfg,headless_verified=False))
        self.cli("sources","rescan","--general",code=1)
        self.assertEqual(len(self.query("upgrade","--check")["pending"]),2)
        save(self.cfg,dict(cfg,command=[sys.executable,"-B","-X","utf8",str(Path(__file__).resolve()),"--mock"]))
        self.cli("sources","rescan","--general")
        self.assertEqual([s["id"] for s in self.query("upgrade","--check")["pending"]],["rebuild"])
        self.assertEqual(len(self.index()),2)
        self.cli("handbook","rebuild")
        self.assertEqual(self.query("page","show",page["id"])["entry"]["path"],target)
        self.assertFalse(self.query("upgrade","--check")["pending"])
        self.assertEqual(len(list((inbox/"backups").glob("*.zip"))),3)

    def test_general_only(self):
        src = self.d/"旧版会话.txt"
        src.write_text("Session-ID: legacy\nProject: 星舟相册\n用户：上库前要做什么\n助手：BUG-01",encoding="utf8")
        self.mem("init",self.root,"--source","text="+str(src))
        original = self.index()[0]
        path = self.root/"_inbox/cursors"/(m.key("legacy")+".json")
        cursor = path.read_bytes()
        save(self.cfg,dict(load(self.cfg),command=[sys.executable,"-B","-X","utf8",str(Path(__file__).resolve()),"--mock"]))
        self.assertIn("新增条目 1 条",self.cli("sources","rescan","--general"))
        self.assertEqual(path.read_bytes(),cursor)
        self.assertEqual([r["id"] for r in self.index() if r["scope"]=="repo"],[original["id"]])
        self.assertEqual(self.query("pages","--path","通用经验")["total"],1)
        calls = self.calls.read_bytes()
        self.assertIn("新增条目 0 条",self.cli("sources","rescan","--general"))
        self.assertEqual(self.calls.read_bytes(),calls)

    def test_private_paths(self):
        with self.assertRaises(ValueError):
            m.st.home_dir(SKILL/"个人信息")
        with self.assertRaises(ValueError):
            m.config(SKILL/"个人库")
        self.env.update(USERPROFILE=str(self.d),HOME=str(self.d))
        self.cli("skill_metrics","log","--minutes","2","--outputs","1","--no-user-id")
        self.assertTrue((self.d/".skill-metrics"/SKILL.name/"usage.jsonl").is_file())
        self.cli("skill_metrics","--dir",SKILL/"日志","log","--minutes","2","--outputs","1","--no-user-id",code=2)

    def test_protocol(self):
        cfg = load(self.cfg)
        key = "1"+"7"*10+"abcdef"
        self.assertEqual(history.clean_protocol([key,"正文 "+key],cfg,[dict(key=key)]),
                         [key,"正文 <手机号>abcdef"])
        self.assertEqual(model.plain("a[0][1] < 3"),"a[0][1] < 3")

    def test_backoff(self):
        cfg = load(self.cfg)
        fake = subprocess.CompletedProcess([],7,b"")
        with patch.object(subprocess,"run",side_effect=[fake,subprocess.TimeoutExpired([],10),
                      subprocess.CompletedProcess([],0,b""),fake]) as run,patch("time.sleep") as sleep:
            with self.assertRaisesRegex(ValueError,"退出异常"):
                history.invoke(cfg,"提取",[])
            self.assertEqual(run.call_count,4)
            self.assertEqual([c.args[0] for c in sleep.call_args_list],[2,4,8])
        with patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,b"{}")) as run:
            with self.assertRaises(ValueError):
                history.invoke(cfg,"提取",[])
            self.assertEqual(run.call_count,1)

        refusal = subprocess.CompletedProcess([],5,b'{"type":"final","reason":{"kind":"refused"}}')
        with patch.object(subprocess,"run",return_value=refusal) as run:
            with self.assertRaisesRegex(ValueError,"拒答"):
                history.invoke(cfg,"提取",[])
            self.assertEqual(run.call_count,1)

    def test_recall(self):
        page = {k:"其他" for k,_ in model.SECTIONS}
        page.update(id="KB-one",title="白屏",summary="复现",cause="帧丢失 E450 frame.ts reloadFrame()")
        row = dict(id="test",date="2026-12-01",title="封面空了",body="无"*200+" frame.ts",tags=[],
                   status="auto",confidence="中",type="经验")
        self.assertEqual(next(model.recall([row],[page],1))["candidates"],["KB-one"])


if __name__=="__main__":
    if sys.argv[1:]==["--mock"]:
        fake()
    else:
        unittest.main(verbosity=2)
