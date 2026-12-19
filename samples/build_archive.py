"""用第一套工具把 samples/packages/ 做成一份示范归档。

运行：python3 samples/build_archive.py [位置]，默认写到 samples/archive/。
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from social_archive.archive import import_package  # noqa: E402


def build(target, imports=None):
    """按 expected.json 里的先后导入，返回 {聊天标题: 编号}。"""
    if imports is None:
        with open(os.path.join(HERE, "expected.json"), encoding="utf-8") as f:
            imports = json.load(f)["imports"]
    chats = {}
    for n, item in enumerate(imports):
        known = chats.get(item["chat"])
        done = import_package(
            os.path.join(HERE, "packages", item["package"]), target,
            chat=known, new_chat=None if known else item["chat"], own_name=item["own_name"],
            now=f"2026-12-19T10:00:{n:02d}Z")
        chats[item["chat"]] = done["chat"]
    return chats


if __name__ == "__main__":
    place = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "archive")
    if len(sys.argv) < 2:
        shutil.rmtree(place, ignore_errors=True)
    build(place)
