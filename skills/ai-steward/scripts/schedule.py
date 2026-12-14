"""安装、预览或移除个人每日整理任务。不需要管理员权限。"""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

sys.dont_write_bytecode = True
import memory as m


def schedule(root,system,at,action,preview):
    m.require(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",at),"时间格式 HH:MM")
    label = "AI-Steward-"+m.key(str(root))[:12]
    argv = [sys.executable,"-B","-X","utf8",str(Path(__file__).with_name("curate.py").resolve()),
            "--root",str(root),"run"]
    m.require(not any("\r" in x or "\n" in x or "%" in x for x in argv),"路径中不能含换行或百分号")
    if system=="windows":
        task = ["schtasks","/Delete","/TN",label,"/F"] if action=="remove" else [
            "schtasks","/Create","/SC","DAILY","/ST",at,"/TN",label,"/TR",subprocess.list2cmdline(argv),"/F"]
        print(subprocess.list2cmdline(task))
        if not preview:
            subprocess.run(task,check=True)
    else:
        h,minute = map(int,at.split(":"))
        marker = " # "+label
        line = f"{minute} {h} * * * " + shlex.join(argv) + " >/dev/null 2>&1" + marker
        print(line if action=="install" else "移除"+marker)
        if preview:
            return
        current = subprocess.run(["crontab","-l"],capture_output=True,
                                 env=dict(os.environ,LC_ALL="C"))
        m.require(current.returncode==0 or (current.returncode==1 and not current.stdout
                  and b"no crontab for" in current.stderr), "无法安全读取现有 crontab")
        lines = [s for s in current.stdout.decode().splitlines() if not s.endswith(marker)]
        if action=="install":
            lines.append(line)
        subprocess.run(["crontab","-"],input="".join(s+"\n" for s in lines).encode(),check=True)


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action",choices=["install","remove"])
    cli.add_argument("--system",choices=["windows","cron"],default="windows" if os.name=="nt" else "cron")
    cli.add_argument("--at",default="18:30")
    cli.add_argument("--root")
    cli.add_argument("--preview",action="store_true")
    args = cli.parse_args()
    try:
        schedule(m.config(args.root)[0],args.system,args.at,args.action,args.preview)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        sys.exit("定时任务未完成："+str(exc))
