"""python -X utf8 回归.py  /  python -X utf8 回归.py --holdout。只在定稿后使用后者。"""
import sys, subprocess, ast, os, json, hashlib, argparse
from pathlib import Path

root=Path(__file__).resolve().parent
skills=root.parents[1]/"skills"
a=skills/"ai-steward"
v=skills/"steward-verify"
dest=root/"修复结果"
dest.mkdir(exist_ok=True)
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def save(name,obj):
    x=dest/name
    x.write_text(obj if isinstance(obj,str) else json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
    return x
def get(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))
def invoke(folder,name,*args,code=0):
    p=subprocess.run([sys.executable,"-X","utf8","scripts/"+name+".py",*map(str,args)],cwd=folder,
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),capture_output=True,encoding="utf8")
    assert p.returncode==code,(args,p.stdout,p.stderr)
    return p.stdout if not code else p.stderr
def route(i,text,state,code=0):
    args=["--text",text]
    if state is not None:
        args.extend(["--state",save(i+"-state.json",state)])
    p=subprocess.run([sys.executable,"-X","utf8","scripts/route.py",*map(str,args)],cwd=a,capture_output=True)
    assert p.returncode==code,(i,p.stdout,p.stderr)
    r=json.loads(p.stdout)
    assert set(r)==set("v route matched missing next skill notes".split()) and r["v"]==1
    save(i+".json",dict(text=text,state=state,result=r))
    return r

def score(locked):
    if locked:
        sealed=root/"留出集.json"
        assert sha(sealed)==(root/"封存.sha256").read_text().strip().lower()
        assert get(dest/"定稿.json")==hashes()
        cases=get(sealed)["cases"]
        assert len(cases)==20 and sum(c[0]=="明确" for c in cases)==5
    else:
        old=get(root/"spoken.json")
        assert len(old)==30
        cases=[["原题",text,seq,gap,{},"G" if gap else "H"] for text,seq,gap in old]
    rows=["|编号|类别|指令|预期路径 / 下一步 / 缺口|实际路径 / 下一步 / 缺口|符合|","|---|---|---|---|---|---|"]
    passed=clear=0
    for j,c in enumerate(cases,1):
        kind,text,seq,gap=c[:4]
        fields=c[4] if len(c)>4 else {}
        step=c[5] if len(c)>5 else "G"
        i=("T" if locked else "S")+f"{j:02}"
        r=route(i,text,dict(max_rounds=1,fields=fields))
        act="".join(r["route"])
        ok=act==seq and r["next"]==step and (gap in r["missing"] if gap else not r["missing"])
        passed+=ok
        clear+=kind=="明确" and ok
        rows.append("|"+"|".join([i,kind,text,seq+" / "+step+" / "+(gap or "无"),act+" / "+str(r["next"])+" / "+("、".join(r["missing"]) or "无"),"是" if ok else "否"])+"|")
        if not ok: print("MISS",rows[-1])
    label="留出" if locked else "原题"
    save(label+".md","\n".join(rows)+"\n")
    assert passed==len(cases),(passed,len(cases))
    print(label,passed,len(cases),f"明确 {clear}/5" if locked else "")
def gates():
    n=0
    for j,expected in enumerate(["根因证据","根因证据","根因证据","I","场景选择","场景选择","测试输出","测试输出","V",
                                 "已选方案","有效对照","执行范围","执行范围","执行范围","D","测试输出","验证结果","G","放弃","输入"],1):
        i=f"G{j:02}"
        old=get(root/"evidence"/(i+".json"))
        r=route(i,old["input"],old["state"],old["code"])
        if expected in ("G","I","V","D"):
            assert r["next"]==expected,(i,r)
        elif expected=="放弃":
            assert not r["route"] and not r["next"]
        else:
            assert r["next"] is None and expected in r["missing"],(i,r)
        if j==18:
            assert "最多1轮" in r["notes"]
        n+=1
    case=get(root/"evidence/G17.json")["state"]
    for num,value in enumerate(["未运行","待验证","N/A","尚未执行 run02#P7","只给了计划","-","占位符","待核实","报告.json"]):
        state=dict(case,fields=dict(case["fields"],验证结果=value))
        r=route("V"+str(num),"执行",state)
        assert ("验证结果" in r["missing"])==(num<8),(num,r)
        n+=1
    for num,s in enumerate(("[I]","[I] 修复崩溃","[I] 改代码解决 bug","[I] 改代码修好卡顿","[I] 改代码解决测试失败")):
        state=dict(case,fields=case["fields"],text=s,done=[])
        r=route("I"+str(num),"执行",state)
        assert r["next"] is None and "I" not in r["route"],r
        n+=1
    print("门槛及状态",n,"通过")
def matrix():
    def check(i,data,want):
        p=save(i+"-input.json",data)
        if want=="拒绝":
            save(i+".txt",invoke(v,"matrix",p,code=2))
        else:
            result=json.loads(invoke(v,"matrix",p))
            save(i+".json",result)
            assert result["overall"]==want,(i,result)
            if i=="M03":
                assert not result["ignored"]
    for k,want in enumerate(["未验证","未验证","失败","通过","未验证","未验证","未验证","失败","未验证","未验证","拒绝","失败"],1):
        i=f"M{k:02}"
        check(i,get(root/"evidence"/(i+"-input.json")),want)
    good=get(root/"evidence/M03-input.json")
    row=good["records"][0]
    for k,placeholder in enumerate(["","  ","\u3000","待定","N/A","待验证","未运行","\u200b"]):
        check("Axis"+str(k),dict(good,devices=[placeholder]),"拒绝")
        check("Key"+str(k),dict(good,records=[row,dict(row,status="FAIL",device=placeholder)]),"拒绝")
        check("Proof"+str(k),dict(good,records=[dict(row,evidence=placeholder)]),"未验证")
    print("矩阵 12 组复核，24 组空值和占位断言通过")
def hashes():
    return {str(f.relative_to(skills)):sha(f) for f in [a/"scripts/route.py",a/"references/grill-me.md",a/"references/routing.md",v/"scripts/matrix.py",v/"references/matrix.md",v/"SKILL.md"]}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout",action="store_true")
    opts=parser.parse_args()
    if opts.holdout:
        score(True)
    else:
        before=hashes()
        gates()
        matrix()
        score(False)
        for folder in [a,*sorted(skills.glob("steward-*"))]:
            result=invoke(skills/"skill-factory","lint_skill",folder)
            assert "100/100" in result
            save(folder.name+"-lint.md",result)
        assert before==hashes()
        save("定稿.json",before)
        print("7 个 lint 100/100")
