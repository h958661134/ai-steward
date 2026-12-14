# coding: utf-8
"""逐格重算核验状态，输入为经核对的脱敏台账，输出 JSON。"""
import argparse
from datetime import datetime, timezone
from itertools import product
import json
from pathlib import Path
import re
import unicodedata

AXES = ('item','build','device')


def moment(value):
    if not isinstance(value,str):
        raise ValueError('缺时间')
    when = datetime.fromisoformat(value[:-1]+'+00:00' if value.endswith('Z') else value)
    if when.tzinfo is None:
        raise ValueError('时间必须带时区')
    return when


def filled(value):
    if not isinstance(value,str):
        return False
    s = re.sub(r'\s+', '', unicodedata.normalize('NFKC',value)).casefold()
    if not s or any(unicodedata.category(c)=='Cf' for c in s):
        return False
    if s in ('无','未知','待补','待定','unassigned','-','—','无数据','无记录',
             'n/a','na','none','null','unknown','tbd','todo','pending','未提供','待填','待填写',
             '未测','未跑','未核验','未取证','无凭据','notrun','notexecuted','notverified','skipped'):
        return False
    return not re.search(r'【(?:填写|假设|推断)】|<[^>]+>|待(?:验证|核实|补充|确认|提供|执行|运行|补测)'
                         r'|(?:尚未|未|没(?:有)?)(?:验证|核实|执行|运行|测试|实测|跑|提供|采集)'
                         r'|(?:无|缺少|没有)(?:凭证|证据|输出|回执)|仅有?计划|占位符?',s)


def identifier(value):
    if not filled(value):
        raise ValueError('验收项、构建和设备不能为空或占位')
    return value.strip()


def assess(record, since, now):
    try:
        when = moment(record.get('time'))
    except ValueError:
        return '未验证','时间无效'
    if not since<=when<=now:
        return '未验证','已过期或时间晚于当前'
    if record.get('backend') not in ('native','probe','manual'):
        return '未验证','模拟或来源不明'
    if not all(filled(record.get(k)) for k in ('command','evidence','assertion')):
        return '未验证','命令、断言或证据不全'
    if record.get('checked') is not True or type(record.get('exit')) is not int:
        return '未验证','未经核对或缺退出码'
    if record.get('status')=='FAIL':
        return '失败','有有效失败证据'
    if record.get('status')=='PASS' and record['exit']==0:
        return '通过','本轮断言通过'
    return '未验证','阻塞、状态不符或命令异常'


def calculate(data):
    if not isinstance(data,dict):
        raise ValueError('需要对象')
    since,now = moment(data.get('since')),datetime.now(timezone.utc)
    if since>now:
        raise ValueError('核验起点不能在未来')
    axes = []
    for name in AXES:
        axis = data.get(name+'s')
        if not isinstance(axis,list) or not axis:
            raise ValueError('验收项、构建和设备须为非空无重复文本列表')
        values = [identifier(v) for v in axis]
        if len(set(values))!=len(values):
            raise ValueError('去除首尾空白后轴值重复：'+name)
        axes.append(values)
    groups = {key:[] for key in product(*axes)}
    records = data.get('records',[])
    if not isinstance(records,list):
        raise ValueError('records 须为数组')
    ignored = 0
    for row in records:
        if not isinstance(row,dict):
            raise ValueError('记录需为对象')
        # 缺键无法证明是范围外的记录。禁止把无法归属的失败当成 ignored。
        key = tuple(identifier(row.get(k)) for k in AXES)
        if key not in groups:
            ignored += 1
            continue
        state,why = assess(row,since,now)
        groups[key].append(dict(record=row,state=state,reason=why))
    cells = []
    priority = ('失败','未验证','通过')
    for key,attempts in groups.items():
        # 同格保留全部尝试。有效反例优先，未决路径不被成功记录覆盖。
        states = {x['state'] for x in attempts}
        state = next((v for v in priority if v in states),'未验证')
        reasons = list(dict.fromkeys(x['reason'] for x in attempts if x['state']==state))
        cells.append(dict(zip(AXES,key),state=state,reason='、'.join(reasons) or '缺测',attempts=attempts))
    counts = {k:sum(c['state']==k for c in cells) for k in priority}
    return dict(overall=next(k for k in priority if counts[k]),counts=counts,
                total=len(cells),ignored=ignored,cells=cells)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path,help='UTF-8 台账 JSON，格式见 references/matrix.md')
    args = parser.parse_args()
    try:
        print(json.dumps(calculate(json.loads(args.input.read_text(encoding='utf-8-sig'))),
                         ensure_ascii=False,indent=2))
    except (OSError,ValueError,TypeError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
