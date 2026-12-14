# coding: utf-8
"""从已脱敏的会话事实生成 T0 Markdown 交接卡，不直接入库。"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re


def line(value):
    if (not isinstance(value,str) or not value.strip() or len(value)>500
            or value.strip() in ('未知','待补','【填写】') or len(value.splitlines())!=1
            or '\n' in value or '\r' in value):
        raise ValueError('需要非空、单行、最长 500 字的真实字段')
    return value.strip()


def render(data,now):
    if not isinstance(data,dict):
        raise ValueError('输入须为对象')
    project = line(data.get('project','_global'))
    title,source = line(data.get('title')),line(data.get('source'))
    if (not re.fullmatch(r'[\w .()（）+-]{1,90}',project) or project.strip('. ')!=project
            or re.match(r'(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)',project)):
        raise ValueError('请用项目短名或 _global')
    if len(title)>160 or not re.fullmatch(r'.+#[\w.-]{1,48}',source):
        raise ValueError('标题最长 160 字，来源须带 #段号')
    tags,evidence = data.get('tags',[]),data.get('evidence')
    if not isinstance(tags,list) or not isinstance(evidence,list) or not evidence:
        raise ValueError('tags 和 evidence 须为数组，证据不得为空')
    unresolved = line(data.get('未决项'))
    kind = '项目经验' if unresolved=='无' else '未决'
    content = {k:line(data.get(k)) for k in ('版本','已确认','验证范围','未决项','下一步')}
    token = hashlib.sha256(json.dumps([source,title,content],sort_keys=True).encode()).hexdigest()[:14]
    header = dict(id='EXP-'+now.strftime('%Y%m%d')+'-'+token,type=kind,project=project,title=title,
                  tags=[line(t) for t in tags],date=now.date().isoformat(),source=source,
                  evidence=[line(e) for e in evidence],status='auto',confidence='中' if kind=='项目经验' else '低')
    def scalar(v):
        return json.dumps(v,ensure_ascii=False) if isinstance(v,list) or v in (source,title,project) else v
    text = '---\n'+''.join(k+': '+scalar(v)+'\n' for k,v in header.items())+'---\n'
    text += '# '+title+'\n\n交接时间 '+now.isoformat(timespec='seconds')+'。续接前先复查构建和工作区状态。\n\n'
    return text+''.join('- '+k+'：'+v+'\n' for k,v in content.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path,help='UTF-8 JSON 事实')
    parser.add_argument('output',type=Path,help='新建 Markdown 文件，拒绝覆盖')
    args = parser.parse_args()
    try:
        value = render(json.loads(args.input.read_text(encoding='utf-8-sig')),datetime.now().astimezone())
        with args.output.open('x',encoding='utf-8',newline='\n') as f:
            f.write(value)
        print('交接卡已生成',args.output)
    except (OSError,ValueError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
