"""本地记录使用和人工评测。可单独复制到其他技能的 scripts 目录。"""
import argparse
from collections import defaultdict
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
from time import sleep
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
METRICS_VERSION = "2.0.2"
CONTENT_SHA256 = "62b92b2b03487c5590a74f4b528b415b1b895cbc7f9ce80cf62827e75ad72d3f"
SCHEMA_VERSION = 2


def uuid_value(value):
    try:
        uid = UUID(str(value))
        if uid.version == 4:
            return str(uid)
    except ValueError:
        pass
    raise ValueError("编号须为随机 UUID4，不得使用工号或用户名")


def local_id():
    path = Path.home() / ".skill-metrics" / "anonymous-id"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            if os.name != "nt":
                path.chmod(0o600)
            f.write(str(uuid4()) + "\n")
    except FileExistsError:
        pass
    # 多个技能同时首次调用时，另一个进程可能刚建好文件，还没有写入。
    for _ in range(10):
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return uuid_value(value)
        sleep(0.02)
    raise ValueError("匿名编号文件为空，请检查配置或使用 --no-user-id")


def validate_usage(row):
    version = row.get("schema_version", 1)
    if type(version) is not int or version not in (1, SCHEMA_VERSION):
        raise ValueError("不支持的日志格式版本")
    if version == SCHEMA_VERSION:
        if uuid_value(row["run_id"]) != row["run_id"]:
            raise ValueError("运行编号格式不规范")
        if row.get("user_id") is not None and row["user_id"] != "未知用户":
            if uuid_value(row["user_id"]) != row["user_id"]:
                raise ValueError("匿名编号格式不规范")
        label(row["skill_version"])
    count = row.get("accepted_count")
    if count is not None and (type(count) is not int or not 0 <= count <= row["outputs"]
                              or (row["accepted"] == "是" and count == 0)
                              or (row["accepted"] == "否" and count > 0)
                              or row["accepted"] == "未知"):
        raise ValueError("采纳件数须在 0 和总产出数之间，并与采纳状态一致")
    measured, ref = row.get("measured_minutes"), row.get("pair_ref")
    if version == SCHEMA_VERSION and (measured is not None or ref is not None):
        if measured is None or not isinstance(ref, str) or not ref.strip() or len(ref) > 160 or not ref.isprintable():
            raise ValueError("实测需同时填写 --measured-minutes 与 --pair-ref（匿名凭证编号）")
        number(measured)


def label(value):
    if not re.fullmatch(r"[\w.-]{1,100}", value):
        raise ValueError("名称和编号只能包含文字、数字、点、横线或下划线")
    return value


def number(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError("时间必须是非负有限数")
    return value


def validate(row, evaluation):
    label(row["skill"])
    datetime.fromisoformat(row["time"])
    if evaluation:
        label(row["batch"])
        label(row["case"])
        if row["result"] not in ("通过", "不通过"):
            raise ValueError("评测结论无效")
    else:
        number(row["minutes"])
        if row.get("baseline") is not None:
            number(row["baseline"])
        if type(row["outputs"]) is not int or row["outputs"] < 0:
            raise ValueError("产出数须为非负整数")
        if row["accepted"] not in ("是", "否", "未知"):
            raise ValueError("采纳状态无效")
        if row["accepted"] == "是" and not row["outputs"]:
            raise ValueError("零产出不能标为采纳")
        validate_usage(row)


def read_rows(path, evaluation):
    if not path.exists():
        return
    seen = {}
    with path.open(encoding="utf-8-sig") as stream:
        for index, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                validate(row, evaluation)
                if not evaluation and row.get("run_id"):
                    key = row["run_id"]
                    if key in seen:
                        if seen[key] != row:
                            raise ValueError("同一运行编号对应多条不同记录")
                        continue
                    seen[key] = row
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                raise ValueError(f"{path} 第 {index} 行异常：{exc}") from exc
            yield row


def usage_table(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["skill"]].append(row)
    print("# 本地使用汇总\n")
    print("| 技能 | 调用次数 | 产出数 | 已采纳 | 未知采纳 | 采纳率 | 可估次数 | 累计节省工时（估计，小时） | 实测次数 | 实测节省（小时） | 采纳件数/可评件数 |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for name, entries in sorted(groups.items()):
        total = len(entries)
        count = sum(e["outputs"] for e in entries)
        yes = sum(e["accepted"] == "是" for e in entries)
        unknown = sum(e["accepted"] == "未知" for e in entries)
        known = total - unknown
        rate = f"{yes / known:.1%}" if known else "—"
        estimates, actual = [], []
        accepted = pieces = 0
        for e in entries:
            if e["accepted"] == "未知":
                continue
            taken = e["accepted"] == "是"
            n = e.get("accepted_count")
            if n is None and e["outputs"] == 1:
                n = int(taken)
            if n is not None:
                pieces += e["outputs"]
                accepted += n
            if e.get("schema_version") == SCHEMA_VERSION and e.get("measured_minutes") is not None:
                actual.append((e["measured_minutes"] if taken else 0) - e["minutes"])
            elif not taken or e.get("baseline") is not None:
                estimates.append((e["baseline"] if taken else 0) - e["minutes"])
        hours = f"{sum(estimates) / 60:.2f}" if estimates else "—"
        measured = f"{sum(actual) / 60:.2f}" if actual else "—"
        items = f"{accepted}/{pieces}" if pieces else "—"
        print(f"| {name} | {total} | {count} | {yes} | {unknown} | {rate} | {len(estimates)} | "
              f"{hours} | {len(actual)} | {measured} | {items} |")
    print("\n采纳率按已反馈调用计算。采纳计人工基线减实际用时，未采纳扣实际用时。"
          "无反馈或已采纳但缺基线不计工时。配对实测优先，保留负值，实测和估算分列。")


def eval_table(rows):
    groups = defaultdict(dict)
    for row in rows:
        groups[row["skill"], row["batch"]][row["case"]] = row["result"]
    print("# 人工评测汇总\n")
    print("| 技能 | 批次 | 已测 | 通过 | 通过率 | 不通过编号 |")
    print("|---|---|---:|---:|---:|---|")
    for (name, batch), results in sorted(groups.items()):
        failed = sorted(key for key, value in results.items() if value == "不通过")
        n = len(results)
        passed = n - len(failed)
        print(f"| {name} | {batch} | {n} | {passed} | {passed/n:.1%} | {'、'.join(failed) or '无'} |")
    print("\n同一技能、批次和用例取最后一次记录。分母只含已测用例，须另核对漏测。")


def prepare_log(args):
    row = {k: v for k, v in vars(args).items() if k not in ("action", "dir", "no_user_id")}
    row["schema_version"] = SCHEMA_VERSION
    row["run_id"] = uuid_value(args.run_id if args.run_id is not None else uuid4())
    if row["accepted"] is None:
        n = row["accepted_count"]
        row["accepted"] = "未知" if n is None else ("是" if n else "否")
    if row["accepted_count"] is None:
        if row["accepted"] == "否":
            row["accepted_count"] = 0
        elif row["accepted"] == "是" and row["outputs"] == 1:
            row["accepted_count"] = 1
    if args.user_id is not None:
        row["user_id"] = uuid_value(args.user_id)
    elif not args.no_user_id:
        row["user_id"] = local_id()
    return row


def main():
    parser = argparse.ArgumentParser(description="在本地追加记录或打印 Markdown 汇总（--help 查看参数）")
    parser.add_argument("--dir", type=Path, default=Path.home() / ".skill-metrics" / ROOT.name,
                        help="日志目录，默认在用户主目录的 .skill-metrics/技能名 下，放在子命令前")
    commands = parser.add_subparsers(dest="action", required=True, title="子命令")
    log = commands.add_parser("log", help="追加一次使用")
    log.add_argument("--minutes", type=float, required=True, help="实际分钟数，含核对和返工")
    log.add_argument("--outputs", type=int, required=True, help="产出数量")
    log.add_argument("--accepted", choices=["是", "否", "未知"], help="是否采纳，缺省按采纳件数推导，否则未知")
    log.add_argument("--baseline", type=float, help="整次人工基线分钟数，未知时省略")
    log.add_argument("--accepted-count", type=int, help="实际采纳件数，多件不明则省略")
    log.add_argument("--skill-version", default="未知", help="业务技能版本，不是度量脚本版本")
    log.add_argument("--run-id", help="已有 UUID4，同一日志重试时核对并复用")
    user = log.add_mutually_exclusive_group()
    user.add_argument("--user-id", help="本次显式指定匿名 UUID4，默认使用主目录随机编号")
    user.add_argument("--no-user-id", action="store_true", help="不读取或创建匿名编号，本次记为未知")
    log.add_argument("--measured-minutes", type=float, help="配对人工实测分钟，须有凭证")
    log.add_argument("--pair-ref", help="计时凭证的匿名编号，勿填人名或原文")
    test = commands.add_parser("eval", help="追加一个人工评测结果")
    test.add_argument("--batch", required=True, help="评测批次编号")
    test.add_argument("--case", required=True, help="用例编号")
    test.add_argument("--result", choices=["通过", "不通过"], required=True, help="人工判定")
    for sub in (log, test):
        sub.add_argument("--skill", default=ROOT.name, help="技能名，默认取技能目录名")
    commands.add_parser("summary", help="汇总使用数据")
    commands.add_parser("eval-summary", help="按批次汇总人工评测")
    args = parser.parse_args()
    evaluation = args.action.startswith("eval")
    path = args.dir.expanduser().resolve() / ("eval.jsonl" if evaluation else "usage.jsonl")
    install = ROOT
    if ROOT.parent.name in ("deps","subskills") and (ROOT.parent.parent/"scripts/steward.py").is_file():
        install = ROOT.parent.parent
    if not args.action.endswith("summary") and install in path.resolve().parents:
        parser.error("请将个人度量日志写到技能目录外")
    try:
        if args.action.endswith("summary"):
            report = eval_table if evaluation else usage_table
            report(read_rows(path, evaluation))
            return
        row = ({k: v for k, v in vars(args).items() if k not in ("action", "dir")}
               if evaluation else prepare_log(args))
        row["time"] = datetime.now().astimezone().isoformat(timespec="seconds")
        validate(row, evaluation)
        if not evaluation and args.run_id is not None:
            for past in read_rows(path, False):
                if past.get("run_id") == row["run_id"]:
                    if dict(row, time=past["time"]) != past:
                        raise ValueError("运行编号已存在且内容冲突，拒绝追加")
                    print(f"已记录，保留原时间，不重复追加。run_id={row['run_id']}")
                    return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
        print(f"已追加一条记录到 {path}")
        if not evaluation:
            print(f"run_id={row['run_id']}，重传请复制原始记录，勿重新生成。")
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
