"""做出本仓库的虚构样本。所有人名、对话和图片都是编的。

运行：python3 samples/make_samples.py
会写出 samples/packages/、samples/refused/ 和 samples/expected.json。

expected.json 里的答案来自这里的剧本，不来自导入程序：每条消息在剧本里有一个编号
（T1、G1……），编号不会写进包里，就像真的来源也不给编号一样。
"""
import datetime
import json
import os
import shutil
import struct
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = "聊天记录内的图片、视频和文件/"
ME = "林小满"


def make_zip(entries):
    """按微信包的样子写 ZIP：deflate，文件名是 UTF-8 但不打 UTF-8 标志。

    entries 的每一项是 (名字, 内容, 选项)。选项 damage=True 会弄坏压缩后的内容。
    """
    body, central = b"", b""
    for name, data, options in entries:
        raw_name = name if isinstance(name, bytes) else name.encode("utf-8")
        packer = zlib.compressobj(9, zlib.DEFLATED, -15)
        packed = packer.compress(data) + packer.flush()
        if options.get("damage"):
            middle = len(packed) // 2
            packed = packed[:middle] + bytes([packed[middle] ^ 0xFF]) + packed[middle + 1:]
        size = options.get("claimed_size", len(data))
        flags = options.get("flags", 0)
        shared = struct.pack("<HHHHHLLLHH", 20, flags, 8, 0, 0x5CA3,
                             zlib.crc32(data), len(packed), size, len(raw_name), 0)
        central += (b"PK\x01\x02" + struct.pack("<H", 20 | (3 << 8)) + shared
                    + struct.pack("<HHHLL", 0, 0, 0, options.get("mode", 0o100644) << 16, len(body))
                    + raw_name)
        body += b"PK\x03\x04" + shared + raw_name + packed
    end = b"PK\x05\x06" + struct.pack("<HHHHLLH", 0, 0, len(entries), len(entries),
                                      len(central), len(body), 0)
    return body + central + end


def picture(red, green, blue, side=24):
    """一张纯色小图。"""
    def chunk(kind, data):
        return (struct.pack(">L", len(data)) + kind + data
                + struct.pack(">L", zlib.crc32(kind + data)))
    row = b"\x00" + bytes([red, green, blue]) * side
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">LLBBBBB", side, side, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * side)) + chunk(b"IEND", b""))


def shown_time(moment):
    return f"{moment.year}年{moment.month}月{moment.day}日 {moment:%H:%M}"


LINES = [
    "早", "今天去看那间工作室吗？", "去，十点在门口见", "好", "我带卷尺", "你记得问一下能不能钉墙",
    "记下了", "昨天的汤太咸了", "哈哈哈", "下次少放一勺", "行", "窗户朝北，光线很匀",
    "那正好放画架", "租金比上次那间低一点", "但是没有电梯", "四楼，还行\n就是搬桌子会累",
    "我可以找人帮忙", "先别定，再看一间", "好", "晚上吃什么", "面", "又是面",
    "那你说", "……面吧", "笑死", "到家说一声", "到了", "早点睡", "你也是", "明天见",
]


def studio_chat():
    """和阿宁的对话，T1 到 T240。"""
    files = {
        7: ("image", "工作室门口", picture(200, 120, 60)),
        98: ("image", "窗户", picture(90, 140, 200)),
        120: ("image", "没能带出来的图", None),
        215: ("image", "坏掉的图", picture(40, 160, 90)),
        230: ("file", "户型图.pdf", "虚构文件，不是真的 PDF。\n".encode("utf-8") * 20),
    }
    moment = datetime.datetime(2026, 5, 1, 9, 3)
    story = {}
    for n in range(1, 241):
        text = LINES[(n * 7) % len(LINES)]
        sender = ME if (n * 5) % 9 < 4 else "阿宁"
        if n in (99, 100):  # 同一分钟里，同一个人真的说了两次“好”
            text, sender = "好", "阿宁"
        story[f"T{n}"] = {"from": sender, "time": moment, "text": text, "file": files.get(n)}
        if n != 99:
            moment += datetime.timedelta(minutes=(0, 1, 0, 2, 1, 0, 14)[n % 7])
        if n % 40 == 0:
            moment += datetime.timedelta(hours=9)
    return story


def hiking_group():
    """周末爬山群，G1 到 G21。群里也有一个阿宁，但不是同一个人。"""
    plain = [
        ("老周", "周六爬山，谁来"), ("阿宁", "我来，我带水果"), (ME, "算我一个"),
        ("老周", "[链接] 山脚停车场怎么走 <https://example.com/parking>"),
        ("小贝", "[视频号] 山顶的云 <https://example.com/clouds>"), ("阿宁", "[语音] 12\""),
        (ME, "几点集合？\n我从南边过来\n\n可能要晚十分钟"), ("老周", "七点半"),
        ("小贝", "[视频] 上次的山路.mp4"), ("阿宁", "[破涕为笑]"), (ME, "收到"),
        ("老周", "带外套"), ("小贝", "好"), (ME, "好"), ("阿宁", "我可能晚到"),
        ("老周", "不急"), (ME, "在停车场了"), ("小贝", "看到你了"), ("老周", "出发"),
        ("阿宁", "等等我"), ("老周", "下周还去吗"),
    ]
    moment = datetime.datetime(2026, 5, 8, 20, 10)
    story = {}
    for n, (sender, text) in enumerate(plain, 1):
        video = ("video", "上次的山路.mp4", b"made-up bytes, not a real video\n" * 8) if n == 9 else None
        story[f"G{n}"] = {"from": sender, "time": moment, "text": text, "file": video}
        moment += datetime.timedelta(minutes=n % 3)
    return story


def package(story, keys, stamp, damaged=(), dated=True):
    """把剧本里的一段做成一个包。图片的名字故意用转出的时刻，两次转出就不同，因为格式不许靠名字认。"""
    blocks, entries, count = [], [], 0
    for key in keys:
        message = story[key]
        text = message["text"]
        if message["file"]:
            kind, label, data = message["file"]
            if kind == "image":
                count += 1
                name = f"微信图片_{stamp[:8]}{stamp[9:13]}_{count}.png"
                text = f"[图片] {name}"
            else:
                name = label
                text = {"file": "[文件] ", "video": "[视频] "}[kind] + name
            if data is not None:
                entries.append((FOLDER + name, data, {"damage": key in damaged}))
        when = shown_time(message["time"]) + "\n" if dated else ""
        blocks.append(f"·{message['from']}\n{when}{text}\n")
    return make_zip([("聊天记录.txt", "\n".join(blocks).encode("utf-8"), {})] + entries)


def keys(letter, first, last):
    return [f"{letter}{n}" for n in range(first, last + 1)]


def main():
    studio, group = studio_chat(), hiking_group()
    plan = [
        # 时刻戳、聊天、剧本、包含哪几条、坏掉的、有没有时间
        ("20260503_214512", "和阿宁", studio, keys("T", 1, 100), (), True),
        ("20260504_081020", "和阿宁", studio, keys("T", 96, 170), (), True),
        ("20260510_200733", "和阿宁", studio, keys("T", 201, 240), ("T215",), True),
        ("20260511_120001", "和阿宁", studio, keys("T", 90, 110), (), True),
        ("20260509_230102", "周末爬山", group, keys("G", 1, 14), (), True),
        ("20260510_091500", "周末爬山", group, keys("G", 13, 20), (), True),
        ("20260510_091640", "周末爬山", group, keys("G", 21, 21), (), False),
    ]
    for folder in ("packages", "refused"):
        shutil.rmtree(os.path.join(HERE, folder), ignore_errors=True)
        os.makedirs(os.path.join(HERE, folder))

    def write(folder, name, data):
        with open(os.path.join(HERE, folder, name), "wb") as f:
            f.write(data)

    imports = []
    for stamp, chat, story, chosen, damaged, dated in plan:
        name = f"聊天记录_{stamp}.zip"
        write("packages", name, package(story, chosen, stamp, damaged, dated))
        imports.append({"package": name, "chat": chat, "own_name": ME, "messages": chosen})

    first = package(studio, keys("T", 1, 100), "20260503_214512")
    write("refused", "被截断.zip", first[:len(first) * 2 // 3])
    hello = "·阿宁\n2026年5月1日 09:03\n早\n".encode("utf-8")
    write("refused", "名字指到外面.zip",
          make_zip([("聊天记录.txt", hello, {}), ("../外面.txt", b"made up", {})]))
    write("refused", "没有聊天记录.zip", make_zip([("别的.txt", hello, {})]))

    stories = {**studio, **group}
    expected = {
        "note": "全部是虚构的。答案来自 make_samples.py 里的剧本，不来自导入程序。",
        "imports": imports,
        "stretches": {
            "和阿宁": [keys("T", 1, 170), keys("T", 201, 240)],
            "周末爬山": [keys("G", 1, 14), keys("G", 13, 20), keys("G", 21, 21)],
        },
        "gaps": [
            {"what": "messages", "why": "no_shared_messages", "from": "T170", "to": "T201"},
            {"what": "file", "why": "not_in_package", "from": "T120", "to": "T120"},
            {"what": "file", "why": "damaged_in_package", "from": "T215", "to": "T215"},
            {"what": "order", "why": "overlap_unclear", "from": "G14", "to": "G13"},
            {"what": "order", "why": "no_time", "from": "G21", "to": "G21"},
        ],
        "truth": {
            key: {"from": m["from"], "own": m["from"] == ME,
                  "time": None if key == "G21" else m["time"].strftime("%Y-%m-%dT%H:%M"),
                  "text": None if m["file"] and m["file"][0] == "image" else
                  (f"[文件] {m['file'][1]}" if m["file"] and m["file"][0] == "file" else m["text"])}
            for key, m in stories.items()
        },
        "refused": sorted(os.listdir(os.path.join(HERE, "refused"))),
    }
    with open(os.path.join(HERE, "expected.json"), "w", encoding="utf-8") as f:
        json.dump(expected, f, ensure_ascii=False, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
