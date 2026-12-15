"""手册目录、受控词表与手工覆盖。所有写操作共用原库写锁，不启动模型。"""
import argparse
from copy import deepcopy
import sys
import uuid

import memory as m
from memory import require, st
from book_model import SEEDS, SECTIONS, plain

CONFIG = "_配置/分类.json"
PAGES = m.INBOX+"/handbook-pages.json"
HISTORY = m.INBOX+"/book-undo.json"
PREVIEW = m.INBOX+"/book-preview.json"


def settings(root):
    require((root/CONFIG).resolve()==root/CONFIG,"分类配置不允许链接")
    return st.read_json(root/CONFIG,dict(seeds=SEEDS,vocabulary=[],overrides={},folders=[],merges=[],initialized=False))


def within(path,base):
    return path==base or path.startswith(base+"/")


def directory(path):
    parts = path.split("/")
    require(parts[0] in ("通用经验","工程") and len(parts)<=(3 if parts[0]=="通用经验" else 4),
            "目录应为通用经验或工程下的相对路径")
    for part in parts:
        m.name(part)
    return path


def location(position):
    return "/".join((["通用经验"] if position["repo"]=="通用经验" else ["工程",position["repo"]])
                    +[position["task"],position["topic"]])


def normalize(page):
    page.setdefault("id","KB-"+m.key(sorted(page["ids"])))
    page.setdefault("directory",location(page))
    page.setdefault("slug","经验-"+m.key(page["ids"])[:10])
    page.setdefault("status","unconfirmed" if "未确认结论" in page["summary"] else "confirmed")
    page.setdefault("updated",page["date"])
    page.setdefault("pinned",False)
    page.setdefault("pending",False)
    page["general"] = within(page["directory"],"通用经验")
    return page


def upgrade(root,cfg,apply):
    """只做可逆的本地目录迁移。模型步骤始终由对话发起。"""
    import handbook
    from browse import VERSION
    rules = settings(root)
    library = rules.get("version","2.4")
    require(library in ("2.4",VERSION),"不支持的库版本，请核对后再升级")
    inbox = root/m.INBOX
    rows = m.read_rows(root)
    done,pending = [],[]
    if library!=VERSION:
        step = dict(id="catalog",title="备份原库，建立分类配置和原记录索引",kind="script",est=f"{len(rows)} 条")
        if apply:
            archive = handbook.backup(root)
            m.indexes(root,rows)
            rules["version"] = VERSION
            m.save(root/CONFIG,rules)
            done.append(dict(step,backup=archive))
        else:
            pending.append(step)
    count = 0
    if cfg.get("sources"):
        for path in (inbox/"cursors").glob("*.json"):
            cursor = st.read_json(path)
            if (not cursor.get("undone") and not cursor.get("scoped")
                    and not (inbox/"general-cursors"/path.name).exists()
                    and not (inbox/"excluded"/path.stem).exists()):
                count += 1
    if count:
        pending.append(dict(id="general",title="补提已授权旧会话的通用经验",kind="model",est=f"至多 {count} 会话"))
    active = {r["id"]:r for r in rows if r["status"]!="merged" and not m.excluded(root,r["source"].rsplit("#",1)[0])}
    items = pages(root)
    if active and (any("revision" not in p or p["pending"] for p in items)
                   or {i for p in items for i in p["ids"]}!=active.keys() or not current(items,active)
                   or st.read_json(inbox/"handbook-retry.json",[])):
        pending.append(dict(id="rebuild",title="按新词表重整手册",kind="model",est=f"{len(active)} 条"))
    if apply:
        return dict(done=done,remaining=pending)
    return dict(skill=VERSION,library=library,pending=pending)


def pages(root):
    require((root/PAGES).resolve()==root/PAGES,"手册索引路径异常")
    return [normalize(p) for p in st.read_json(root/PAGES,[])]


def apply_rules(page,rules):
    normalize(page)
    for source,target in rules["folders"]:
        if within(page["directory"],source):
            page["directory"] = target+page["directory"][len(source):]
    for i in page["ids"]:
        page.update(rules["overrides"].get(i,{}))
    return normalize(page)


def tree(items):
    nodes = {}
    roots = []
    def ensure(path,kind):
        if path not in nodes:
            parent,_,name = path.rpartition("/")
            node = dict(name=name,path=path,kind=kind,count=0,unconfirmed=0,children=[])
            nodes[path] = node
            (nodes[parent]["children"] if parent else roots).append(node)
        return nodes[path]
    ensure("通用经验","general")
    ensure("工程","repo")
    for p in sorted(items,key=lambda x:x["directory"]):
        parts = p["directory"].split("/")
        kinds = ("general","task","topic") if parts[0]=="通用经验" else ("repo","repo","task","topic")
        for n in range(len(parts)):
            node = ensure("/".join(parts[:n+1]),kinds[n])
            node["count"] += 1
            node["unconfirmed"] += int(p["status"]=="unconfirmed")
    return roots


def preview(root,items,rules):
    """发布可读副本，只有用户确认的目录才进入正式词表。"""
    planned = {}
    for p in items:
        path = p["directory"]
        if path not in rules["vocabulary"]:
            planned.setdefault(path,[]).append(p)
    from browse import VERSION
    rules["version"] = VERSION
    rules["proposed"] = sorted(planned,key=lambda p:(not within(p,"通用经验"),p))
    m.save(root/CONFIG,rules)
    moves = [dict(id=ps[0]["id"],title=f"{len(ps)} 页"+(" · "+ps[0]["reason"] if ps[0].get("reason") else ""),
                  to=path,**{"from":"目录预览" if not rules["initialized"] else "新增类目"})
             for path,ps in planned.items()]
    moves.sort(key=lambda mv:(not within(mv["to"],"通用经验"),mv["to"]))
    plan = dict(moves=moves,changes={v["id"]:v["to"].split("/")[-2:] for v in moves},
                snapshot=m.key([items,rules])) if moves else {}
    m.save(root/PREVIEW,plan)
    notices = []
    if plan:
        notices.append(f"手册有 {len(moves)} 个目录待确认，见总览.md。确认分类批次 "+m.key(plan))
    m.save(root/m.INBOX/"book-alerts.json",notices)


def current(items,rows):
    import handbook
    return all(set(p["ids"])<=rows.keys() and ("revision" not in p or p["revision"]==handbook.revision(p,rows))
               for p in items)


def confirm(root,token):
    with m.lock(root):
        plan = st.read_json(root/PREVIEW,{})
        rules = settings(root)
        import handbook
        rows = {r["id"]:r for r in handbook.active(root)}
        require(current(pages(root),rows),"来源已变化，请重新整理手册")
        require(plan and m.key(plan)==token and plan["snapshot"]==m.key([pages(root),rules]),"目录预览已过期")
        rules["vocabulary"].extend(move["to"] for move in plan["moves"])
        rules["initialized"] = True
        preview(root,pages(root),rules)
        return len(plan["moves"])


def head(p):
    return dict(id=p["id"],path=p["directory"],title=p["title"],summary=p["summary"],
                occurrences=p["count"],status=p["status"],pinned=p["pinned"],updated=p["updated"],
                sources=len(p.get("sessions",p["ids"])),file=p.get("file",p["directory"]+"/"+p["slug"]+".md"),
                pending=p["pending"])


def query(args,items):
    require(args.offset>=0 and args.limit>0,"分页范围无效")
    words = args.q.casefold().split()
    result = []
    for p in items:
        if args.path and not within(p["directory"],args.path):
            continue
        if args.status=="pinned" and not p["pinned"]:
            continue
        if args.status not in (None,"pinned",p["status"]):
            continue
        text = " ".join(str(p[k]) for k in ("title","summary","directory",*(k for k,_ in SECTIONS))).casefold()
        if all(w in text for w in words):
            result.append(head(p))
    result.sort(key=lambda x:(x["pinned"],x["occurrences"],x["updated"]),reverse=True)
    return dict(pages=result[args.offset:args.offset+args.limit],total=len(result))


def find(items,ident):
    page = next((p for p in items if p["id"]==ident),None)
    require(page,"手册页已变化，请刷新后重试")
    return page


def detail(page,rows):
    refs = [x for i in page["ids"] for x in rows[i]["origins"]]
    entry = head(page)
    entry.update({k:page[k] for k,_ in SECTIONS})
    entry["sources"] = [{k:r[k] for k in ("id","source","title","date")} for r in refs]
    return dict(entry=entry)


def change(args,items,rules):
    def override(page,**values):
        page.update(values)
        for i in page["ids"]:
            rules["overrides"].setdefault(i,{}).update(values)
        normalize(page)
    op = args.op
    if args.cmd=="folder":
        source = directory(args.path)
        require("/" in source,"不能修改固定根目录")
        selected = [p for p in items if within(p["directory"],source)]
        require(selected,"原目录已变化，请刷新")
        if op=="rename":
            target = source.rsplit("/",1)[0]+"/"+m.name(args.to)
            require(not any(within(p["directory"],target) for p in items),"目标目录已存在，请使用合并")
        else:
            target = directory(args.into)
            require(any(within(p["directory"],target) for p in items),"合并目标不存在")
        require(not within(target,source),"禁止把目录合并到自身或下级目录")
        def moved(path):
            return directory(target+path[len(source):]) if within(path,source) else path
        rules["folders"].append([source,target])
        rules["vocabulary"] = sorted({moved(path) for path in rules["vocabulary"]})
        for p in selected:
            override(p,directory=moved(p["directory"]))
    else:
        page = find(items,args.id)
        selected = [page]
        if op=="move":
            override(page,directory=directory(args.to))
        elif op=="rename":
            override(page,title=plain(args.title,100,"title"))
        elif op=="pin":
            override(page,pinned=not args.off)
        elif op=="mark":
            override(page,status=args.status)
        elif op=="merge":
            selected += [find(items,i) for i in args.more]
            require(len({p["id"] for p in selected})==len(selected) and not any(p["pending"] for p in selected),
                    "请选择不同且未在待重整中的手册页")
            ids = [i for p in selected for i in p["ids"]]
            rules["merges"] = [rule for rule in rules["merges"] if not set(ids).intersection(rule)]
            rules["merges"].append(ids)
            for p in selected:
                p["pending"] = True
    for p in selected:
        p["updated"] = st.stamp()
        if op=="move" or args.cmd=="folder":
            if p["directory"] not in rules["vocabulary"]:
                rules["vocabulary"].append(p["directory"])
    return [p["id"] for p in selected]


def execute(args):
    import handbook
    from browse import API
    root,cfg = m.config(args.root)
    require((root/m.INBOX).resolve()==root/m.INBOX,"库目录不能为链接")
    with m.lock(root):
        require(not (root/m.INBOX/"relocate.json").exists(),"正在移动原记录，请稍后重试")
        if args.cmd=="upgrade":
            return upgrade(root,cfg,args.apply)
        items = pages(root)
        if args.cmd=="tree":
            return dict(interface=API,nodes=tree(items))
        if args.cmd=="pages":
            return query(args,items)
        rows = {r["id"]:r for r in handbook.active(root)}
        if args.op=="show":
            page = find(items,args.id)
            require(current([page],rows),"来源已变化，请重新整理手册")
            return detail(page,rows)
        require(current(items,rows),"来源已变化，请重新整理手册")
        rules = settings(root)
        history = st.read_json(root/HISTORY,[])
        if args.cmd=="undo":
            require(history,"没有可撤销的操作")
            last = history.pop()
            require(last["after"]==m.key([items,rules]),"整理后手册已变化，不能覆盖新结果")
            items,rules,changed,token = (last[k] for k in ("pages","rules","changed","token"))
        else:
            token = uuid.uuid4().hex
            before = deepcopy(dict(pages=items,rules=rules,token=token))
            changed = change(args,items,rules)
            history.append(dict(before,changed=changed))
        for p in items:
            p["refs"] = [rows[i] for i in p["ids"]]
        handbook.refresh(root,items)
        stored = pages(root)
        preview(root,stored,rules)
        if args.cmd!="undo":
            history[-1]["after"] = m.key([stored,rules])
        m.save(root/HISTORY,history[-20:])
        return dict(changed=changed,undo=token)


class ArgumentParser(argparse.ArgumentParser):
    def error(self,message):
        raise ValueError("命令参数有误，请核对必填项和可选值")


def cli(argv):
    base = ArgumentParser(add_help=False)
    base.add_argument("--root",default=argparse.SUPPRESS)
    base.add_argument("--json",action="store_true")
    parser = ArgumentParser(parents=[base])
    parser.set_defaults(op=None)
    cmds = parser.add_subparsers(dest="cmd",required=True)
    for name in ("tree","undo"):
        cmds.add_parser(name,parents=[base])
    migration = cmds.add_parser("upgrade",parents=[base]).add_mutually_exclusive_group(required=True)
    migration.add_argument("--check",action="store_true")
    migration.add_argument("--apply",action="store_true")
    listing = cmds.add_parser("pages",parents=[base])
    listing.add_argument("--path")
    listing.add_argument("--q",default="")
    listing.add_argument("--limit",type=int,default=200)
    listing.add_argument("--offset",type=int,default=0)
    listing.add_argument("--status",choices=["confirmed","unconfirmed","outdated","pinned"])
    for cmd,ops in (("page","show move rename mark pin merge"),("folder","rename merge")):
        actions = cmds.add_parser(cmd,parents=[base]).add_subparsers(dest="op",required=True)
        for op in ops.split():
            action = actions.add_parser(op,parents=[base])
            action.add_argument("id" if cmd=="page" else "path")
            if cmd=="folder":
                action.add_argument("--to" if op=="rename" else "--into",required=True)
            elif op in ("move","rename"):
                action.add_argument("--to" if op=="move" else "--title",required=True)
            elif op=="mark":
                action.add_argument("--status",choices=["confirmed","outdated"],required=True)
            elif op=="pin":
                action.add_argument("--off",action="store_true")
            elif op=="merge":
                action.add_argument("more",nargs="+")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        args = parser.parse_args(argv)
        args.root = getattr(args,"root",None)
        print(m.dump(dict(ok=True,**execute(args))))
        return 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,IndexError) as exc:
        print(m.dump(dict(ok=False,error=str(exc) if type(exc)==ValueError else "手册读写失败，请核对库配置、权限与快照")))
        return 1


if __name__=="__main__":
    sys.exit(cli(sys.argv[1:]))
