"""归档的写入、核对和恢复。规则见 docs/FORMAT.zh.md，代码里不再重复理由。"""
import collections
import datetime
import hashlib
import json
import os
import re
import shutil

from . import TOOL
from .package import LIMITS, Refused, load

MANIFEST, RECORDS, SUMS = "manifest.json", "records.jsonl", "SHA256SUMS"
INCOMING, READY = ".incoming", "READY"
TEACH = ("unknown", "no", "own_words", "yes")
SOME, SHA = re.compile(r"(?s)."), re.compile(r"\A[0-9a-f]{64}\Z")
WHEN = re.compile(r"\A\d{4}-\d\d-\d\d(T\d\d:\d\d(:\d\d)?)?\Z", re.ASCII)
EXACT = re.compile(r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z", re.ASCII)
CHANNEL_LINK = re.compile(r" https://weixin\.qq\.com/sph/[^ \n]+\Z")  # 视频号的链接，每次转出都不同
BIGGEST = 2 ** 53 - 1  # 再大的整数，很多程序读不准
# 必须有的字段（第 4 节末尾）。元组是“其中之一”，SOME 是不空的文字。
MANIFEST_SHAPE = {
    "format": "social-archive", "version": "0.1", "written_by": str,
    "sources": [{"id": SOME, "app": SOME, "app_version": (str, None), "may_teach": TEACH,
                 "way_in": ("forwarded_by_person", "official_export", "phone_backup", "other"),
                 "may_teach_why": SOME}],
    "chats": [{"id": SOME, "title": str, "title_from": str, "account": (str, None),
               "complete": (bool, None)}],
    "originals": [{"sha256": SHA, "bytes": int, "path": str, "name": str, "source": SOME,
                   "chats": [SOME], "records": int, "own_name": (SOME, None),
                   "own_account": (str, None), "made_at": (str, None), "system": (str, None),
                   "added_at": str}],
    "media": [{"sha256": SHA, "bytes": int, "path": str}], "counts": dict, "gaps": list}
MESSAGE_SHAPE = {
    "kind": "message", "id": SOME, "chat": SOME, "stretch": int,
    "source_number": (str, None), "from": {"name": (str, None), "account": (str, None)},
    "own": (bool, None), "text": str,
    "time": {"raw": (str, None), "value": (WHEN, None), "utc": (EXACT, None), "zone": (str, None),
             "precision": ("second", "minute", "day", "unknown")},
    "type": ("text", "image", "video", "file", "link", "channel", "unsure"),
    "files": [{"name": (str, None), "sha256": (SHA, None)}],
    "seen_in": [{"original": SHA, "index": int}]}
MESSAGE_FIELDS = {
    "kind", "id", "chat", "stretch", "source_number", "source_number_why", "from", "own",
    "own_why", "time", "type", "text", "files", "seen_in"}


# ---- 接合：把一个聊天的几个包排成几段（第 6 节） ----

class Piece:
    """一段前后相接的消息。每条消息是它出现过的位置 [(第几个包, 第几条), …]。"""

    def __init__(self, spots, packages, joinable):
        self.spots, self.joinable = spots, joinable
        self.messages = [view(s, packages) for s in spots]


def same(a, b):
    """两条消息：相同返回 2，不矛盾返回 1，不同返回 0。"""
    if (a["time"], a["name"], a["type"]) != (b["time"], b["name"], b["type"]):
        return 0
    if not a["files"]:
        if a["text"] == b["text"]:
            return 2
        mine, yours = CHANNEL_LINK.split(a["text"]), CHANNEL_LINK.split(b["text"])
        return int(a["type"] == "channel" and len(mine) == len(yours) == 2 and mine == yours)
    mine, yours = a["files"][0][1], b["files"][0][1]
    if mine is None or yours is None:
        return 1
    return 2 if mine == yours else 0


def view(spots, packages):
    """一条消息合起来的样子：文字取最早的包，文件取第一份完好的。"""
    seen = [packages[p]["messages"][i] for p, i in sorted(spots)]
    message = dict(seen[0])
    if message["files"]:
        options = [m["files"][0] for m in seen]
        good = [f for f in options if f[1]]
        damaged = [f for f in options if f[2] == "damaged_in_package"]
        message["files"] = [(good or damaged or options)[0]]
    return message


def only_fit(left, right):
    """right 的第 0 条对着 left 的第几条。不能确定就返回 None。"""
    fits = []
    for shift in range(1 - len(right), len(left)):
        first, last = max(0, shift), min(len(left), shift + len(right))
        alike, minutes = 0, set()
        for i in range(first, last):
            likeness = same(left[i], right[i - shift])
            if not likeness:
                break
            alike += likeness == 2
            minutes.add(left[i]["time"])
        else:
            fits.append((shift, alike, len(minutes)))
    if len(fits) == 1 and fits[0][1] >= 3 and fits[0][2] >= 2:
        return fits[0][0]
    return None


def join(packages):
    """按加入的先后，把各个包接成几段。"""
    pieces = []
    for p, package in enumerate(packages):
        times = [m["time"] for m in package["messages"]]
        steady = None not in times and times == sorted(times)
        current = Piece([[(p, i)] for i in range(len(times))], packages, steady)
        looking = steady
        while looking:
            looking = False
            mine = current.messages
            for piece in pieces:
                theirs = piece.messages
                if not piece.joinable:
                    continue
                if theirs[-1]["time"] < mine[0]["time"] or mine[-1]["time"] < theirs[0]["time"]:
                    continue
                shift = only_fit(theirs, mine)
                if shift is None:
                    continue
                start, end = min(0, shift), max(len(theirs), shift + len(mine))
                current = Piece([
                    (piece.spots[i] if 0 <= i < len(theirs) else [])
                    + (current.spots[i - shift] if 0 <= i - shift < len(mine) else [])
                    for i in range(start, end)], packages, True)
                pieces.remove(piece)
                looking = True
                break
        pieces.append(current)

    def place(piece):
        times = [m["time"] for m in piece.messages]
        return (None in times, min(times) if None not in times else "",
                min(p for s in piece.spots for p, _ in s))
    return sorted(pieces, key=place)


# ---- 记录和缺口（第 4、5 节） ----

def unknown(name, why):
    return {name: None, name + "_why": why}


def whose(message_name, package):
    if not package["steady"]:
        return None, "cannot_tell"
    if package["own_name"] is None:
        return None, "person_did_not_say"
    return message_name == package["own_name"], None


def make_records(chat, packages):
    """packages 的每一项：sha256、own_name、messages，按加入的先后。"""
    for package in packages:
        times = [m["time"] for m in package["messages"]]
        package["steady"] = None in times or times == sorted(times)
    records = []
    for stretch, piece in enumerate(join(packages), 1):
        for spots in piece.spots:
            spots = sorted(spots)
            message = view(spots, packages)
            first, index = spots[0]
            answers = [whose(packages[p]["messages"][i]["name"], packages[p]) for p, i in spots]
            known = {own for own, _ in answers if own is not None}
            if len(known) == 1:
                own = {"own": known.pop()}
            else:
                own = unknown("own", "cannot_tell" if known else answers[0][1])
            time = {"raw": message["raw_time"], "value": message["time"], "precision": "minute"}
            if message["time"] is None:
                time = {**unknown("raw", "source_gave_none"), **unknown("value", "source_gave_none"),
                        "precision": "unknown"}
            files = []
            for name, sha, why in message["files"]:
                files.append({**({"name": name} if name else unknown("name", "source_gave_none")),
                              **({"sha256": sha} if sha else unknown("sha256", why))})
            records.append({
                "kind": "message", "id": f"{packages[first]['sha256'][:16]}-{index + 1:04d}",
                "chat": chat, "stretch": stretch,
                **unknown("source_number", "source_gave_none"),
                "from": {"name": message["name"], **unknown("account", "source_gave_none")},
                **own,
                "time": {**time, **unknown("utc", "source_gave_none"),
                         **unknown("zone", "source_gave_none")},
                "type": message["type"], "text": message["text"], "files": files,
                "seen_in": [{"original": packages[p]["sha256"], "index": i + 1} for p, i in spots],
            })
    return records


def moment(record):
    """用来比先后的时间：有准确时刻就用它，没有就用钟上的几点。"""
    return record["time"]["utc"] or record["time"]["value"]


def clock(stretch):
    """一段用哪种钟：0 准确时刻，1 只有钟上的几点，2 没有时间。段就照这个先后排。"""
    return min((0 if r["time"]["utc"] else 1 for r in stretch if moment(r)), default=2)


def by_stretch(records):
    stretches = {}
    for record in records:
        stretches.setdefault(record["stretch"], []).append(record)
    return stretches


def find_gaps(records):
    """从一个聊天的消息算出缺口。records 按文件里的顺序。"""
    gaps = []

    def note(what, why, first, last, count=None, **more):
        count = {"count": count} if count else unknown("count", "cannot_tell")
        gaps.append({"what": what, "why": why, "chat": first["chat"],
                     "from": first["id"], "to": last["id"], **more, **count})

    stretches = by_stretch(records)
    latest = {}  # 哪种钟 -> (最晚的结束时间, 那一段的最后一条)
    for number in sorted(stretches):
        stretch, kind = stretches[number], clock(stretches[number])
        times = [moment(r) for r in stretch if moment(r)]
        if not times:
            continue
        if kind in latest:
            why = "no_shared_messages" if min(times) > latest[kind][0] else "overlap_unclear"
            note("messages" if why == "no_shared_messages" else "order", why,
                 latest[kind][1], stretch[0])
        elif latest:
            note("order", "clocks_differ", latest[0][1], stretch[0])
        if kind not in latest or max(times) >= latest[kind][0]:
            latest[kind] = (max(times), stretch[-1])
    before, unread = {}, {}
    for record in records:
        if not moment(record):
            note("order", "no_time", record, record)
        for seen in record["seen_in"]:
            earlier = before.get(seen["original"])
            if earlier and moment(record) and moment(earlier) and moment(record) < moment(earlier):
                note("order", "time_goes_back", earlier, record)
            before[seen["original"]] = record
        for file in record["files"]:
            if file["sha256"] is None:
                name = {k: file[k] for k in ("name", "name_why") if k in file}
                note("file", file["sha256_why"], record, record, count=1, **name)
        for column in record.get("unread", {}):
            unread.setdefault(column, []).append(record)
    for column, seen in unread.items():
        note("fields", "not_understood", seen[0], seen[-1], count=len(seen), name=column)
    return gaps


# ---- 读写文件 ----

def dump(value, **how):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, **how)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def copy(source, target):
    """抄一个文件，边抄边算 sha256。"""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    digest, size = hashlib.sha256(), 0
    with open(source, "rb") as f, open(target, "xb") as out:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
            out.write(block)
        out.flush()
        os.fsync(out.fileno())
    return digest.hexdigest(), size


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def parse(text):
    """读 JSON。100.0 和 100 是同一个数字；NaN 这类不是 JSON 的写法不收。"""
    def number(digits):
        value = float(digits)
        return int(value) if value.is_integer() else value

    def refuse(word):
        raise ValueError(f"不是 JSON：{word}")
    return json.loads(text, parse_float=number, parse_constant=refuse)


def read_lines(folder):
    with open(os.path.join(folder, RECORDS), encoding="utf-8", newline="") as f:
        text = f.read()
    if text and not text.endswith("\n"):
        raise ValueError("最后一行不完整")
    return text.split("\n")[:-1]


def read_manifest(folder):
    with open(os.path.join(folder, MANIFEST), encoding="utf-8") as f:
        return parse(f.read())


def allowed(path):
    return not (path.startswith("/") or "\\" in path or any(ord(c) < 32 for c in path)
                or any(p == "" or p.startswith(".") for p in path.split("/")))


def read_sums(folder):
    sums = {}
    with open(os.path.join(folder, SUMS), encoding="utf-8", newline="") as f:
        for line in f.read().split("\n")[:-1]:
            found = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
            if not found or found.group(2) in sums:
                raise ValueError(line)
            sums[found.group(2)] = found.group(1)
    return sums


def empty(folder):
    """访达会自己放一个 .DS_Store，不算。"""
    return not [name for name in os.listdir(folder) if name != ".DS_Store"]


def settle(folder):
    """上次写到一半的：写齐了就接着搬完，没写齐就丢掉。归档本身始终完整。"""
    incoming = os.path.join(folder, INCOMING)
    if os.path.exists(os.path.join(incoming, READY)):
        move_in(folder)
    elif os.path.isdir(incoming):
        shutil.rmtree(incoming)


def move_in(folder):
    incoming = os.path.join(folder, INCOMING)
    for place, _, names in os.walk(incoming):
        for name in names:
            path = os.path.relpath(os.path.join(place, name), incoming)
            if path != READY:
                target = os.path.join(folder, path)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                os.replace(os.path.join(incoming, path), target)
    os.remove(os.path.join(incoming, READY))
    shutil.rmtree(incoming)


def finish(folder, manifest, lines, sums):
    """把清单、记录和校验值写进 .incoming，写齐之后再一起搬进来。"""
    incoming = os.path.join(folder, INCOMING)
    records = "".join(line + "\n" for line in lines).encode("utf-8")
    described = (dump(manifest, indent=1) + "\n").encode("utf-8")
    sums = {**sums, RECORDS: hashlib.sha256(records).hexdigest(),
            MANIFEST: hashlib.sha256(described).hexdigest()}
    write(os.path.join(incoming, RECORDS), records)
    write(os.path.join(incoming, MANIFEST), described)
    write(os.path.join(incoming, SUMS),
          "".join(f"{sums[p]}  {p}\n" for p in sorted(sums)).encode("utf-8"))
    write(os.path.join(incoming, READY), b"")
    move_in(folder)


# ---- 核对（第 8 节） ----

def file_problems(folder):
    """只看文件本身：少了、变了、多了、路径不允许。返回 (问题, 校验表)。"""
    if not os.path.isfile(os.path.join(folder, SUMS)):
        return [("file_missing", SUMS)], {}
    try:
        sums = read_sums(folder)
    except (ValueError, OSError):
        return [("file_changed", SUMS)], {}
    problems, present = [], set()
    for place, folders, names in os.walk(folder):
        folders[:] = [d for d in folders if not d.startswith(".")]
        for name in folders + names:
            full = os.path.join(place, name)
            path = os.path.relpath(full, folder).replace(os.sep, "/")
            if name.startswith("."):
                continue
            if os.path.islink(full) or not (os.path.isdir(full) or os.path.isfile(full)):
                problems.append(("path_not_allowed", path))
                present.add(path)
            elif name in names:
                present.add(path)
                if path not in sums and path != SUMS:
                    problems.append(("file_extra", path))
    bad_paths = {p for code, p in problems if code == "path_not_allowed"}
    for path in set(sums) | {MANIFEST, RECORDS}:
        if not allowed(path):
            problems.append(("path_not_allowed", path))
        elif path in bad_paths or (path in present and path not in sums):
            continue
        elif path not in present:
            problems.append(("file_missing", path))
        elif sha256_of(os.path.join(folder, path)) != sums[path]:
            problems.append(("file_changed", path))
    return problems, sums


def explained(value):
    """每个 null 旁边都有 _why，也没有大到读不准的数字（第 1、2 节）。"""
    if isinstance(value, dict):
        return all(isinstance(value.get(k + "_why"), str) and value[k + "_why"] != ""
                   if v is None else explained(v) for k, v in value.items())
    if isinstance(value, list):
        return all(explained(v) for v in value)
    return type(value) not in (int, float) or abs(value) <= BIGGEST


def shaped(value, shape):
    """value 有没有 shape 要求的字段和类型。多出来的字段不管。"""
    if isinstance(shape, dict):
        return isinstance(value, dict) and all(
            k in value and shaped(value[k], s) for k, s in shape.items())
    if isinstance(shape, list):
        return isinstance(value, list) and all(shaped(v, shape[0]) for v in value)
    if isinstance(shape, tuple):
        return any(shaped(value, s) for s in shape)
    if isinstance(shape, re.Pattern):
        return isinstance(value, str) and bool(shape.search(value))
    return type(value) is shape if isinstance(shape, type) else value == shape


def short(gaps):
    return sorted(({k: g[k] for k in ("what", "why", "chat", "from", "to")} for g in gaps),
                  key=lambda g: (g["chat"], g["from"], g["to"], g["what"], g["why"]))


def forwarded(source):
    return source["app"] == "WeChat" and source["way_in"] == "forwarded_by_person"


def ours(manifest, chat):
    """这个聊天的原包是不是都能由本工具重新读一遍。"""
    sources = {s["id"]: s for s in manifest["sources"]}
    return all(forwarded(sources[o["source"]])
               for o in manifest["originals"] if chat in o["chats"])


def reread(folder, manifest, chat, limits):
    """把一个聊天的转发包重新读一遍，返回 (消息记录, 媒体, 读了哪些原件)。"""
    sources = {s["id"]: s for s in manifest["sources"]}
    packages, media, originals = [], [], []
    for original in manifest["originals"]:
        if chat in original["chats"] and forwarded(sources[original["source"]]):
            package = load(os.path.join(folder, original["path"]), limits=limits)
            media += package["media"]
            originals.append(original)
            packages.append({"sha256": original["sha256"], "own_name": original["own_name"],
                             "messages": package["messages"]})
    return make_records(chat, packages), media, originals


def manifest_problem(folder, manifest, sums):
    """清单自己说不通，或者和校验表、文件大小对不上。"""
    if not shaped(manifest, MANIFEST_SHAPE) or not explained(manifest):
        return True
    for part in ("sources", "chats"):
        ids = [x["id"] for x in manifest[part]]
        if len(ids) != len(set(ids)):
            return True
    sources = {s["id"]: s for s in manifest["sources"]}
    chats = {c["id"] for c in manifest["chats"]}
    for part in ("originals", "media"):
        hashes = [x["sha256"] for x in manifest[part]]
        if len(hashes) != len(set(hashes)):
            return True
        if any(sums.get(x["path"]) != x["sha256"]
               or not x["path"].startswith(f"{part}/{x['sha256']}") for x in manifest[part]):
            return True
        listed = {x["path"] for x in manifest[part]}
        if any(p.startswith(part + "/") and p not in listed for p in sums):
            return True
    return (any(o["source"] not in sources or not chats.issuperset(o["chats"])
                or len(o["chats"]) != len(set(o["chats"]))
                or forwarded(sources[o["source"]]) and len(o["chats"]) != 1 or o["records"] < 0
                for o in manifest["originals"])
            or any(os.path.getsize(os.path.join(folder, x["path"])) != x["bytes"]
                   for x in manifest["originals"] + manifest["media"]))


def in_pieces(stretch):
    """一段里的几个原件，有没有靠共同的消息连成一片。"""
    pieces = []
    for record in stretch:
        here = {s["original"] for s in record["seen_in"]}
        apart = [p for p in pieces if not p & here]
        pieces = apart + [here.union(*(p for p in pieces if p & here))]
    return len(pieces) > 1


def misplaced(messages, manifest):
    """不看原件也能查的：编号、出处、先后（第 4 节末尾，第 5 节第 2 条）。"""
    number = {o["sha256"]: n for n, o in enumerate(manifest["originals"])}
    media = {m["sha256"] for m in manifest["media"]}
    app = {s["id"]: s["app"] for s in manifest["sources"]}
    found, chats, numbered = {}, {}, set()
    for record in messages:
        spots = record["seen_in"]
        order = [number.get(s["original"], -1) for s in spots]
        if not spots or order[0] < 0 or order != sorted(set(order)):
            return True
        if any(f["sha256"] is not None and f["sha256"] not in media for f in record["files"]):
            return True
        if record["id"] != f"{spots[0]['original'][:16]}-{spots[0]['index']:04d}":
            return True
        if record["time"]["zone"] is not None and record["time"].get("zone_why") not in (
                "source_gave", "person_said"):
            return True
        if (not isinstance(record.get("unread", {}), dict)
                or any(type(s.get("differs", True)) is not bool for s in spots)):
            return True
        for spot in spots:
            found.setdefault(spot["original"], []).append(
                (spot["index"], record["chat"], record["stretch"]))
        chats.setdefault(record["chat"], []).append(record)
        if record["source_number"] is not None:
            given = (record["chat"], app[manifest["originals"][order[0]]["source"]],
                     record["source_number"])
            if given in numbered:
                return True
            numbered.add(given)
    for original in manifest["originals"]:
        spots, last = found.get(original["sha256"], []), {}
        if len(spots) != original["records"] or sorted(i for i, _, _ in spots) != list(
                range(1, len(spots) + 1)):
            return True
        for index, chat, stretch in spots:
            before = last.setdefault(chat, (0, stretch))
            if chat not in original["chats"] or index < before[0] or stretch != before[1]:
                return True
            last[chat] = (index, stretch)
    for stored in chats.values():
        order, stretches, keys = [r["stretch"] for r in stored], by_stretch(stored), []
        if order != sorted(order) or sorted(stretches) != list(range(1, len(stretches) + 1)):
            return True
        for stretch in stretches.values():
            if len({bool(r["time"]["utc"]) for r in stretch if moment(r)}) > 1 or in_pieces(stretch):
                return True
            keys.append((clock(stretch), min((moment(r) for r in stretch if moment(r)), default=""),
                         min(number[r["seen_in"][0]["original"]] for r in stretch)))
        if keys != sorted(keys):
            return True
    return False


def content_problems(folder, manifest, limits):
    """文件和清单都说得通时，核对内容。返回 (问题, 算出来的缺口, 全部记录)。"""
    records = [parse(line) for line in read_lines(folder)]
    ids = [r["id"] for r in records]
    if len(ids) != len(set(ids)) or not all(explained(r) and shaped(
            r, MESSAGE_SHAPE if r["kind"] == "message" else {"kind": SOME, "id": SOME})
            for r in records):
        return ["records_wrong"], [], records
    problems, gaps, position = [], [], 0
    for chat in [c["id"] for c in manifest["chats"]]:
        stored = []
        while (position < len(records) and records[position]["kind"] == "message"
               and records[position]["chat"] == chat):
            stored.append(records[position])
            position += 1
        gaps += find_gaps(stored)
        expected, media, originals = reread(folder, manifest, chat, limits)
        read = {o["sha256"] for o in originals}
        mine = [r for r in stored if any(s["original"] in read for s in r["seen_in"])]
        # 同一个聊天里还有别的来源时，转发包的段不从 1 开始，所以只比先后
        place = {n: i for i, n in enumerate(sorted({r["stretch"] for r in mine}), 1)}
        if [{**{k: v for k, v in r.items() if k in MESSAGE_FIELDS}, "stretch": place[r["stretch"]]}
                for r in mine] != expected:
            problems.append("records_wrong")
        known = {m["sha256"] for m in manifest["media"]}
        seen = collections.Counter(s["original"] for r in expected for s in r["seen_in"])
        if any(m["sha256"] not in known for m in media) or any(
                o["records"] != seen[o["sha256"]] for o in originals):
            problems.append("manifest_wrong")
    if any(r["kind"] == "message" for r in records[position:]) or misplaced(
            records[:position], manifest):
        problems.append("records_wrong")
    counts = {}
    for record in records:
        counts[record["kind"]] = counts.get(record["kind"], 0) + 1
    if counts != {k: n for k, n in manifest["counts"].items() if n != 0} or not all(type(n) is int for n in manifest["counts"].values()):
        problems.append("manifest_wrong")

    def whole(gap_list):
        return sorted(dump(g, sort_keys=True) for g in gap_list)
    if whole(gaps) != whole(manifest["gaps"]):
        problems.append("gaps_wrong")
    return problems, gaps, records


def check(folder, limits=LIMITS):
    """核对一份归档，返回第 8 节的结果。"""
    problems, sums = file_problems(folder)
    gaps, records = [], []
    if not problems:
        looking_at = "manifest_wrong"  # 读到看不懂的地方时，问题算在谁头上
        try:
            manifest = read_manifest(folder)
            if manifest.get("version") != "0.1":
                problems = [("version_unknown", None)]
            elif manifest_problem(folder, manifest, sums):
                problems = [("manifest_wrong", None)]
            else:
                looking_at = "records_wrong"
                found, gaps, records = content_problems(folder, manifest, limits)
                problems = [(code, None) for code in found]
        except (ValueError, LookupError, TypeError, AttributeError, RecursionError, Refused):
            problems = [(looking_at, None)]
    nothing = {k: None for k in ("counts", "originals", "media", "order", "gaps")}
    if problems:
        listed = [{"code": c, **({"path": p} if p else {})}
                  for c, p in sorted(set(problems), key=lambda x: (x[0], x[1] or ""))]
        return {"ok": False, **nothing, "problems": listed}
    order = hashlib.sha256("".join(r["id"] + "\n" for r in records).encode("utf-8")).hexdigest()
    return {"ok": True, "counts": manifest["counts"], "originals": len(manifest["originals"]),
            "media": len(manifest["media"]), "order": order, "gaps": short(gaps), "problems": []}


def must_be_sound(folder, limits):
    result = check(folder, limits)
    if not result["ok"]:
        details = "；".join(p["code"] + (" " + p["path"] if "path" in p else "")
                           for p in result["problems"])
        raise Refused(f"归档没有通过核对，先不动它：{details}")
    return result


# ---- 使用者能做的四件事 ----

def choose_source(manifest, app_version, may_teach, why):
    version = ({"app_version": app_version} if app_version
               else unknown("app_version", "person_did_not_say"))
    for source in reversed(manifest["sources"]):
        if (source["app"] == "WeChat" and source["way_in"] == "forwarded_by_person"
                and source["app_version"] == version["app_version"]
                and (may_teach is None
                     or (source["may_teach"], source["may_teach_why"]) == (may_teach, why))):
            return source["id"]
    number = f"s{len(manifest['sources']) + 1}"
    manifest["sources"].append({
        "id": number, "app": "WeChat", **version, "way_in": "forwarded_by_person",
        "may_teach": may_teach or "unknown", "may_teach_why": why or "person_did_not_say"})
    return number


def choose_chat(manifest, chat, new_chat):
    if bool(chat) == bool(new_chat):
        raise Refused("要说明是哪个聊天：新的用 --new-chat 标题，接着已有的用 --chat 编号")
    if new_chat:
        number = f"c{len(manifest['chats']) + 1}"
        manifest["chats"].append({"id": number, "title": new_chat, "title_from": "person",
                                  **unknown("account", "source_gave_none"),
                                  **unknown("complete", "cannot_tell")})
        return number
    if chat not in [c["id"] for c in manifest["chats"]]:
        known = "、".join(f"{c['id']}（{c['title']}）" for c in manifest["chats"]) or "还没有"
        raise Refused(f"归档里没有聊天 {chat}。已有的：{known}")
    if not ours(manifest, chat):
        raise Refused(f"聊天 {chat} 里有这个工具读不了的原件，不能往里加")
    return chat


def teach_answer(may_teach, why):
    if may_teach is not None and may_teach not in TEACH:
        raise Refused("may-teach 只能是：" + "、".join(TEACH))
    if may_teach not in (None, "unknown") and not why:
        raise Refused("决定能不能拿来教模型，要写下依据（--why）")


def import_package(path, folder, chat=None, new_chat=None, own_name=None, app_version=None,
                   may_teach=None, why=None, now=None, limits=LIMITS):
    """把一个包加进归档。同一个包再来一次，什么都不变。"""
    teach_answer(may_teach, why)
    if not os.path.isfile(path):
        raise Refused(f"找不到这个包：{path}")
    if os.path.getsize(path) > limits["zip_bytes"]:
        raise Refused("包太大")
    existed = os.path.isdir(folder)
    if existed:
        settle(folder)
    if existed and os.path.exists(os.path.join(folder, MANIFEST)):
        must_be_sound(folder, limits)
        manifest, lines, sums = read_manifest(folder), read_lines(folder), read_sums(folder)
    elif existed and not empty(folder):
        raise Refused("这个文件夹不是归档，里面又有别的东西")
    else:
        manifest = {"format": "social-archive", "version": "0.1", "written_by": TOOL,
                    "sources": [], "chats": [], "originals": [], "media": [],
                    "counts": {}, "gaps": []}
        lines, sums = [], {}

    incoming = os.path.join(folder, INCOMING)
    try:
        os.makedirs(os.path.join(incoming, "media"))
        waiting = os.path.join(incoming, "originals", "waiting")
        sha, size = copy(path, waiting)
        for original in manifest["originals"]:
            if original["sha256"] == sha:
                shutil.rmtree(incoming)
                return {"already": True, "chat": "、".join(original["chats"]), "added": 0, "names": []}
        package = load(waiting, keep=os.path.join(incoming, "media"), limits=limits)
        chat = choose_chat(manifest, chat, new_chat)
        stored = f"originals/{sha}.zip"
        os.replace(waiting, os.path.join(incoming, stored))
        sums[stored] = sha

        known = {m["sha256"] for m in manifest["media"]}
        for item in package["media"]:
            if item["sha256"] not in known:
                manifest["media"].append(item)
                sums[item["path"]] = item["sha256"]
        for name in os.listdir(os.path.join(incoming, "media")):
            if "media/" + name not in {m["path"] for m in package["media"]
                                       if m["sha256"] not in known}:
                os.remove(os.path.join(incoming, "media", name))

        now = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        manifest["originals"].append({
            "sha256": sha, "bytes": size, "path": stored, "name": os.path.basename(path),
            "source": choose_source(manifest, app_version, may_teach, why), "chats": [chat],
            "records": len(package["messages"]),
            **({"own_name": own_name} if own_name else unknown("own_name", "person_did_not_say")),
            **unknown("own_account", "source_gave_none"), **unknown("made_at", "source_gave_none"),
            **unknown("system", "source_gave_none"), "added_at": now})

        added = rebuild(folder, manifest, lines, chat, waiting_original=(stored, package),
                        limits=limits)
        finish(folder, manifest, added["lines"], sums)
    except BaseException:
        if not os.path.exists(os.path.join(incoming, READY)):
            shutil.rmtree(incoming, ignore_errors=True)
            if not existed and os.path.isdir(folder) and not os.listdir(folder):
                os.rmdir(folder)
        raise
    return {"already": False, "chat": chat, "added": added["count"],
            "names": sorted({m["name"] for m in package["messages"]})}


def rebuild(folder, manifest, lines, chat, waiting_original, limits):
    """重排一个聊天，其他聊天、其他种类的记录和不认识的字段原样保留。"""
    before = [(parse(line), line) for line in lines]
    packages = []
    for original in manifest["originals"]:
        if chat in original["chats"]:
            package = (waiting_original[1] if original["path"] == waiting_original[0]
                       else load(os.path.join(folder, original["path"]), limits=limits))
            packages.append({"sha256": original["sha256"], "own_name": original["own_name"],
                             "messages": package["messages"]})
    messages = make_records(chat, packages)
    extras = {r["id"]: {k: v for k, v in r.items() if k not in MESSAGE_FIELDS}
              for r, _ in before if r["kind"] == "message" and r["chat"] == chat}
    for record in messages:
        for spot in record["seen_in"]:
            for key, value in extras.get(f"{spot['original'][:16]}-{spot['index']:04d}", {}).items():
                record.setdefault(key, value)
    result = []
    for number in [c["id"] for c in manifest["chats"]]:
        if number == chat:
            result += [dump(r) for r in messages]
        else:
            result += [line for r, line in before if r["kind"] == "message" and r["chat"] == number]
    result += [line for r, line in before if r["kind"] != "message"]
    everything = [parse(line) for line in result]
    manifest["counts"] = {}
    for record in everything:
        manifest["counts"][record["kind"]] = manifest["counts"].get(record["kind"], 0) + 1
    manifest["gaps"] = [gap for c in manifest["chats"] for gap in find_gaps(
        [r for r in everything if r["kind"] == "message" and r["chat"] == c["id"]])]
    return {"lines": result, "count": len(result) - len(lines)}


def set_teach(folder, source, may_teach, why, limits=LIMITS):
    """改主意：这个来源能不能拿来教模型。"""
    teach_answer(may_teach, why)
    settle(folder)
    must_be_sound(folder, limits)
    manifest = read_manifest(folder)
    for entry in manifest["sources"]:
        if entry["id"] == source:
            entry["may_teach"], entry["may_teach_why"] = may_teach, why or "person_did_not_say"
            finish(folder, manifest, read_lines(folder), read_sums(folder))
            return
    raise Refused(f"归档里没有来源 {source}")


def restore(folder, target, limits=LIMITS):
    """把归档恢复到一个空文件夹，逐个文件核对。原归档有问题就一个文件也不写。"""
    source, goal = os.path.realpath(folder), os.path.realpath(target)
    if os.path.commonpath([source, goal]) in (source, goal):
        raise Refused("恢复的位置不能在归档里面，也不能把归档包在里面")
    result = must_be_sound(folder, limits)
    existed = os.path.isdir(target)
    if os.path.lexists(target) and (not existed or not empty(target)):
        raise Refused("恢复的位置必须是空文件夹")
    incoming = os.path.join(target, INCOMING)
    try:
        sums = read_sums(folder)
        for path, sha in sums.items():
            if copy(os.path.join(folder, path), os.path.join(incoming, path))[0] != sha:
                raise Refused(f"抄写时内容变了：{path}")
        copy(os.path.join(folder, SUMS), os.path.join(incoming, SUMS))
        write(os.path.join(incoming, READY), b"")
        move_in(target)
    except BaseException:
        if not os.path.exists(os.path.join(incoming, READY)):
            shutil.rmtree(incoming, ignore_errors=True)
            if not existed and os.path.isdir(target) and not os.listdir(target):
                os.rmdir(target)
        raise
    again = check(target, limits)
    if again != result:
        raise Refused("恢复出来的和原来的对不上")
    return again
