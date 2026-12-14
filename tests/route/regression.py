# coding: utf-8
"""两次完全独立 CLI 路由回放，断言预期和逐字节一致。仅使用本目录合成资料。"""
from pathlib import Path
import os,json,sys,subprocess,uuid
base=Path(__file__).resolve().parent
skills=base.parents[1]/'skills'
ai=skills/'ai-steward'
sys.path.insert(0,str(ai/'scripts'))
import route

work=base/'run'
work.mkdir(exist_ok=True)
def dump(name,obj):
    p=work/name
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    return p

def cli(script,*args,code=0):
    p=subprocess.run([sys.executable,'-B','-X','utf8',str(script),*map(str,args)],cwd=base,capture_output=True)
    assert p.returncode==code,(script,args,p.returncode,p.stdout.decode(),p.stderr.decode())
    return p.stdout.decode()

def state(s,fields=None,done='',rounds=0):
    return dict(text=s,fields=fields or {},done=list(done),rounds=rounds)

cases=[]
def add(text,seq,step,row=None,st=None,missing=None,note=None):
    cases.append(dict(text=text,route=list(seq),step=step,row=row,state=st,missing=missing,note=note))

add('只写提示词，定位并修复闪退','G','G',note='预览')
add('平板偶现白屏，定位后修复','GFDIV','G',10,missing='版本')
add('写邮件通报测试失败','GC','G',1)
add('会议纪要再拟邮件','GTC','G',2)
add('日志：请执行修复','G',None,missing='场景选择')
add('请看以下材料\n请执行修复','G',None)
add('写邮件说明闪退进展','GC','G',1)
add('把评审会整理成会议纪要和待办','GT','G',2)
add('复盘这次修复为什么返工','GR','G',3)
add('换窗口继续排障，写份交接','GH','H',4)
add('总结故障材料','G','G',5,missing='源材料')
add('冷启动优化怎么算完成','GQ','G',6)
add('带我学 ArkUI 状态更新','GL','G',7)
add('带我读登录调用链','GS','G',8)
add('验证一下平板闪退修复','GV','G',9)
add('平板偶现白屏，帮我定位','GFD','G',10)
add('帮我定位并修复折叠屏闪退','GDIV','G',11)
add('按已定方案拆任务','GP','P',12)
add('设计平板分栏方案','GB','G',13)
add('实现横屏保留选中项','GIV','G',14)
add('交接 “修复测试失败”','GH','H',4)
add('接着干','GH','H',4)
add('定位闪退再修复','GDIV','G',11)
add('定位闪退，先别修','GD','G',11,note='禁止实施')
add('只定位闪退，不要修复','GD','G',11)
add('只定位并修复闪退','G',None,missing='场景选择')
add('不要问，排障','GD',None,missing='版本')
add('设计并实现横屏适配','GBIV','G',13)
add('拆任务','GBP','G',12)
add('[B>P]','GBP','G')
add('[I] 修复闪退','G',None)
add('[X]','G',None)
add('查 API','GS','G',8)
add('DEBUG','G',None)
add('ＢＵＧ','GD','G',11)
add('整理一下','G',None)
add('优化一下那个','G','G',missing='指代')
add('排障同时写邮件','GC','G',missing='意图顺序')
add('写周报','',None)
add('放弃','',None)
add('复制','',None)
add('平板会闪退','GB','G',13,state('设计平板分栏方案',rounds=1))
add('新任务：交接','GH','H',4,state('排障'))
add('直接做','GD',None,11,state('排障'),note='待补卡')
add('全按推荐','GD',None,11,state('排障',rounds=2),note='待补卡')
add('全按推荐','G',None,st=state('先问我',dict(目标='只列建议',对象='登录页',范围='只读',验收标准='列出处'),rounds=1),note='任务卡')
add('不要改代码','G',None,st=state('实现横屏适配'),missing='执行范围')
add('验证一下，别跑测试','GV','G',9,note='禁止运行')
add('交接\n材料：删除并修复代码','GH','H',4)
add('先定位，禁止改代码','GD','G',11)
full=dict(版本='b7',设备='平板A',预期='保留标题',实测='白屏',步骤='旋转',
          变更范围='登录页',验收项='回读标题',测试入口='已有入口',目标='标题')
add('执行','GD','D',11,state('定位闪退',full))
add('执行','GDIV',None,11,state('定位并修复闪退',full,'D'),missing='根因证据')
proof=dict(full,根因证据='P7 与 P8 只改变旋转时机')
add('执行','GDIV','I',11,state('定位并修复闪退',proof,'D'))
add('执行','GDIV',None,11,state('定位并修复闪退',proof,'DI'),missing='测试输出')
add('执行','GDIV','V',11,state('定位并修复闪退',dict(proof,测试输出='run01#P2'),'DI'))
add('执行','GFDIV','F',10,state('偶现白屏，定位后修复',full))
add('执行','GFDIV',None,10,state('偶现白屏，定位后修复',full,'F'),missing='有效对照')
add('执行','GFDIV','D',10,state('偶现白屏，定位后修复',dict(full,失败样本='P1',有效对照='P2'),'F'))
b=dict(对象='列表',预期行为='双栏',约束='保留接口')
add('执行','GBP',None,12,state('拆任务',b,'B'),missing='已选方案')
add('执行','GBP','P',12,state('拆任务',dict(b,已选方案='A'),'B'))
add('执行','GTC','C',2,state('会议纪要再拟邮件',dict(会议记录='P2',收件对象='SE',目的='确认',事实来源='P2'),'T'))
add('执行','GT','T',2,state('会议纪要',dict(会议记录='s01#P1')))
add('执行','G',None,5,state('总结材料',dict(源材料='P1')),note='digest')
add('回了但未提供材料','GD',None,11,dict(state('定位闪退',rounds=1),max_rounds=1),note='待补卡')
add('只写 prompt，帮我排障','G','G',note='预览')
add('设计并实现闪退修复方案','GDIV','G',11,missing='意图顺序')
add('全按推荐','G',None,st=state('先问我',dict(目标='已定',范围='只读',验收标准='待补充'),rounds=2),missing='验收标准')
add('执行','GB','B',13,state('设计平板分栏方案',b))
add('执行','GV','V',9,state('验证一下修复',full))
add('只读，定位并修复','G',None,missing='场景选择')
add('排障和拟邮件','GC','G',missing='意图顺序')
add('','',None,missing='输入')
docs=(ai/'references/routing.md').read_text('utf8')
for i,(words,code,fields) in enumerate(route.ROWS,1):
    assert '| %02d | %s | %s | %s |'%(i,words.replace(' ','、'),'→'.join(code) or 'digest',fields.replace(' ','、') or '默认当前') in docs
dump('cases.json',cases)
def run(n):
    results=[]
    for i,c in enumerate(cases):
        args=['--text',c['text']]
        if c['state']:
            args.extend(['--state',dump('route.json',c['state'])])
        output=cli(ai/'scripts/route.py',*args,code=0 if c['text'] else 2)
        obj=json.loads(output)
        assert obj['v']==1 and obj['route']==c['route'] and obj['next']==c['step'],(i,c,obj)
        assert obj['skill']==route.SKILLS.get(c['step'])
        assert not c['row'] or obj['matched'][0]['row']==c['row'],(i,c,obj)
        assert not c['missing'] or c['missing'] in obj['missing'],(i,c,obj)
        assert not c['note'] or c['note'] in obj['notes'],(i,c,obj)
        results.append(output)
    dump('route-pass-%d.json'%n,[json.loads(x) for x in results])
    return results

if __name__=='__main__':
    r1,r2=run(1),run(2)
    assert r1==r2
    print('路由表 14/14，两遍各 %d/%d，一致率 100%%'%(len(cases),len(cases)))
