"""命令行。用法：python3 -m social_archive --help"""
import argparse
import json
import sys

from . import archive
from .package import Refused

REASONS = {
    ("messages", "no_shared_messages"): "这两条之间可能少了消息，少几条不知道",
    ("order", "overlap_unclear"): "两段时间上碰到一起，却对不上：可能重复，也可能少了",
    ("order", "no_time"): "这条没有时间，不知道该放在哪里",
    ("order", "clocks_differ"): "前面有准确时刻，后面只知道钟上几点，没法比先后；同一条可能存了两份",
    ("order", "time_goes_back"): "时间倒退了，可能有人贴了一段聊天记录进来",
    ("file", "not_in_package"): "提到了文件，包里没有",
    ("file", "damaged_in_package"): "包里的文件损坏了",
    ("fields", "not_understood"): "有一栏读不懂，已经原样留着：",
}
PROBLEMS = {
    "file_missing": "少了文件", "file_changed": "文件内容变了", "file_extra": "多出没登记的文件",
    "path_not_allowed": "不允许的路径", "version_unknown": "格式版本不认识",
    "manifest_wrong": "清单不对", "records_wrong": "记录和原包对不上", "gaps_wrong": "缺口写得不对",
}


def show(folder, result, out):
    if not result["ok"]:
        print("核对没有通过：", file=out)
        for problem in result["problems"]:
            print(f"  {PROBLEMS[problem['code']]} {problem.get('path', '')}", file=out)
        return
    counts = "，".join(f"{'消息' if kind == 'message' else kind} {n} 条"
                      for kind, n in sorted(result["counts"].items()))
    print(f"核对通过：{counts}；原包 {result['originals']} 个，媒体 {result['media']} 个。", file=out)
    manifest, times = archive.read_manifest(folder), {}
    titles = {c["id"]: c["title"] for c in manifest["chats"]}
    for line in archive.read_lines(folder):
        record = archive.parse(line)
        if record["kind"] == "message":
            times[record["id"]] = archive.moment(record) or "没有时间"
    print(f"已知的缺口 {len(manifest['gaps'])} 处：", file=out)
    for gap in manifest["gaps"]:
        ends = [times[gap["from"]]] + ([times[gap["to"]]] if gap["to"] != gap["from"] else [])
        print(f"  {titles[gap['chat']]}  {' → '.join(ends)}  "
              f"{REASONS.get((gap['what'], gap['why']), gap['why'])}"
              f"{gap['name'] if gap['what'] == 'fields' else ''}", file=out)
    print("这里只有你交来的聊天；来源有没有给全，无从得知。", file=out)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="social_archive", description="把你选出来的聊天存成一份开放的归档")
    todo = parser.add_subparsers(dest="todo", required=True)

    add = todo.add_parser("import", help="把一个微信转发包加进归档")
    add.add_argument("package")
    add.add_argument("archive")
    add.add_argument("--new-chat", metavar="标题", help="这是一个新的聊天")
    add.add_argument("--chat", metavar="编号", help="接着归档里已有的聊天，比如 c1")
    add.add_argument("--me", metavar="名字", help="你在这个包里显示的名字；群里有人和你同名时不要写")
    add.add_argument("--app-version", metavar="版本")
    add.add_argument("--may-teach", choices=archive.TEACH, help="这些内容能不能拿来教模型；不写就是还没决定")
    add.add_argument("--why", metavar="依据")

    look = todo.add_parser("check", help="核对一份归档")
    look.add_argument("archive")
    look.add_argument("--json", action="store_true")

    back = todo.add_parser("restore", help="恢复到一个空文件夹")
    back.add_argument("archive")
    back.add_argument("folder")

    teach = todo.add_parser("teach", help="更改某个来源能不能拿来教模型")
    teach.add_argument("archive")
    teach.add_argument("source")
    teach.add_argument("answer", choices=archive.TEACH)
    teach.add_argument("--why", metavar="依据")

    args = parser.parse_args(argv)
    try:
        if args.todo == "import":
            done = archive.import_package(
                args.package, args.archive, chat=args.chat, new_chat=args.new_chat,
                own_name=args.me, app_version=args.app_version, may_teach=args.may_teach, why=args.why)
            if done["already"]:
                print(f"这个包已经在归档里了（聊天 {done['chat']}），什么都没有变。")
                return 0
            print(f"加进聊天 {done['chat']}，新增 {done['added']} 条。包里的名字：{'、'.join(done['names'])}")
            if args.me and args.me not in done["names"]:
                print(f"注意：这个包里没有人叫“{args.me}”，所以没有一条算作你自己的话。")
            show(args.archive, archive.check(args.archive), sys.stdout)
        elif args.todo == "check":
            result = archive.check(args.archive)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=1))
            else:
                show(args.archive, result, sys.stdout)
            return 0 if result["ok"] else 1
        elif args.todo == "restore":
            show(args.folder, archive.restore(args.archive, args.folder), sys.stdout)
        else:
            archive.set_teach(args.archive, args.source, args.answer, args.why)
            print(f"来源 {args.source} 已改为 {args.answer}。")
        return 0
    except Refused as problem:
        print(f"没有做：{problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
