# coding: utf-8
"""按会次、段号、段内序号去重。仅输出预览，不更新清单。"""
import argparse
import json
from pathlib import Path


def preview(data):
    rows, seen = [], {}
    if not isinstance(data,list) or not data:
        raise ValueError('请提供非空任务数组')
    for item in data:
        if not isinstance(item,dict):
            raise ValueError('任务须为对象')
        row = {}
        for k in ('会次','段号','序号','决议','任务','责任人','期限','状态'):
            default = dict(责任人='待认领',期限='待定',状态='待办',决议='无').get(k,'')
            value = item.get(k) or default
            if not isinstance(value,str) or not value.strip() or any(c in value for c in '|\n\r'):
                raise ValueError(k+' 须为非空单行文本，不能含竖线')
            row[k] = value.strip()
        key = tuple(row[k] for k in ('会次','段号','序号'))
        if key in seen:
            if row!=seen[key]:
                raise ValueError('同一出处内容冲突，先核对：'+' / '.join(key))
            continue
        seen[key]=row
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path,help='UTF-8 行动项数组 JSON')
    args = parser.parse_args()
    try:
        rows = preview(json.loads(args.input.read_text(encoding='utf-8-sig')))
        print('| '+' | '.join(rows[0])+' |')
        print('|'+'---|'*len(rows[0]))
        for row in rows:
            print('| '+' | '.join(row.values())+' |')
    except (OSError,ValueError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
