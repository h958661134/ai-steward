"""按授权来源逐会话导入，复用 history 的排除检查、断点和去重。"""
import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
import memory as m
from memory import require,st


@dataclass
class Source:
    path: Path
    label: str
    loader: object

    def __str__(self):
        return self.label


def files(path,kind,cfg):
    import history as h
    for p in h.discover(path,kind=="dsh"):
        if kind=="text" and p.suffix.lower() not in (".md",".txt"):
            require(p!=path,"文本来源须为 TXT 或 Markdown")
            continue
        if kind=="dsh" and not h.SESSION.fullmatch(p.name):
            raise ValueError("dsh 需要原生会话文件或目录，ZIP 请选 export")
        yield Source(p,str(p),lambda project,root,p=p:h.read(p,cfg,project,root))


def connect(path):
    require(path.is_file(),"ZCode 需提供已授权的 SQLite 一致副本")
    db = sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)
    db.execute("pragma query_only=on")
    return db


def zread(path,session,cfg,override,root):
    import history as h
    raw,cwd,stamp,revert = session
    require(revert in (None,"null"),"ZCode 会话存在回退，请核对版本并导出文本")
    sid = m.sid_for("zcode-"+str(raw))
    if m.excluded(root,sid):
        return None
    users,parts,ends = [],[],[]
    pending = None
    size = 0
    with closing(connect(path)) as db:
        for mid,data in db.execute("SELECT id,data FROM message WHERE session_id=? ORDER BY time_created,id",(raw,)):
            msg = json.loads(data)
            role = msg["role"]
            if role not in ("user","assistant"):
                continue
            require(not msg.get("error"),"ZCode 会话有失败回合，请提供清理后的文本")
            if role=="assistant" and msg.get("finish") in ("tool-calls","tool_calls"):
                continue
            texts = []
            for (block,) in db.execute("SELECT data FROM part WHERE message_id=? ORDER BY id",(mid,)):
                part = json.loads(block)
                if part.get("type")=="text" and not part.get("synthetic") and not part.get("ignored"):
                    texts.append(part["text"])
            text = "\n".join(texts).strip()
            size += len(text.encode())
            require(text and size<=h.LIMIT,"ZCode 缺可见文本或会话过大")
            if role=="user":
                require(pending is None,"ZCode 同轮多条用户输入")
                if h.REFUSAL.search(text):
                    m.exclude(root,sid)
                    return None
                if not users and h.internal(text):
                    return None
                users.append(text)
                pending = text
            else:
                require(pending and msg.get("finish") in cfg.get("zcode_completed",["stop","end_turn"]),
                        "ZCode 无法确认回合完成")
                parts.extend([[str(len(parts)+1),"用户 "+pending],[str(len(parts)+2),"助手 "+text]])
                ends.append(len(parts))
                pending = None
    require(ends and not pending,"ZCode 无完整对话或缺最终答复")
    day = datetime.fromtimestamp(stamp/1000).date().isoformat()
    return sid,m.project(cfg,cwd,override or (None if cwd else "_global")),day,m.clean(parts,cfg),ends


def zcode(path,kind,cfg):
    require(cfg.get("zcode_verified") is True,"ZCode 格式待内网核实，先用脱敏文本导出")
    require(path.is_file(),"请明确指定已核验的 ZCode 一致副本文件")
    with closing(connect(path)) as db:
        rows = db.execute("SELECT id,directory,time_created,revert FROM session WHERE parent_id IS NULL "
                          "ORDER BY time_created,id")
        for row in rows:
            yield Source(path,str(path)+"#"+str(row[0]),lambda project,root,r=row:zread(path,r,cfg,project,root))


ADAPTERS = {"dsh":files,"text":files,"export":files,"zcode":zcode}


def discover(path,kind,cfg):
    require(kind in ADAPTERS,"来源仅支持 dsh/zcode/export/text")
    require(not path.is_symlink(),"不能以链接目录作为来源")
    yield from ADAPTERS[kind](path.expanduser().resolve(),kind,cfg)


def configured(cfg):
    # 老版本可能把候选位置写进了 sessions，不能从该值推导用户授权。
    selected = []
    for item in cfg.get("sources",[]):
        path = Path(item["path"])
        require(path.is_absolute() and item["kind"] in ADAPTERS,"请核实已授权来源的类型和绝对路径")
        selected.append((path,item["kind"]))
    return selected


def start(root,specs=None,interactive=False):
    import handbook
    import subprocess
    from collections import Counter
    import history as h
    root,cfg = m.config(root)
    if specs is not None:
        selected = []
        for spec in ([] if specs==["none"] else specs):
            kind,sep,value = spec.partition("=")
            require(sep and value.strip() and kind in ADAPTERS,"用 --source 类型=路径，可重复")
            p = Path(value).expanduser()
            require(not p.is_symlink(),"禁止链接来源")
            p = p.resolve()
            require(p!=root and p not in root.parents and root not in p.parents,"来源和经验库须分离")
            selected.append(dict(kind=kind,path=str(p)))
        with m.lock(root):
            cfg["sources"] = selected
            m.save(root/"_config.json",cfg)
    require("sources" in cfg,"先通过 init --source 明确授权来源")
    if not cfg["sources"]:
        print("从零开始，未授权任何补扫来源。")
        return 0
    def progress(n,total,failures):
        print(f"第 {n} 批 · 累计处理 {total} 个片段 · 缺口 {failures}",flush=True)
    if interactive:
        cfg["_foreground"] = root/m.INBOX/"replies"
    try:
        report = h.scan(root,cfg,history=True,progress_cb=progress)
    except h.AwaitReply:
        print("前台提取未完成，按 reply 写入结果后立即运行 sources.py resume --interactive")
        return 3
    print("历史导入 · 来源 {sources} 个 · 可读会话 {sessions} 个 · 新处理 {done} 个 · "
          "新增条目 {entries} 条 · 跳过 {skipped} · 缺口".format(**report),len(report["errors"]))
    for reason,count in Counter(reason for _,reason in report["errors"]).items():
        print(f"{reason} × {count}")
    if not report["entries"]:
        if report["errors"]:
            print("零新增。检查路径、会话完成状态及格式，核实内网模型后运行 sources.py resume。"
                  "已批准当前内网 GLM 时可加 --interactive。")
        elif report["done"]:
            print("零新增。模型未提取到有效事实，请核对脱敏导出与 _inbox/progress 的提取结果。")
        else:
            print("零新增。会话已处理或已排除，请核对授权目录与回执，勿清除排除标记。")
    book = dict(pages=0,merged=0)
    try:
        if st.read_json(root/m.INBOX/"index.json",[]):
            book = handbook.build(root,cfg)
    except h.AwaitReply:
        print("前台手册未完成，按 reply 写入结果后立即运行 handbook.py --interactive")
        return 3
    except (ValueError,KeyError,TypeError,AttributeError,OSError,subprocess.SubprocessError) as exc:
        print("本轮手册生成 0 条，合并 0 组。请核对后运行 handbook.py 续跑：",exc)
        return 1
    print("手册共 {pages} 条 · 合并 {merged} 组".format(**book))
    return int(bool(report["errors"]))


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root")
    cli.add_argument("action",choices=["resume"])
    cli.add_argument("--interactive",action="store_true")
    args = cli.parse_args()
    try:
        sys.exit(start(args.root,interactive=args.interactive))
    except (OSError,ValueError,TypeError,KeyError) as exc:
        sys.exit("导入未完成："+str(exc))
