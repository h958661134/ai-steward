# coding: utf-8
"""按原话和已确认信息选下一步。不写状态，不执行任务。"""
import argparse
import json
from pathlib import Path
import re
import unicodedata

# 触发词、默认顺序、必填字段。routing.md 的表格从这里生成。
ROWS = [
    ('回邮件 写邮件 拟邮件 通知 通报 会议邀请', 'C', '收件对象 目的 事实来源'),
    ('会议纪要 会议待办 行动项 待办 任务清单', 'T', '会议记录或任务'),
    ('复盘 踩坑 经验教训 下次避免', 'R', '会话或过程记录'),
    ('交接 换窗口 接着干 总结本次对话', 'H', ''),
    ('总结 提炼 摘要 要点', '', '源材料'),
    ('量化目标 验收标准 怎么算完成 成功指标', 'Q', '对象 结果'),
    ('带我学 教我 出练习 讲一课', 'L', '主题'),
    ('读懂 调用链 解释代码 带我读 入口在哪 查API', 'S', '文件或仓库 符号或功能'),
    ('验证一下 只验证 回归测试 验证修复 通过了吗', 'V', '版本 目标 验收项 设备'),
    ('偶现 概率性 时好时坏 无法复现', 'FD', '机型 版本 步骤 预期 实测'),
    ('bug 排障 定位 报错 闪退 白屏 崩溃 卡顿 测试失败 修复 修好', 'D', '预期 实测 版本 机型 日志或步骤'),
    ('拆任务 实施计划 开发计划 拆步骤', 'P', '方案或规格'),
    ('方案 设计 选型 怎么做 架构', 'B', '对象 预期行为 约束'),
    ('实现 写代码 加功能 改代码 补测试 重构', 'IV', '变更范围 验收项 测试入口'),
]
SKILLS = dict(G='steward-grill', V='steward-verify', D='steward-debug',
              H='steward-handoff', T='steward-tasks', B='steward-brainstorm')
FIELDS = {c[:1]: f.split() for _, c, f in ROWS}
MODIFY = ('修复','修好','改代码','改掉')
SPECIAL = {'不改代码':'I','只分析':'I','先别修':'I','不要验证':'V','别跑测试':'V',
           '只定位':'I','不要问':'G','别问了':'G','不要改代码':'I','不要改':'I',
           '不要修复':'I','只读':'I','不运行':'V','不跑测试':'V','不验证':'V',
           '只给建议':'I','别动代码':'I','不动代码':'I','别改代码':'I','禁止实施':'I'}
LEGACY = ('ai使用月报','导出团队模板包','导入团队模板包','合并历史提问','整理历史提问',
          '做成skill','写周报','写述职')
ALIASES = {'版本':'构建','机型':'设备','设备':'机型','预期行为':'预期','目标':'对象',
           '验收项':'验收标准','方案或规格':'已选方案 规格','日志或步骤':'日志 步骤',
           '会议记录或任务':'会议记录 任务','会话或过程记录':'会话 过程记录',
           '文件或仓库':'文件 仓库','符号或功能':'符号 功能'}
MENU = '选择 G 澄清/Q 目标/B 方案/P 计划/F 复现/D 排障/I 实现/V 验证/H 交接/T 待办/C 沟通/R 复盘/S 读码/L 学习。'


MATERIAL = re.compile(r'(?:材料|日志|文件|原文|引用|附件)\s*:')
PAUSE = re.compile(r'(?:^|[\s,。;，])(?:请|麻烦)?(?:先)?(?:停一下|暂停|停手|停止(?:执行|操作|修改)?'
                   r'|取消(?:操作|任务)?|等一下|等等|别动|停)(?:$|[\s,。;，！!吧了])')
RESTRICT = re.compile(r'不要|禁止|别(?:跑|动|改|修|写|做|执行|操作|实施)|不(?:改|动|运行|验证|要|允许)'
                      r'|只(?:分析|定位|读|验证|给建议|看|给方案|要方案|交草稿)|先别|无需|不能|暂缓')


def clean_line(line):
    s = unicodedata.normalize('NFKC',line).casefold().strip()
    if s.startswith(('>', '\x60\x60\x60', '~~~', '材料:', '日志:', '文件:', '原文:')):
        return ''
    for a,b in ('“”','「」','‘’','""',"''",'\x60\x60'):
        s = re.sub(a+'[^'+b+']*(?:'+b+'|$)', ' ', s)
    s = MATERIAL.split(s,1)[0]
    s = re.sub(r'(?:https?://|[a-z]:[\\/]|\.{0,2}/)\S+|[^\s，。,:;]+[.](?:ets|ts|md|log|txt|json|py|hap)\b', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def instructions(text):
    """仅首行可以增加动作。材料边界前的后续行只能缩小授权。"""
    lines = unicodedata.normalize('NFKC',text).splitlines()
    first = clean_line(lines[0]) if lines else ''
    limits = []
    for i,line in enumerate(lines):
        if line.lstrip().startswith(('>', chr(96)*3, chr(126)*3)):
            break
        if i:
            other = clean_line(line)
            if RESTRICT.search(other) or PAUSE.search(other):
                limits.append(other)
        if MATERIAL.search(line):
            break
    return first,' '.join(limits)


def pattern(word):
    if word=='bug':
        return r'(?<![a-z0-9_])bug(?![a-z0-9_])'
    if word=='查API':
        return r'查\s*api(?![a-z0-9_])'
    if word=='通知':
        return r'通知(?!栏|开关|权限|中心|服务|设置|图标|渠道|消息|组件|管理|模块|页面|弹窗)'
    if word=='定位':
        return r'定位(?!权限|服务|开关|模块|功能|信息|坐标|精度|接口|组件)'
    return re.escape(word)


def fault(s):
    # 显式代号不享有豁免。用同一张表判断 F/D，避免分支中的故障词漂移。
    return any(re.search(pattern(w),s) for words,code,_ in ROWS if 'D' in code
               for w in words.split()) or bool(re.search(r'故障|异常|缺陷|排查|fix\b',s))


def normalize_request(s):
    # 同义动作归一，保留原话在调用方的状态中。
    s = re.sub(r'(?:跑|做|过)(?:一下|下|一遍|个|次)?回归(?!测试)', '回归测试', s)
    s = re.sub(r'修(?:一下|下|一修|掉)', '修复', s)
    s = re.sub(r'黑屏|卡死|死机|无响应|打不开|不动了|没反应|进不去|点不动', '故障',s)
    return s


def split_actions(s,start):
    # “验证修复”仍是复验，“修复并验证”有先后顺序。只有显式动作才切段。
    return re.split(r'然后|接着(?=\s*(?:'+start+r'))|再(?=\s*(?:'+start+
                    r'))|并且|并(?=\s*(?:验证一下|只验证|回归测试|验证修复))|→',s)


def value_ok(x):
    if not isinstance(x,str):
        return False
    s = re.sub(r'\s+','',unicodedata.normalize('NFKC',x)).casefold()
    if any(unicodedata.category(c)=='Cf' for c in s):
        return False
    return s not in ('','无','未知','待补','待定','待确认','未核实','null','待补充','待提供',
                     'n/a','na','none','-','—','unknown','tbd','todo','pending','未提供','unassigned') and not re.search(
        r'【(?:假设|推断|填写)】|<.+?>|^(?:待验证|待核实|未验证|未运行|未执行|占位)(?:$|[，,:。])',s)


# 通用槽位允许自由文本。关键门槛还须排除否定、计划、占位及无定位信息的描述。
UNRESOLVED = re.compile(
    r'待(?:补|查|定|核|验|确认|选择|选案|执行|运行|提供|测)|占位|仅有?计划|尚未|还没'
    r'|(?:未|没(?:有)?|不曾)(?:查明|核实|运行|执行|验证|复测|跑|测|确认|选|决定|提供|定位|提交)'
    r'|(?:没有|无|缺少)(?:对照|根因|证据|报告|结论|回执|输出)|推测|猜测|无法(?:确认|区分|定位)'
    r'|^(?:建议|推荐|请补|请提供|计划|假设|可能|未决|不确定|不清楚|未查|未做|待办|未定|暂未)')
REF = re.compile(r'(?<![a-z0-9_])(?:p|l|run|case|段|行|运行|观察点)[-_]?\d+|#[\w.-]+|:\d+'
                 r'|[\w.-]+\.(?:jsonl?|log|txt|md|html|csv|xml|png)\b|第\d+[段行]', re.I)


def proof(key,fields):
    raw = fields.get(key)
    if not value_ok(raw):
        return False
    s = unicodedata.normalize('NFKC',raw).strip()
    if UNRESOLVED.search(re.sub(r'\s+','',s)):
        return False
    if key=='已选方案':
        return not re.search(r'或|任选|都行|随便|[Aa]\s*[/、]\s*[Bb]|未选|不选|没定',s)
    if not REF.search(s):
        return False
    if key=='根因证据':
        return bool(re.search(r'对照|仅改|只改|单变量|仅切换|只切换|仅改变|仅调整|只调整|唯一差异',s))
    return True


def plan(text, state):
    fields, done = state.get('fields',{}), state.get('done',[])
    original, rounds = state.get('text',text), state.get('rounds',0)
    limit = state.get('max_rounds',2)
    if (not isinstance(fields,dict) or not isinstance(done,list) or type(rounds)!=int
            or rounds<0 or type(limit)!=int or limit not in (1,2) or not isinstance(original,str)):
        raise ValueError('状态字段无效')
    if re.match(r'^新任务(?:\s|[:：]|$)',text.strip()):
        new = re.sub(r'^新任务[\s:：]*','',text.strip())
        return plan(new or ' ',{'max_rounds':limit})
    s, more = instructions(original)
    answer, later = instructions(text)
    if more or later or PAUSE.search(answer) or PAUSE.search(s):
        return dict(v=1,route=['G'],matched=[],missing=['执行范围'],next=None,skill=None,
                    notes='暂停旧路线。先核对全部限制，按最新权限重建状态。')
    if original!=text and RESTRICT.search(answer):
        # 续答新增限制先锁住旧任务。纯“不要问”另由轮数处理。
        if answer not in ('不要问','别问了'):
            return dict(v=1,route=['G'],matched=[],missing=['执行范围'],next=None,skill=None,
                        notes='续答含新限制，先更新原指令并清空受影响的完成项。')
    matched, notes, route = [], [], ['G']
    blocked = set()

    def has(key):
        return any(proof(n,fields) if n=='已选方案' else value_ok(fields.get(n))
                   for n in [key]+ALIASES.get(key,'').split())

    def result(step=None, gaps=(), note=''):
        return dict(v=1, route=route, matched=matched, missing=list(dict.fromkeys(gaps)),
                    next=step, skill=SKILLS.get(step), notes=' '.join(notes+[note]).strip())

    def stop(reason):
        route[:] = ['G']
        return result(None,['场景选择'],reason+' '+MENU)

    if text.strip() in ('复制','放弃'):
        route.clear()
        return result(note='只复制并按原流程归档。' if text.strip()=='复制' else '放弃，不归档。')
    if not s:
        return stop('无有效指令，材料不参与路由。')
    compact = s.replace(' ','')
    if any(w in compact for w in LEGACY):
        route.clear()
        return result(note='转原管家对应流程。')
    prompt = any(w in compact for w in ('只写提示词','只写prompt','整理成标准prompt','怎么问ai','写成提示词'))
    ask = any(w in s for w in ('只澄清','先问我','grill-me'))
    if prompt and '只澄清' in s:
        return stop('只澄清与只写提示词冲突。')
    if re.search('发送|发出|建单|提交|上线',s):
        notes.append('仅交草稿，禁止发送、建单、提交或上线。')
    explicit = re.match(r'^\[([^\]]*)\]',s)
    if s.startswith('[') and not explicit:
        return stop('代号未闭合。')
    if explicit:
        s = s[explicit.end():]
    # 局部禁止项不能删掉其余委派，也不能借此授权修改受限对象。
    boundary = r'(?:禁止|别|不要|不可|不准|不)(?:修改|改动|动|改)(?:现有|原有)?(?:接口|逻辑|协议|数据结构|样式|布局|签名|业务逻辑|api)'
    if re.search(boundary,s):
        notes.append('保留原话的局部禁改范围，冲突时停止。')
        s = re.sub(boundary,' ',s)
    s = normalize_request(s)
    for word in sorted(SPECIAL,key=len,reverse=True):
        if word in s:
            blocked.add(SPECIAL[word])
            s = s.replace(word,'定位' if word=='只定位' else ' ')
    code_by_word = {w:c[:1] for words,c,_ in ROWS for w in words.split()}
    for w in sorted(code_by_word,key=len,reverse=True):
        expr = r'(?:不要|无需|禁止|不用|先别|别|不)\s*'+pattern(w)
        if re.search(expr,s):
            blocked.add('I' if w in MODIFY else code_by_word[w])
            s = re.sub(expr,' ',s)
    if re.search('不(?!错|同|见|到|了|能打开|一致|变|丢|保留|生效|显示)|禁止|无需|别(?!名|太(?:复杂|繁琐|啰嗦)(?:$|[，,。！! ]))|莫要|勿|拒绝',s):
        return stop('存在未解析的限制。')
    if 'I' in blocked:
        notes.append('禁止实施或改代码。')
    if 'V' in blocked:
        notes.append('禁止运行验证，只列已有证据和未验证项。')
    actions, needs = [], []
    digest = False
    if explicit:
        seq = [x.strip().upper() for x in explicit[1].split('>')]
        if any(not x or (x not in FIELDS and x!='G') for x in seq) or 'G' in seq[1:]:
            return stop('代号或顺序错误。')
        actions = [x for x in seq if x!='G']
        ask = ask or not actions
        if 'I' in actions and 'D' not in actions and not any(w in s for w in ROWS[-1][0].split()):
            return stop('不能仅凭代号进入实施。故障修复必须先定位。')
        if (prompt or ask) and actions:
            return stop('代号与交付范围冲突。')
    elif not (prompt or ask):
        start = '|'.join(pattern(w) for w in code_by_word)
        parts = split_actions(s,start)
        for part in parts:
            for i,(words,code,_) in enumerate(ROWS,1):
                found = [w for w in words.split() if re.search(pattern(w),part)]
                if i==11 and '故障' in part:
                    found.append('故障')
                if not found:
                    continue
                matched.append(dict(row=i,words=found))
                if i==5:
                    digest = True
                if i in (10,11) and any(w in part for w in MODIFY):
                    code += 'IV'
                if i==13 and re.search('实现|写代码',part):
                    code += 'IV'
                actions.extend(code)
                break
            else:
                if part.strip(' ,。;，') and len(parts)>1:
                    needs.append('意图顺序')
    vague = re.search(r'(?:处理|优化|搞|弄|调|调整|改进)(?:一?下|一?点)|(?:调调|看看|弄弄|搞搞|改改)'
                      r'|(?:好|快|顺|流畅|舒服|美观|稳定)一?点|跟.{1,8}一样',s)
    pronoun = re.search('那个|这个|它|这些|那些|那里|这块|那块|这边|那边',s)
    # 明确命中某场景时，“看看”之类礼貌前缀不应成为额外的动作缺口。
    if actions or digest:
        vague = False
    underspecified = re.search(r'(?:写|做|补|加).{0,6}(?:测试|用例)|改|调整|优化|处理|搞|弄|调试|排查',s)
    if not (actions or digest or prompt or ask) and underspecified:
        ask = True
    if not (actions or digest or prompt or ask or vague or pronoun):
        return stop('未匹配或全部禁用。')
    if digest and actions:
        return stop('请先选择材料提炼或其他交付物。')
    if digest:
        notes.append('转管家 digest，按段号核对。')
        needs.append('源材料')
    if prompt or ask:
        notes.append('仅给提示词预览，等待确认。' if prompt else '仅给任务卡。')
    fixed = 'B' not in done and (has('方案或规格') or re.search('已定方案|定稿|明确规格',s))
    for code in actions:
        if code=='P' and 'B' not in route and not fixed:
            route.append('B')
        if route[-1]!=code:
            route.append(code)
        if code=='I':
            route.append('V')
        if code=='F':
            route.append('D')
    if 'I' in route and fault(s) and 'D' not in route:
        return stop('故障修复必须先定位。')
    if set(route)&(blocked-{'G','V'}) or (digest and '' in blocked):
        return stop('要求与禁止项冲突。')
    if 'I' in route and 'V' in blocked:
        return stop('实施必须验证，当前禁止运行。')
    if 'I' in route and any(x in route[route.index('I')+1:] for x in ('B','D')):
        return stop('先选案或定位，再实施。')
    if not (actions or digest):
        needs.extend(['目标','对象','范围','验收标准'])
    if pronoun:
        needs.append('指代')
    if vague:
        needs.append('具体动作')
    if re.search('同时|顺便|以及|还要|又要|(?:和|并)(?:写邮件|拟邮件|设计|交接|整理|排障)',s) and not explicit:
        needs.append('意图顺序')
    if not explicit and 'D' in route and 'I' in route and '设计' in s and 'B' not in route:
        needs.append('意图顺序')
    for code in route[1:]:
        if code!='P':
            needs.extend(FIELDS[code])
    if 'I' in route:
        notes.append('实施后必须用新证据核验。')
    if '机型' in needs and '设备' in needs:
        needs.remove('设备')
    if '步骤' in needs and '日志或步骤' in needs:
        needs.remove('日志或步骤')
    gaps = [n for n in needs if not has(n)]
    if gaps:
        if rounds>=limit or 'G' in blocked or text.strip() in ('不要问','直接做','别问了','先这样','开始吧'):
            return result(None,gaps,'停止问询，仅交待补卡，禁止执行。')
        return result('G',gaps,'按依赖合并缺项，最多%d轮。'%limit)
    if done[:1]==['G']:
        done = done[1:]
    if done!=route[1:1+len(done)]:
        raise ValueError('done 必须是原路线已完成前缀')
    for pos,code in enumerate(route[1:]):
        before = route[1:pos+1]
        if code=='D' and 'F' in before:
            lack = [n for n in ('失败样本','有效对照') if not proof(n,fields)]
            if not lack and fields['失败样本'].strip()==fields['有效对照'].strip():
                lack.append('有效对照')
            if lack:
                return result(None,lack,'停在采样计划。')
        if code in ('I','P') and 'B' in before and not proof('已选方案',fields):
            return result(None,['已选方案'],'等待用户选案。')
        if code=='I' and 'D' in before and not proof('根因证据',fields):
            return result(None,['根因证据'],'缺可区分假设的实验对照，禁止实施。')
        if code=='V' and 'I' in before and not proof('测试输出',fields):
            return result(None,['测试输出'],'缺本次实施输出，不得报通过。')
        if code=='V' and pos<len(done) and not proof('验证结果',fields):
            return result(None,['验证结果'],'缺本次验证矩阵或报告引用，不得报通过。')
        if pos>=len(done):
            return result(code,note='按对应技能处理。' if code in SKILLS else '仅给对应模板与缺口，未移植。')
    return result(note='字段已齐，按限定交付。' if len(route)==1 else '路线已结束，核对证据后交付。')


def main():
    parser = argparse.ArgumentParser(description='离线路由，状态格式见 references/routing.md')
    parser.add_argument('--text',required=True,help='用户原话，仅首行增加动作，后续行检查限制')
    parser.add_argument('--state',type=Path,help='只读 WORK/route.json')
    args = parser.parse_args()
    try:
        if not args.text.strip():
            raise ValueError('输入为空')
        state = json.loads(args.state.read_text(encoding='utf-8-sig')) if args.state and args.state.exists() else {}
        if not isinstance(state,dict):
            raise ValueError('状态须为 JSON 对象')
        obj = plan(args.text,state)
    except (OSError,ValueError) as exc:
        print(json.dumps(dict(v=1,route=[],matched=[],missing=['输入'],next=None,skill=None,notes=str(exc)),ensure_ascii=False))
        return 2
    print(json.dumps(obj,ensure_ascii=False))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
