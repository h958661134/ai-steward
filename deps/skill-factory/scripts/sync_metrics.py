"""只升级已登记的发布副本。扫描时不执行也不导入任何目标脚本。"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

STANDARD = Path(__file__).resolve().with_name("skill_metrics.py")
# 按发布顺序登记。首版没有内嵌版本标志，保留原始文件的 SHA-256。
RELEASES = {
    "1.0.0": "b226f3e5bfc58bcb1a22e9bb5845626b7a4962a379bf79c10d58c1ea77e9a1f9",
    "2.0.0": "4025161196a92eb1e983146e56db63dd871008e6c08e512c4e5112cd2c2ee175",
    "2.0.1": "4bac45baa4aec833a3e2ce4f0fb79b1a01a77e72e1e6732d3a66cae96f1afb19",
    "2.0.2": "62b92b2b03487c5590a74f4b528b415b1b895cbc7f9ce80cf62827e75ad72d3f",
}
CURRENT = list(RELEASES)[-1]
HASH = re.compile(rb'^CONTENT_SHA256 = "([0-9a-f]{64})"$', re.M)
VERSION = re.compile(rb'^METRICS_VERSION = "([0-9.]+)"$', re.M)


def identify(raw):
    data = raw.replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() == RELEASES["1.0.0"]:
        return "1.0.0"
    versions, hashes = VERSION.findall(data), HASH.findall(data)
    if len(versions) != 1 or len(hashes) != 1:
        return None
    version = versions[0].decode("ascii")
    digest = sha256(HASH.sub(b'CONTENT_SHA256 = "' + b"0"*64 + b'"', data)).hexdigest()
    if RELEASES.get(version) == digest == hashes[0].decode("ascii"):
        return version
    return None


def linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0)
                                            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def discover(parent):
    def fail(exc):
        raise exc
    for directory, folders, files in os.walk(parent, onerror=fail):
        root = Path(directory)
        folders[:] = sorted(d for d in folders if not linked(root / d))
        if root.name == "scripts" and "skill_metrics.py" in files and root != parent:
            yield root.parent.relative_to(parent).as_posix(), root / "skill_metrics.py"


def replace_known(path, expected, standard):
    temp = None
    try:
        with NamedTemporaryFile(dir=str(path.parent), prefix=".metrics-", delete=False) as f:
            temp = Path(f.name)
            f.write(standard)
        temp.chmod(stat.S_IMODE(path.stat().st_mode))
        if linked(path) or path.read_bytes() != expected:
            raise ValueError(f"文件在扫描后已变更，停止覆盖：{path}")
        os.replace(str(temp), str(path))
        if path.read_bytes() != standard:
            raise ValueError(f"同步后校验失败：{path}")
    finally:
        if temp and temp.exists():
            temp.unlink()


def main():
    parser = argparse.ArgumentParser(description="递归比对度量脚本，默认只读，--help 查看参数")
    parser.add_argument("parent", type=Path, help="技能父目录")
    parser.add_argument("--only", action="append", help="仅选精确相对目录名，嵌套用 / 分隔，可重复")
    parser.add_argument("--apply", action="store_true", help="仅替换已登记的落后版本，未限制时作用于整个扫描范围")
    args = parser.parse_args()
    try:
        parent = args.parent.resolve()
        if not parent.is_dir():
            parser.error("扫描目录不存在")
        standard = STANDARD.read_bytes()
        if identify(standard) != CURRENT:
            parser.error("工厂版本或哈希与登记表不一致，停止同步")
        requested = set(args.only or [])
        targets = {key: path for key, path in discover(parent) if not requested or key in requested}
        if requested - targets.keys():
            parser.error("未找到指定副本：" + "、".join(sorted(requested - targets.keys())))
        groups = {"一致": [], "落后": [], "被本地改过": []}
        for key, path in sorted(targets.items()):
            if linked(path) or not path.is_file():
                groups["被本地改过"].append((key, "链接或特殊文件", "保留"))
                continue
            raw = path.read_bytes()
            version = identify(raw)
            if version == CURRENT:
                groups["一致"].append((key, version, "无需更新"))
            elif version is None:
                groups["被本地改过"].append((key, "未登记或哈希不符", "保留"))
            else:
                if args.apply:
                    replace_known(path, raw, standard)
                groups["落后"].append((key, version, f"已更新至 {CURRENT}" if args.apply else "待更新"))
        print("# 度量脚本同步报告\n")
        print(f"标准版本 {CURRENT}，{'执行更新' if args.apply else '只读预览'}，"
              f"共 {len(targets)} 份。以下为更新前分类。\n")
        for state, rows in groups.items():
            print(f"## {state}（{len(rows)}）\n")
            if not rows:
                print("无")
            for name, version, action in rows:
                print(f"- {name} · {version} · {action}")
            print()
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
