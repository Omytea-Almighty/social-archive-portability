"""读微信“转发到其他应用”交出的 ZIP。格式说明见 docs/FORMAT.zh.md 第 7 节。

收到的 ZIP 不可信：这里从不按包里的名字写文件，只按内容的 sha256 命名。
"""
import datetime
import hashlib
import os
import re
import stat
import unicodedata
import zipfile
import zlib

TEXT_NAME = "聊天记录.txt"

LIMITS = {
    "zip_bytes": 1 << 30,        # 整个包 1 GiB
    "members": 2000,             # 包里最多 2000 个文件
    "unpacked_bytes": 2 << 30,   # 解开后合计 2 GiB
    "text_bytes": 16 << 20,      # 聊天记录.txt 16 MiB
}

HEADER = re.compile(
    r"(?:\A|(?<=\n\n))·([^\n]*)\n((\d{4})年(\d{1,2})月(\d{1,2})日 (\d{1,2}):(\d{2}))(?:\n|\Z)")
WITH_FILE = re.compile(r"\[(图片|视频|文件)\](?: ([^\n]+))?\Z")
ONE_BRACKET = re.compile(r"\[[^\[\]\n]{1,20}\](?: [^\n]*)?\Z")
FILE_TYPES = {"图片": "image", "视频": "video", "文件": "file"}


class Refused(Exception):
    """这个包不能收。归档不变。"""


def same_name(name):
    return unicodedata.normalize("NFC", name)


def member_name(info):
    """微信写的名字是 UTF-8，却没打标志，Python 会按 cp437 读，这里还原。"""
    name = info.orig_filename
    if not info.flag_bits & 0x800:
        try:
            name = name.encode("cp437").decode("utf-8")
        except UnicodeError:
            raise Refused("包里有文件名不是 UTF-8，这一版还读不了")
    return name


def check_name(name):
    parts = name.rstrip("/").split("/")
    if (not name or name.startswith("/") or "\\" in name or re.match(r"[A-Za-z]:", name)
            or any(p in ("", ".", "..") for p in parts) or any(ord(c) < 32 for c in name)):
        raise Refused(f"包里有不安全的文件名：{name!r}")


def open_package(path, limits):
    """打开并检查整个包，返回 (ZipFile, {名字: ZipInfo})。"""
    if os.path.getsize(path) > limits["zip_bytes"]:
        raise Refused("包太大")
    try:
        package = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, ValueError, NotImplementedError, OSError) as problem:
        raise Refused(f"打不开这个 ZIP，可能被截断了（{problem}）")
    try:
        infos = package.infolist()
        if len(infos) > limits["members"]:
            raise Refused("包里的文件太多")
        if sum(i.file_size for i in infos) > limits["unpacked_bytes"]:
            raise Refused("包解开后太大")
        members, seen = {}, set()
        for info in infos:
            name = member_name(info)
            check_name(name)
            if info.flag_bits & 0x1:
                raise Refused("包加了密")
            mode = stat.S_IFMT(info.external_attr >> 16)
            if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise Refused(f"包里有符号链接或特殊文件：{name!r}")
            if name.endswith("/"):
                continue
            short = same_name(name).rsplit("/", 1)[-1].casefold()
            if short in seen:  # 正文只写文件名，重名就分不清指哪一个
                raise Refused(f"包里有重名的文件：{name!r}")
            seen.add(short)
            members[same_name(name)] = info
        return package, members
    except Refused:
        package.close()
        raise


def read_member(package, info, most):
    """一块一块读出一个文件。读不全或校验不对就抛 Refused。"""
    total = 0
    try:
        with package.open(info) as f:
            while True:
                block = f.read(1 << 20)
                if not block:
                    break
                total += len(block)
                if total > most:
                    raise Refused("包里的文件比它自己说的大")
                yield block
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError,
            RuntimeError, ValueError, OSError) as problem:
        raise Refused(f"损坏（{problem}）")
    if total != info.file_size:
        raise Refused("损坏（长度不对）")


def extension(name):
    found = re.search(r"\.([A-Za-z0-9]{1,8})\Z", name)
    return "." + found.group(1).lower() if found else ""


def take_media(package, info, name, keep):
    """算出一个文件的 sha256；keep 是文件夹时，同时存进去。返回 (sha256, 字节数, 路径)。"""
    digest, size = hashlib.sha256(), 0
    waiting = os.path.join(keep, "waiting") if keep else None
    out = open(waiting, "wb") if waiting else None
    try:
        for block in read_member(package, info, info.file_size):
            digest.update(block)
            size += len(block)
            if out:
                out.write(block)
    except Refused:
        if out:
            out.close()
            os.remove(waiting)
        raise
    if out:
        out.close()
    stored = digest.hexdigest() + extension(name)
    if waiting:
        os.replace(waiting, os.path.join(keep, stored))
    return digest.hexdigest(), size, "media/" + stored


def parse_text(text):
    """把聊天记录.txt 分成一条条消息：名字、时间原样、读出的时间、正文。"""
    text = text.replace("\r\n", "\n")
    heads = list(HEADER.finditer(text))
    if heads and heads[0].start() == 0:
        found = []
        for head, following in zip(heads, heads[1:] + [None]):
            body = text[head.end():following.start() if following else len(text)]
            if following:  # 去掉两条之间的空行
                body = body[:-1]
            if body.endswith("\n"):  # 去掉正文自己的换行
                body = body[:-1]
            try:
                moment = datetime.datetime(*(int(head.group(g)) for g in range(3, 8)))
            except ValueError:
                raise Refused(f"看不懂的时间：{head.group(2)}")
            found.append((head.group(1), head.group(2), moment.strftime("%Y-%m-%dT%H:%M"), body))
        return found
    if text.startswith("·") and "\n" in text:  # 只转一条时，包里没有时间
        name, body = text[1:].split("\n", 1)
        return [(name, None, None, body[:-1] if body.endswith("\n") else body)]
    raise Refused("看不懂聊天记录.txt 的排版")


def kind_of(body):
    with_file = WITH_FILE.match(body)
    if with_file:
        return FILE_TYPES[with_file.group(1)], [with_file.group(2)]
    if body.startswith("[链接]"):
        return "link", []
    if body.startswith("[视频号]"):
        return "channel", []
    return ("unsure" if ONE_BRACKET.match(body) else "text"), []


def load(path, keep=None, limits=LIMITS):
    """读一个包。keep 给出文件夹时，把里面的媒体按 sha256 存进去。

    返回 {"messages": [...], "media": [...]}。消息里的 files 是 (名字, sha256, 为什么没有)。
    """
    package, members = open_package(path, limits)
    with package:
        text_info = members.pop(TEXT_NAME, None)
        if text_info is None:
            raise Refused(f"包里没有 {TEXT_NAME}")
        if text_info.file_size > limits["text_bytes"]:
            raise Refused(f"{TEXT_NAME} 太大")
        try:
            data = b"".join(read_member(package, text_info, text_info.file_size))
        except Refused as problem:
            raise Refused(f"{TEXT_NAME} {problem}")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Refused(f"{TEXT_NAME} 不是 UTF-8，这一版还读不了")

        media, by_name = {}, {}
        for name, info in members.items():
            try:
                sha, size, stored = take_media(package, info, name, keep)
                media.setdefault(sha, {"sha256": sha, "bytes": size, "path": stored})
                outcome = (sha, None)
            except Refused:
                outcome = (None, "damaged_in_package")
            by_name[name.rsplit("/", 1)[-1]] = outcome

    messages = []
    for sender, raw_time, value, body in parse_text(text):
        kind, names = kind_of(body)
        files = [(name,) + by_name.get(same_name(name or ""), (None, "not_in_package"))
                 for name in names]
        messages.append({"name": sender, "raw_time": raw_time, "time": value,
                         "type": kind, "text": body, "files": files})
    return {"messages": messages, "media": list(media.values())}
