"""编造两次手机备份，放进一份归档，用来检验格式 0.1 装不装得下它们。

运行：python3 samples/make_backup_archive.py 位置

表和栏目的样子都是编的，不是任何应用的真数据库。这里只有“写”，没有读备份的代码。
"""
import base64
import datetime
import hashlib
import json
import os
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from make_samples import ME, picture  # noqa: E402
from social_archive import archive  # noqa: E402

MINE, ANING, STRANGER = "acct-linxiaoman", "acct-aning", "acct-7750"
ROOM, OLD = "room-1001", "acct-laozhou"
NAMES = {MINE: ME, ANING: "阿宁", OLD: "老周"}  # 群里的 STRANGER 查不到名字
TITLES = {ANING: "和阿宁", ROOM: "搬家小分队", OLD: "老周"}
TYPES = {1: "text", 3: "image"}  # 其余的种类号读取器不认识
COLUMNS = "chat, number, sent, sender, kind, body, extra_a, extra_b"


def story():
    """剧本：每条消息、它的栏目，以及它在哪几次备份里。"""
    start = int(datetime.datetime(2026, 9, 1, 1, 0, 7, tzinfo=datetime.timezone.utc).timestamp())
    told = []
    for n in range(90):
        chat = (ANING, ROOM, OLD)[n % 3]
        sender = {ANING: (ANING, MINE), ROOM: (STRANGER, MINE, ANING), OLD: (OLD, MINE)}[chat]
        told.append({
            "chat": chat, "number": 7700000000000000001 + 13 * n, "sent": start + 4000 * n,
            "sender": sender[n // 3 % len(sender)], "kind": 1, "body": f"编的第 {n + 1} 句",
            "extra_a": None, "extra_b": None, "picture": None,
            # 老周那个聊天在第一次备份之后清空过，所以两次没有共同的消息
            "backups": (2,) if n >= 60 else (1,) if chat == OLD else (1, 2)})
    told[0]["extra_a"], told[9]["extra_a"], told[70]["extra_a"] = 3, 2 ** 60, -1
    told[4]["extra_b"] = b"\x00\xff\x10"
    told[12]["kind"], told[12]["body"] = 34, "<voice/>"
    told[15]["kind"], told[15]["body"], told[15]["picture"] = 3, "picture-15", picture(15, 90, 200)
    told[18]["kind"], told[18]["body"] = 3, "picture-18"  # 图没找到
    told[24]["backups"] = (1,)  # 第二次备份之前删掉了一条
    told[30]["later_body"] = "（这条撤回了）"
    return told


def table(told, backup):
    rows = []
    for m in told:
        if backup in m["backups"]:
            body = m.get("later_body", m["body"]) if backup == 2 else m["body"]
            rows.append((m["chat"], m["number"], m["sent"], m["sender"], m["kind"], body,
                         m["extra_a"], m["extra_b"]))
    return rows


def database(create, insert, rows):
    """做一个 SQLite 文件，返回它的字节。"""
    with tempfile.TemporaryDirectory() as place:
        path = os.path.join(place, "x.sqlite")
        link = sqlite3.connect(path)
        link.execute(create)
        link.executemany(insert, rows)
        link.commit()
        link.close()
        with open(path, "rb") as f:
            return f.read()


def unread(message):
    """读取器不懂的栏目，照第 4 节的写法。"""
    kept = {}
    if message["kind"] not in TYPES:
        kept["kind"] = message["kind"]
    if message["extra_a"] is not None:
        big = abs(message["extra_a"]) > archive.BIGGEST
        kept["extra_a"] = str(message["extra_a"]) if big else message["extra_a"]
    if message["extra_b"] is not None:
        kept["extra_b"] = {"base64": base64.b64encode(message["extra_b"]).decode("ascii")}
    return {"unread": kept} if kept else {}


def build(target):
    """先导入一个转发包，再把两次编造的备份加进去。返回剧本。"""
    with open(os.path.join(HERE, "expected.json"), encoding="utf-8") as f:
        first = json.load(f)["imports"][0]
    archive.import_package(os.path.join(HERE, "packages", first["package"]), target,
                           new_chat=TITLES[ANING], own_name=ME, now="2026-12-19T10:00:00Z")
    manifest, lines = archive.read_manifest(target), archive.read_lines(target)
    sums, incoming = archive.read_sums(target), os.path.join(target, archive.INCOMING)
    none, told = archive.unknown, story()

    def keep(part, data, ending):
        sha = hashlib.sha256(data).hexdigest()
        path = f"{part}/{sha}.{ending}"
        if path not in sums:
            archive.write(os.path.join(incoming, path), data)
            sums[path] = sha
            if part == "media":
                manifest["media"].append({"sha256": sha, "bytes": len(data), "path": path})
        return sha, {"sha256": sha, "bytes": len(data), "path": path}

    manifest["sources"].append({
        "id": "s2", "app": "WeChat", "app_version": "编的 1.0", "way_in": "phone_backup",
        "may_teach": "unknown", "may_teach_why": "person_did_not_say"})
    chats = {ANING: "c1", ROOM: "c2", OLD: "c3"}
    del manifest["chats"][0]["account_why"]
    manifest["chats"][0]["account"] = ANING
    for account in (ROOM, OLD):
        manifest["chats"].append({
            "id": chats[account], "title": TITLES[account], "title_from": "source",
            "account": account, **none("complete", "cannot_tell")})

    def add(name, data, holds, records, made_at, system):
        sha, entry = keep("originals", data, "sqlite")
        manifest["originals"].append({
            **entry, "name": name, "source": "s2", "chats": holds, "records": records,
            "own_name": ME, "own_account": MINE, "made_at": made_at, "system": system,
            "added_at": "2026-12-19T11:00:00Z"})
        return sha

    add("names.sqlite", database("CREATE TABLE names (account TEXT, name TEXT)",
                                 "INSERT INTO names VALUES (?, ?)", sorted(NAMES.items())),
        [], 0, "2026-09-03T20:00:00Z", "iOS 26.0")
    places = {}  # 第几次备份 -> (sha256, {编号: 第几行})
    for backup, made_at, system in ((1, "2026-09-03T20:00:00Z", "iOS 26.0"),
                                    (2, "2026-12-01T20:15:03Z", "iOS 26.1")):
        rows = table(told, backup)
        data = database(f"CREATE TABLE messages ({COLUMNS})",
                        "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
        sha = add("messages.sqlite", data, ["c1", "c2", "c3"], len(rows), made_at, system)
        places[backup] = sha, {row[1]: n for n, row in enumerate(rows, 1)}

    made = []
    for m in told:
        seen = [{"original": places[b][0], "index": places[b][1][m["number"]],
                 **({"differs": True} if b == 2 and b != m["backups"][0] and "later_body" in m else {})}
                for b in m["backups"]]
        files = []
        if m["kind"] == 3:
            files = [{"name": m["body"], **(
                {"sha256": keep("media", m["picture"], "png")[0]} if m["picture"]
                else none("sha256", "not_in_package"))}]
        name = NAMES.get(m["sender"])
        utc = datetime.datetime.fromtimestamp(m["sent"], datetime.timezone.utc)
        made.append({
            "kind": "message", "id": f"{seen[0]['original'][:16]}-{seen[0]['index']:04d}",
            "chat": chats[m["chat"]],
            "stretch": 2 if m["chat"] == OLD and m["backups"] == (2,) else 1,
            "source_number": str(m["number"]),
            "from": {**({"name": name} if name else none("name", "source_gave_none")),
                     "account": m["sender"]},
            "own": m["sender"] == MINE,
            "time": {"raw": str(m["sent"]), **none("value", "source_gave_none"),
                     "utc": utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "precision": "second",
                     **none("zone", "source_gave_none")},
            "type": TYPES.get(m["kind"], "unsure"), "text": m["body"], "files": files,
            "seen_in": seen, **unread(m)})
    forwarded = [json.loads(line) for line in lines]
    for record in forwarded:
        record["stretch"] += 1  # 有准确时刻的段排在前面
    records = []
    for number in chats.values():
        records += [r for r in made if r["chat"] == number]
        records += [r for r in forwarded if r["chat"] == number]
    manifest["counts"] = {"message": len(records)}
    manifest["gaps"] = [gap for number in chats.values() for gap in archive.find_gaps(
        [r for r in records if r["chat"] == number])]
    archive.finish(target, manifest, [archive.dump(r) for r in records], sums)
    return told


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(sys.argv[1])
