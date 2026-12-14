import json,sys,os
from pathlib import Path
req = json.loads(sys.stdin.buffer.read())
calls = Path(os.environ["CALLS"])
with calls.open("a",encoding="utf8") as f:
    f.write(json.dumps(req,ensure_ascii=False)+"\n")
out = []
for d in req["data"]:
    if "entries" in d:
        source=d["entries"][0]
        title,body={
            "流程":("提交前检查流程","检查差异后执行测试，再提交。"),
            "经验":("解决闪退疑难 bug","闪退问题已有解决记录，复用前须核对构建与复现条件。"),
            "AI用法":("纠正版本引用","将会议定稿与旧版区分，按最终确认的版本更正。")
        }[source["type"]]
        out.append(dict(key=d["key"],title=title,body=body))
        continue
    text = str(d["lines"])
    assert "TOOL_RAW" not in text and "@example.invalid" not in text
    if os.getenv("FAIL") and "BUG-06" in text:
        sys.exit(4)
    line = next(x for x in d["lines"] if "BUG-" in x[1])
    ref = line[1].split("BUG-")[1][:2]
    tag,t,title = ("质量","经验","解决闪退疑难 bug")
    if "背景" in text:
        tag,t,title = "架构","上下文卡","项目背景 Stage V2"
    if "提交流程" in text:
        tag,t,title = "影响力","流程","代码提交流程"
    if "方案" in text:
        tag,t,title = "技术深度","决策","设计选用本地方案"
    if "纠正" in text:
        tag,t,title = "成长","AI用法","纠正模型错误"
    if "交付" in text or "返工" in text:
        tag,t,title = "交付","工作记录",line[1].split("BUG-")[0].strip()
    if "模板" in text:
        tag,t,title = "影响力","模板","复用测试模板"
    if "未决" in text:
        tag,t,title = "待办","未决","缺少测试设备"
    if "阶段总结" in text:
        tag,t,title = "总结","项目经验","阶段总结"
    entries=[dict(segment=line[0],title=title,type=t,tags=[tag],body=line[1],evidence=["BUG-"+ref])]
    errors=[]
    if "纠正" in text:
        errors.append(dict(skill="ai-steward",input="概括 "+ref,actual="错引版本",expected="使用定稿",
                           failure_type="错引版本"))
    out.append(dict(key=d["key"],entries=entries,failures=errors))
print(json.dumps(dict(type="session",sessionId="s")))
print(json.dumps(dict(type="final",sessionId="s",reason=dict(kind="completed"),text=json.dumps(out))))
