"""使用真实 CLI、真实 ZIP 与手写的无头响应模拟器。每次新建测试目录。"""
import os,sys,subprocess,json,zipfile,re,tempfile,hashlib
from pathlib import Path
from datetime import date,timedelta
from urllib.parse import unquote

here = Path(__file__).resolve().parent
s = here.parents[1]
sandbox = tempfile.TemporaryDirectory(prefix="steward-flow-")
d = Path(sandbox.name)
print(d,flush=True)
exports=d/"exports"
native=d/"native"
home=d/"home"
root=d/"我的经验"
calls=d/"calls.jsonl"
for path in [exports,native,home]:
    path.mkdir()
env = dict(os.environ,USERPROFILE=str(home),AI_STEWARD_HOME=str(home),
           CALLS=str(calls),PYTHONDONTWRITEBYTECODE="1")
env.pop("DSH_SESSION_ID",None)
def run(script,*args,fail=False,code=0):
    proc=subprocess.run([sys.executable,"-X","utf8","scripts/"+script+".py",*map(str,args)],
                 cwd=str(s),env=dict(env,FAIL="1" if fail else ""),capture_output=True)
    out=proc.stdout.decode().strip()
    err=proc.stderr.decode().strip()
    with (d/"test.log").open("a",encoding="utf8") as f:
        print(script,args,proc.returncode,out,err,file=f)
    assert proc.returncode==code,(script,args,proc.returncode,out,err)
    return out
def read(p):
    return p.read_text(encoding="utf8")
def obj(p):
    return json.loads(read(p))
def put(p,v):
    p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf8")
def listing():
    return obj(root/"_inbox/index.json")
def ago(n):
    return str(date.today()-timedelta(days=n))
run("memory","init",root)
conf=root/"_config.json"
cfg=obj(conf)
cfg.update(aliases={"Apollo":"星舟"},sources=[dict(kind="dsh",path=str(native)),dict(kind="export",path=str(exports))],batch_size=3,
           command=[sys.executable,"-X","utf8",str(here/"mock.py")],top_k=2)
put(conf,cfg)
projects="星舟 星舟 星舟 晴空 晴空 晴空 木星 木星 木星 星舟 晴空 木星 星舟 晴空 木星 星舟 晴空 木星 星舟 星舟".split()
topics="背景StageV2 提交流程检查差异再测试 提交流程先检查再执行测试 解决闪退 纠正AI出错 关键交付进行中 线上问题返工 解决闪退 方案选本地 纠正AI出错 纠正AI出错 完成交付 测试模板 未决设备 阶段总结 交付验收通过 提交流程 解决闪退 解决闪退 已交付关键代码".split()
questions=[
 "下次在相册模块提问要带上哪些约束？","我提交前要先做什么？","梳理一次提交前检查，先看差异再跑验证。",
 "折叠屏旋转闪退，修复后两种形态都回归了吗？","错了，应该按会议定稿，不是第一版。","平板交付还有哪步？",
 "记录这次发布后的返工，暂时没有复盘。","冷启动时偶发崩溃的原因确认了吗？","比较本地和远程缓存，决定只在本地保存。",
 "管家引错版本，只保留最后拍板的结论。","AI 这条不是定稿，按最后确认的版本更正。","验收完成，请把本次交付结果汇总一下。",
 "把单测需求抽成带模块名变量的模板。","还缺真机，先列未决项。","梳理这个迭代的得失。",
 "回顾这次提交的验收结果。","整理旧版提交流程。","修过后台切换闪退了吗？","横屏闪退需要一张交接卡。","这次提交已经验收，帮我归纳关键交付。"]
assert len(topics)==len(projects)==20
def session(i):
    rows=[dict(version=4,sessionId="sid"+str(i),cwd=str(d/projects[i]),createdAt=ago(21)),
          dict(seq=1,type="turn/start"),dict(seq=2,type="user/message",source="human",text=questions[i]),
          dict(seq=3,type="tool/result",text="TOOL_RAW"),dict(seq=4,type="assistant/message",text="错误草稿 TOOL_RAW"),
          dict(seq=5,type="assistant/message",text=topics[i]+" BUG-%02d"%i),
          dict(seq=6,type="turn/end",reason=dict(kind="completed"))]
    return "".join(json.dumps(x,ensure_ascii=False)+"\n" for x in rows)
with zipfile.ZipFile(exports/"a.zip","w",compression=zipfile.ZIP_DEFLATED) as z:
    z.writestr("session.v4.jsonl",session(0))
    z.writestr("session.v3.jsonl","broken")
    z.writestr("subagents/session.v4.jsonl","broken")
    z.writestr("../escape.txt","bad")
for i in range(1,18):
    day=ago(201 if i==16 else 21)
    (exports/("%02d"%i+(".txt" if i%2 else ".md"))).write_text(
        f"Session-ID: sid{i}\nProject: {projects[i]}\nDate: {day}\n用户：{questions[i]} foo{chr(64)}example.invalid\n助手：{topics[i]} BUG-{i:02}\n",
        encoding="utf8")
assert json.loads(run("history",exports,code=1))["done"]==0 and not calls.exists()
cfg.update(headless_verified=True)
put(conf,cfg)
first = json.loads(run("history",exports,fail=True,code=1))
assert first["done"]==15 and first["errors"],first
def extraction_count():
    return sum("lines" in json.loads(line)["data"][0] for line in read(calls).splitlines())
count = extraction_count()
second = json.loads(run("history",exports))
assert second["done"]==3 and second["unchanged"]==15 and extraction_count()==count+1
assert not (d/"escape.txt").exists()
assert json.loads(run("history",exports))["unchanged"]==18
assert len(listing())==18 and all(r["status"]=="auto" for r in listing())
assert len(set(r["type"] for r in listing()))==9
assert (root/"_原始记录/projects/星舟/上下文卡.md").exists()
assert all((root/"_原始记录/projects"/p/"INDEX.md").exists() for p in projects)
git=d/"Apollo"
(git/".git").mkdir(parents=True)
(git/"src").mkdir()
result=json.loads(run("memory","search","--cwd",git/"src","--text","提交流程"))
assert result["project"]=="星舟" and [r["type"] for r in result["entries"]]==["上下文卡","流程"],result
work=Path(run("steward","session","--once").splitlines()[-1])
state=work/"route.json"
initial=obj(state)
assert initial==dict(fields={},rounds=0,max_rounds=1,done=[])
route=json.loads(run("route","--text","修复闪退","--state",state))
assert route["next"]=="G" and route["missing"] and route["route"]==["G","D","I","V"]
after=dict(initial,text="修复闪退",rounds=1,fields={"机型":"平板 A"})
put(state,after)
stop=json.loads(run("route","--text","平板 A","--state",state))
assert stop["next"] is None and stop["missing"] and "停止问询" in stop["notes"],stop
standalone=d/"standalone.json"
put(standalone,{k:v for k,v in after.items() if k!="max_rounds"})
again=json.loads(run("route","--text","平板 A","--state",standalone))
assert again["next"]=="G" and again["skill"]=="steward-grill",again
handoff=json.loads(run("route","--text","换窗口，写份交接"))
assert handoff["next"]=="H" and handoff["skill"]=="steward-handoff",handoff
card=d/"handoff.md"
put(d/"card.json",dict(project="星舟",title="解决闪退",tags=["质量","性能"],source="sid18#P3",
    evidence=["单号:BUG-18"],版本="B7",已确认=f"修复闪退 demo{chr(64)}example.invalid",验证范围="手机",未决项="无",下一步="补测平板"))
run("../subskills/steward-handoff/scripts/card",d/"card.json",card)
assert "补充" in run("memory","archive",card)
assert "新增 0" in run("memory","archive",card)
assert "demo@" not in "".join(read(root/r["path"]) for r in listing())
for n in [18,19]:
    path=native/"--project--"/str(n)
    path.mkdir(parents=True)
    (path/"session.v4.jsonl").write_text(session(n),encoding="utf8")
    (path/"session.v3.jsonl").write_text("invalid",encoding="utf8")
res=json.loads(run("curate","run"))
assert res["scan"]["done"]==1 and res["stale"]==1 and res["merge"]["pending"]>=1,res
assert "补充" in res["scan"]["hints"][0]
(d/"待确认-快照.md").write_text(read(root/"待确认合并清单.md"),encoding="utf8")
(d/"确认前索引.md").write_text(read(root/"INDEX.md"),encoding="utf8")
assert len(listing())==20 and len(set(x["source"].split("#")[0] for x in listing()))==20
assert len(set(x["project"] for x in listing()))==3
assert all((root/r["path"]).parent.joinpath("INDEX.md").is_file() for r in listing() if r["type"]=="工作记录")
eid=next(r["id"] for r in listing() if r["source"]=="sid18#P3")
run("memory","enrich",eid,"--impact","手机回归 20 次未复现","--evidence","单号:TEST-123")
assert not any(r["status"]=="merged" for r in listing())
cases=root/"_inbox/evolution/ai-steward/work/cases.jsonl"
assert len(read(cases).splitlines())==3
assert "错引版本" in read(cases.parent.parent/"自进化提案.md")
risk=read(root/"自评/风险.md")
for t in ["返工","进行中","中断","无凭证"]:
    assert t in risk,risk
run("skill_metrics","--dir",root/".skill-metrics","log","--minutes",4,"--outputs",1,"--accepted","是","--no-user-id")
pack=json.loads(run("whitebox","--start",ago(30),"--end",ago(0)))
assert pack["sources"]==19 and pack["runs"]==1
folder=Path(pack["directory"])
assert "手机回归 20 次未复现" in read(folder/"草稿.md")
for p in [folder/"草稿.md",folder/"证据包.md",root/"INDEX.md",*root.glob("_原始记录/projects/*/INDEX.md")]:
    for link in re.findall(r"\]\(([^)]+)\)",read(p)):
        assert (p.parent/unquote(link)).is_file(),link
for line in read(folder/"草稿.md").splitlines():
    if line.startswith("-"):
        assert "](" in line and line.endswith("。"),line
assert not (s/"scripts/schedule.py").exists()
before=listing()
repeat=json.loads(run("curate","run","--root",root))
assert repeat["scan"]["done"]==0 and repeat["merge"]["batch"]==res["merge"]["batch"]
assert listing()==before
events=[json.loads(x) for x in read(root/"_inbox/curate.jsonl").splitlines()]
assert len(events)==2 and [x["status"] for x in events]==["ok","ok"]
batch=res["merge"]["batch"]
temp=root/next(r["path"] for r in listing() if r["type"]=="流程" and r["project"]=="星舟")
original=read(temp)
temp.write_text(original+"改了",encoding="utf8")
run("curate","accept",batch,code=1)
temp.write_text(original,encoding="utf8")
run("curate","accept",batch)
assert any(x["status"]=="merged" for x in listing())
run("curate","accept",batch,code=1)
extra=d/"extra.json"
put(extra,dict(session="new",project="木星",entries=[dict(type="流程",segment="1",title="新流程",body="先查验收记录")]))
receipt=run("memory","archive",extra)
run("memory","undo",re.search("undo ([a-f0-9]+)",receipt)[1])
assert "新增 0" in run("memory","archive",extra)
assert not any(x["title"]=="新流程" for x in listing())
bad=d/"bad"
bad.mkdir()
(bad/"session.v4.jsonl").write_text(session(0),encoding="utf8")
(bad/"session.v99.jsonl").write_text("{}",encoding="utf8")
assert json.loads(run("history",bad))["skip_reasons"]["空会话"]==1
(bad/"session.v99.jsonl").unlink()
(bad/"session.v4.jsonl").write_text(session(0).rsplit("\n",2)[0],encoding="utf8")
assert json.loads(run("history",bad))["states"]=={"unfinished":1}
run("curate","run")
assert len(read(cases).splitlines())==3
work=Path(run("steward","session","--once").splitlines()[-1])
assert obj(work/"draft.json")["once"]
for i in range(2):
    put(extra,dict(session="multi",task="turn"+str(i),project="木星",entries=[]))
    assert "已归档" in run("memory","archive",extra,"--work",work)
    assert "新增 0" in run("memory","archive",extra,"--work",work)
assert len(read(root/".skill-metrics/usage.jsonl").splitlines())==3
put(extra,dict(session="redo",project="晴空",entries=[dict(type="工作记录",segment="P2",
    title="线上问题返工",body="需复查",evidence=["单号:FIX-99"])]))
msg=run("memory","archive",extra)
assert "未见复盘" in msg,msg
put(extra,dict(session="fixed",project="晴空",entries=[dict(type="工作记录",segment="P2",
    title="完成复盘",body="已补回归",evidence=["单号:FIX-99"])]))
run("memory","archive",extra)
assert read(root/"自评/风险.md").count("未见复盘")==1
bad_project=dict(session="bad",project="../outside",entries=[])
put(extra,bad_project)
run("memory","archive",extra,code=1)
assert not (root/"outside").exists()
run("memory","reviewed","ai-steward")
assert obj(root/"_inbox/proposals.json")==[]
assert read(s/"scripts/skill_metrics.py")==read(s/"deps/skill-factory/scripts/skill_metrics.py")
print("PASS",str(d),len(listing()),"rows after merges",len(risk.splitlines())-2,"alerts",pack)
