"""测试共用的小工具。"""
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT, os.path.join(ROOT, "samples")):
    if path not in sys.path:
        sys.path.insert(0, path)

PACKAGES = os.path.join(ROOT, "samples", "packages")
REFUSED = os.path.join(ROOT, "samples", "refused")
SECOND = os.path.join(ROOT, "second-reader", "check.mjs")


def expected():
    with open(os.path.join(ROOT, "samples", "expected.json"), encoding="utf-8") as f:
        return json.load(f)


def snapshot(folder):
    """文件夹里每个文件的路径和内容。"""
    found = {}
    for place, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(place, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, folder)] = f.read()
    return found


def records(folder):
    with open(os.path.join(folder, "records.jsonl"), encoding="utf-8", newline="") as f:
        return [json.loads(line) for line in f.read().split("\n")[:-1]]


def manifest(folder):
    with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def save(folder, new_records=None, new_manifest=None):
    """改动内容之后重算校验值：只有核对内容才能发现这种改动。"""
    if new_records is not None:
        with open(os.path.join(folder, "records.jsonl"), "w", encoding="utf-8", newline="") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in new_records)
    if new_manifest is not None:
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(new_manifest, f, ensure_ascii=False)
    refresh_sums(folder)


def refresh_sums(folder):
    sums = {p.replace(os.sep, "/"): hashlib.sha256(data).hexdigest()
            for p, data in snapshot(folder).items() if p != "SHA256SUMS"}
    with open(os.path.join(folder, "SHA256SUMS"), "w", encoding="utf-8", newline="") as f:
        f.writelines(f"{sums[p]}  {p}\n" for p in sorted(sums))


def second_reader(folder):
    """运行第二个读取器，返回它的结果。"""
    done = subprocess.run(["node", SECOND, folder, "--json"], capture_output=True, text=True,
                          encoding="utf-8", timeout=120)
    if done.returncode not in (0, 1) or done.stderr:
        raise AssertionError(f"第二个读取器出错：{done.returncode} {done.stderr}")
    result = json.loads(done.stdout)
    assert (done.returncode == 0) == result["ok"]
    return result
