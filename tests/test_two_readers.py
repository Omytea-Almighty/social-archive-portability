"""两个互不共用代码的读取器，对同一份归档应得出同样的结论。"""
import base64
import copy
import datetime
import os
import random
import shutil
import sqlite3
import unittest

import helpers
from helpers import manifest, records, refresh_sums, save, second_reader
from test_archive import Case

import build_archive
import make_backup_archive as backup
from make_samples import FOLDER, ME, make_zip, picture, shown_time
from social_archive.archive import check, read_lines, restore
from social_archive.package import Refused


@unittest.skipUnless(shutil.which("node"), "没有安装 node，第二个读取器没有运行")
class TwoReaders(Case):
    def agree(self, folder):
        first, second = check(folder), second_reader(folder)
        self.assertEqual(first, second)
        return first

    def samples(self):
        build_archive.build(self.folder)
        return self.folder

    def test_sample_archive_and_its_restored_copy(self):
        kept = self.agree(os.path.join(helpers.ROOT, "samples", "archive"))
        self.assertTrue(kept["ok"])
        restore(self.samples(), self.path("恢复"))
        self.assertEqual(self.agree(self.path("恢复")), kept)
        found = {(g["what"], g["why"]) for g in kept["gaps"]}
        self.assertEqual(found, {
            ("messages", "no_shared_messages"), ("file", "not_in_package"),
            ("file", "damaged_in_package"), ("order", "overlap_unclear"), ("order", "no_time")})

    def test_after_every_single_import(self):
        imports = helpers.expected()["imports"]
        for n in range(1, len(imports) + 1):
            folder = self.path(f"前{n}包")
            build_archive.build(folder, imports[:n])
            self.assertTrue(self.agree(folder)["ok"])

    def test_damaged_files(self):
        self.samples()
        media = manifest(self.folder)["media"][0]["path"]
        original = manifest(self.folder)["originals"][0]["path"]

        def flip(path):
            def change(folder):
                with open(os.path.join(folder, path), "r+b") as f:
                    f.seek(30)
                    byte = f.read(1)
                    f.seek(30)
                    f.write(bytes([byte[0] ^ 1]))
            return change

        def link(folder):
            os.remove(os.path.join(folder, media))
            os.symlink("/etc/hosts", os.path.join(folder, media))

        def add_line(line):
            def change(folder):
                with open(os.path.join(folder, "SHA256SUMS"), "a", encoding="utf-8") as f:
                    f.write(line)
            return change

        def stray(folder):
            with open(os.path.join(folder, "多出来的.txt"), "w") as f:
                f.write("x")

        cases = {
            "图片变了": (flip(media), [("file_changed", media)]),
            "原包变了": (flip(original), [("file_changed", original)]),
            "清单变了": (flip("manifest.json"), [("file_changed", "manifest.json")]),
            "记录变了": (flip("records.jsonl"), [("file_changed", "records.jsonl")]),
            "原包少了": (lambda d: os.remove(os.path.join(d, original)), [("file_missing", original)]),
            "图片少了": (lambda d: os.remove(os.path.join(d, media)), [("file_missing", media)]),
            "记录少了": (lambda d: os.remove(os.path.join(d, "records.jsonl")),
                     [("file_missing", "records.jsonl")]),
            "清单少了": (lambda d: os.remove(os.path.join(d, "manifest.json")),
                     [("file_missing", "manifest.json")]),
            "校验表少了": (lambda d: os.remove(os.path.join(d, "SHA256SUMS")),
                      [("file_missing", "SHA256SUMS")]),
            "校验表看不懂": (add_line("不是校验值\n"), [("file_changed", "SHA256SUMS")]),
            "换成链接": (link, [("path_not_allowed", media)]),
            "多出文件": (stray, [("file_extra", "多出来的.txt")]),
            "列了点开头的": (add_line("0" * 64 + "  .藏着\n"), [("path_not_allowed", ".藏着")]),
            "指到外面": (add_line("0" * 64 + "  ../../外面\n"), [("path_not_allowed", "../../外面")]),
        }
        for n, (name, (change, problems)) in enumerate(cases.items()):
            with self.subTest(name):
                folder = self.path(f"坏{n}")
                shutil.copytree(self.folder, folder)
                change(folder)
                result = self.agree(folder)
                self.assertEqual([(p["code"], p["path"]) for p in result["problems"]], problems)
                self.assertIsNone(result["counts"])

    def test_changes_hidden_behind_fresh_sums(self):
        """内容被改，校验值也重算过：两个读取器都要靠原包发现。"""
        self.samples()
        lines, described = records(self.folder), manifest(self.folder)

        def set_to(where, *path_and_value):
            *path, last, value = path_and_value

            def change(lines, described):
                spot = lines if where == "records" else described
                for step in path:
                    spot = spot[step]
                spot[last] = value
            return change

        def swap(lines, described):
            lines[10], lines[11] = lines[11], lines[10]

        def renumber(lines, described):
            """把断开的两段说成一段，顺手删掉缺口。"""
            for r in lines:
                if r["chat"] == "c1":
                    r["stretch"] = 1
            described["gaps"] = [g for g in described["gaps"] if g["what"] != "messages"]

        def drop(lines, described):
            del lines[10]
            described["counts"]["message"] -= 1

        def null_without_why(lines, described):
            del lines[5]["source_number_why"]

        def heal(lines, described):
            """假装坏掉的图没坏。"""
            for r in lines:
                for f in r["files"]:
                    if f.pop("sha256_why", None):
                        f["sha256"] = described["media"][0]["sha256"]
            described["gaps"] = [g for g in described["gaps"] if g["what"] != "file"]

        cases = {
            "换了顺序": (swap, "records_wrong"), "少了一条": (drop, "records_wrong"),
            "别人的话说成自己的": (set_to("records", 0, "own", not lines[0]["own"]), "records_wrong"),
            "改了字": (set_to("records", 0, "text", "没说过的话"), "records_wrong"),
            "改了名字": (set_to("records", 0, "from", "name", "别人"), "records_wrong"),
            "改了时间": (set_to("records", 0, "time", "value", "2026-05-01T09:02"), "records_wrong"),
            "编了编号": (set_to("records", 0, "source_number", "123"), "records_wrong"),
            "未知没有说明": (null_without_why, "records_wrong"),
            "同一个编号": (set_to("records", 1, "id", lines[0]["id"]), "records_wrong"),
            "断口被抹平": (renumber, None), "坏图说成好图": (heal, None),
            "删掉缺口": (set_to("manifest", "gaps", described["gaps"][1:]), "gaps_wrong"),
            "多写缺口": (set_to("manifest", "gaps", described["gaps"] + described["gaps"][:1]), "gaps_wrong"),
            "数目不对": (set_to("manifest", "counts", {"message": 999}), "manifest_wrong"),
            "换了我的名字": (set_to("manifest", "originals", 0, "own_name", "阿宁"), None),
            "版本不认识": (set_to("manifest", "version", "0.2"), "version_unknown"),
            "不是这种格式": (set_to("manifest", "format", "别的"), "manifest_wrong"),
            "类型不对": (set_to("manifest", "chats", 5), "manifest_wrong"),
            "记录不是对象": (set_to("records", 0, 7), "records_wrong"),
            "少了必须有的字段": (lambda lines, described: described["originals"][0].pop("added_at"),
                         "manifest_wrong"),
        }
        for n, (name, (change, code)) in enumerate(cases.items()):
            with self.subTest(name):
                folder = self.path(f"改{n}")
                shutil.copytree(self.folder, folder)
                new_lines, new_described = copy.deepcopy(lines), copy.deepcopy(described)
                change(new_lines, new_described)
                save(folder, new_lines, new_described)
                first, second = check(folder), second_reader(folder)
                self.assertFalse(first["ok"], "第一个读取器没有发现")
                self.assertFalse(second["ok"], "第二个读取器没有发现")
                if code:
                    for result in (first, second):
                        self.assertIn(code, [p["code"] for p in result["problems"]])

    def test_unknown_additions_are_fine(self):
        self.samples()
        lines, described = records(self.folder), manifest(self.folder)
        lines[0]["x_note"] = "别的软件写的"
        lines.append({"kind": "contact", "id": "k1", "phone": None, "phone_why": "source_gave_none"})
        described["counts"]["contact"] = 1
        described["sources"].append({**described["sources"][0], "id": "s2", "app": "别的应用",
                                     "way_in": "official_export", "may_teach": "no"})
        described["x_part"] = [1, 2]
        with open(os.path.join(self.folder, "别的软件的东西.bin"), "wb") as f:
            f.write(b"x")
        with open(os.path.join(self.folder, ".DS_Store"), "wb") as f:
            f.write(b"x")
        save(self.folder, lines, described)
        os.remove(os.path.join(self.folder, ".DS_Store"))
        refresh_sums(self.folder)
        with open(os.path.join(self.folder, ".DS_Store"), "wb") as f:
            f.write(b"x")
        result = self.agree(self.folder)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["counts"], {"message": 233, "contact": 1})

    def test_a_picture_the_text_never_mentions_must_be_kept_too(self):
        text = f"·阿宁\n{shown_time(datetime.datetime(2026, 5, 1, 9, 0))}\n你好\n".encode("utf-8")
        self.give(make_zip([("聊天记录.txt", text, {}), (FOLDER + "没提到.png", picture(1, 2, 3), {})]),
                  new_chat="试")
        self.assertEqual(self.agree(self.folder)["media"], 1)
        lines, described = records(self.folder), manifest(self.folder)
        os.remove(os.path.join(self.folder, described["media"].pop()["path"]))
        save(self.folder, lines, described)
        for result in (check(self.folder), second_reader(self.folder)):
            self.assertEqual(result["problems"], [{"code": "manifest_wrong"}])

    def test_archive_from_an_app_the_readers_do_not_know(self):
        """读不懂它的原包，也要照样核对编号、出处和缺口。"""
        self.samples()
        lines, described = records(self.folder), manifest(self.folder)
        described["sources"][0].update(app="别的应用", way_in="official_export")

        last = [n for n, r in enumerate(lines) if r["chat"] == "c1"][-1]
        turn = next(n for n, r in enumerate(lines) if r["stretch"] == 2)
        shared = next(n for n, r in enumerate(lines) if len(r["seen_in"]) == 2)

        def drop(number):
            """少了一条，数目也跟着改，只剩序号对不上。"""
            def change(lines, described):
                del lines[number]
                described["counts"]["message"] -= 1
            return change

        def from_the_later_package(lines, described):
            spots = lines[shared]["seen_in"]
            spots.reverse()
            lines[shared]["id"] = f"{spots[0]['original'][:16]}-{spots[0]['index']:04d}"

        def also_in_the_other_chat(lines, described):
            other = next(o for o in described["originals"] if o["chats"] == ["c2"])
            lines[0]["seen_in"].append({"original": other["sha256"], "index": 1})

        def wrong_file(lines, described):
            next(r for r in lines if r["files"])["files"][0]["sha256"] = "0" * 64

        cases = {"原样": lambda *_: None, "少了中间一条": drop(98), "少了最后一条": drop(last),
                 "出处没按先后": from_the_later_package, "出处是别的聊天": also_in_the_other_chat,
                 "两段混在一起": lambda lines, _: lines.insert(turn, lines.pop(turn - 1)),
                  "没有这个文件": wrong_file,
                 "换了先后": lambda lines, _: lines.insert(3, lines.pop(4)),
                 "编号不按规则": lambda lines, _: lines[3].update(id="我编的"),
                 "没有这个原包": lambda lines, _: lines[3]["seen_in"][0].update(original="0" * 64),
                 "段号跳了": lambda lines, _: [r.update(stretch=r["stretch"] + 1) for r in lines]}
        for n, (name, change) in enumerate(cases.items()):
            with self.subTest(name):
                folder = self.path(f"别{n}")
                shutil.copytree(self.folder, folder)
                new_lines, new_described = copy.deepcopy(lines), copy.deepcopy(described)
                change(new_lines, new_described)
                save(folder, new_lines, new_described)
                for result in (check(folder), second_reader(folder)):
                    self.assertEqual(result["ok"], name == "原样", result["problems"])
                    if name != "原样":
                        self.assertIn("records_wrong", [p["code"] for p in result["problems"]])

    def test_random_single_changes(self):
        self.change_at_random(build_archive.build, 19)

    def test_random_single_changes_to_a_backup(self):
        self.change_at_random(backup.build, 20)

    def change_at_random(self, build, seed):
        """随便改一处、删一处或重复一处：两边要么都通过，要么都不通过。"""
        build(self.folder)
        chance = random.Random(seed)
        before = records(self.folder), manifest(self.folder)

        def places(value, path=()):
            inside = value.items() if isinstance(value, dict) else (
                enumerate(value) if isinstance(value, list) else ())
            for key, part in inside:
                yield path + (key,)
                yield from places(part, path + (key,))

        passed = 0
        for n in range(150):
            lines, described = copy.deepcopy(before)
            spot = chance.choice([lines, described, described])
            *path, last = chance.choice(list(places(spot)))
            for step in path:
                spot = spot[step]
            how = chance.choice(["改", "改", "删", "重复"])
            if how == "改":
                spot[last] = chance.choice([None, "", 0, 1, True, "x", [], {}, "unknown", "message", "c2"])
            elif how == "重复" and isinstance(spot, list):
                spot.insert(last, copy.deepcopy(spot[last]))
            else:
                del spot[last]
            save(self.folder, lines, described)
            first, second = check(self.folder), second_reader(self.folder)
            with self.subTest(n=n, how=how, path=path, last=last):
                self.assertEqual(first["ok"], second["ok"], (first["problems"], second["problems"]))
                if first["ok"]:
                    self.assertEqual(first, second)
                    passed += 1
                else:
                    self.assertTrue({p["code"] for p in first["problems"]}
                                    & {p["code"] for p in second["problems"]},
                                    (first["problems"], second["problems"]))
        self.assertGreater(passed, 3)  # 有些改动本来就无害，比如聊天的标题

    def test_a_made_up_backup_fits_without_losing_a_cell(self):
        """从恢复出来的归档里，把编造的表一格一格还原出来。"""
        backup.build(self.folder)
        restore(self.folder, self.path("恢复"))
        result = self.agree(self.path("恢复"))
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual({(g["what"], g["why"]) for g in result["gaps"]}, {
            ("order", "clocks_differ"), ("messages", "no_shared_messages"),
            ("file", "not_in_package"), ("fields", "not_understood")})
        described, lines = manifest(self.path("恢复")), records(self.path("恢复"))
        account = {c["id"]: c["account"] for c in described["chats"]}
        tables, differs = 0, 0
        for original in described["originals"]:
            if original["name"] != "messages.sqlite":
                continue
            link = sqlite3.connect(os.path.join(self.path("恢复"), original["path"]))
            rows = link.execute(f"SELECT {backup.COLUMNS} FROM messages ORDER BY rowid").fetchall()
            link.close()
            rebuilt = {}
            for record in lines:
                for spot in record["seen_in"]:
                    if spot["original"] != original["sha256"]:
                        continue
                    row, left = rows[spot["index"] - 1], record.get("unread", {})
                    body = record["text"]
                    if spot.get("differs"):  # 归档只说不一样，内容在原件里
                        self.assertNotEqual(row[5], body)
                        body, differs = row[5], differs + 1
                    exact = datetime.datetime.strptime(record["time"]["utc"], "%Y-%m-%dT%H:%M:%S%z")
                    kind = {"text": 1, "image": 3}.get(record["type"], left.get("kind"))
                    blob = left.get("extra_b")
                    rebuilt[spot["index"]] = (
                        account[record["chat"]], int(record["source_number"]),
                        int(exact.timestamp()), record["from"]["account"], kind, body,
                        int(left["extra_a"]) if "extra_a" in left else None,
                        base64.b64decode(blob["base64"]) if blob else None)
            self.assertEqual([rebuilt[n] for n in sorted(rebuilt)], rows)
            tables += 1
        self.assertEqual((tables, differs), (2, 1))
        numbers = [r["source_number"] for r in lines if r["source_number"]]
        self.assertEqual(len(numbers), len(set(numbers)))  # 第二次备份里的旧消息没有再存一份
        self.assertEqual(len(numbers), len(backup.story()))
        self.assertTrue(any(r["from"]["name"] is None for r in lines))
        self.assertEqual({o["system"] for o in described["originals"]}, {None, "iOS 26.0", "iOS 26.1"})

    def test_mistakes_in_a_backup_are_found(self):
        backup.build(self.folder)
        lines, described = records(self.folder), manifest(self.folder)
        numbered = [n for n, r in enumerate(lines) if r["source_number"]]
        shared = [n for n in numbered if len(lines[n]["seen_in"]) == 2]
        column = next(g for g in described["gaps"] if g["what"] == "fields")

        def unlink(lines, _):
            """两次备份说成一段，却没有一条共同的消息。"""
            for r in lines:
                if r["chat"] == "c3":
                    r["stretch"] = 1

        def two_clocks(lines, _):
            lines[0]["time"].update(value="2026-09-01T09:00", utc=None, utc_why="cannot_tell")

        def split(lines, _):
            """把同一个原件里前后相接的消息拆成两段。"""
            for r in [r for r in lines if r["chat"] == "c2"][10:]:
                r["stretch"] = 2

        def later_stretch_first(lines, _):
            old = [r for r in lines if r["chat"] == "c3"]
            for r in old:
                r["stretch"] = 3 - r["stretch"]
            lines[-len(old):] = sorted(old, key=lambda r: r["stretch"])

        def empty_chat_list(_, described):
            described["originals"][-1]["chats"] = ["c1", "c2"]

        cases = {
            "同一个编号两次": (lambda lines, _: lines[numbered[1]].update(
                source_number=lines[numbered[0]]["source_number"]), "records_wrong"),
            "编号写成数字": (lambda lines, _: lines[numbered[0]].update(source_number=77), "records_wrong"),
            "没连上却说成一段": (unlink, "records_wrong"), "一段里两种钟": (two_clocks, "records_wrong"),
            "differs 写成数字": (lambda lines, _: lines[shared[0]]["seen_in"][1].update(differs=1),
                             "records_wrong"),
            "拆成两段": (split, "records_wrong"), "两段前后颠倒": (later_stretch_first, "records_wrong"),
            "序号重复": (lambda lines, _: lines[shared[3]]["seen_in"][1].update(
                index=lines[shared[4]]["seen_in"][1]["index"]), "records_wrong"),
            "原件里没有这个聊天": (empty_chat_list, "records_wrong"),
            "太大的数字": (lambda lines, _: lines[numbered[0]]["unread"].update(extra_a=2 ** 60),
                      "records_wrong"),
            "少报一栏": (lambda _, described: described["gaps"].remove(column), "gaps_wrong"),
            "栏目的条数不对": (lambda _, described: described["gaps"][
                described["gaps"].index(column)].update(count=99), "gaps_wrong"),
            "读不懂的栏目不是对象": (lambda lines, _: lines[numbered[0]].update(unread=[1]), "records_wrong"),
            "转发包有两个聊天": (lambda _, described: described["originals"][0].update(chats=["c1", "c2"]),
                         "manifest_wrong"),
            "条数是负数": (lambda _, described: described["originals"][1].update(records=-1),
                      "manifest_wrong"),
            "聊天没有账号也没说明": (lambda _, described: described["chats"][0].pop("account"),
                           "manifest_wrong"),
        }
        for n, (name, (change, code)) in enumerate(cases.items()):
            with self.subTest(name):
                folder = self.path(f"错{n}")
                shutil.copytree(self.folder, folder)
                new_lines, new_described = copy.deepcopy(lines), copy.deepcopy(described)
                change(new_lines, new_described)
                save(folder, new_lines, new_described)
                for result in (check(folder), second_reader(folder)):
                    self.assertIn(code, [p["code"] for p in result["problems"]])

    def test_the_exact_time_decides_when_both_are_there(self):
        """钟上的几点会因为换时区往回跳，有准确时刻就不该算时间倒退。"""
        backup.build(self.folder)
        lines = records(self.folder)
        for n, r in enumerate(r for r in lines if r["chat"] == "c2"):
            r["time"]["value"] = f"2026-09-{28 - n % 20:02d}T10:00"
            del r["time"]["value_why"]
        save(self.folder, lines)
        result = self.agree(self.folder)
        self.assertTrue(result["ok"], result["problems"])
        self.assertNotIn("time_goes_back", [g["why"] for g in result["gaps"]])

    def test_the_same_number_written_another_way(self):
        backup.build(self.folder)
        lines, described = records(self.folder), manifest(self.folder)
        described["originals"][2]["records"] *= 1.0
        described["counts"].update(message=described["counts"]["message"] * 1.0, post=0)
        lines[0]["stretch"] = lines[0]["seen_in"][0]["index"] = 1.0
        save(self.folder, lines, described)
        result = self.agree(self.folder)
        self.assertTrue(result["ok"], result["problems"])

    def test_a_package_can_join_an_archive_that_holds_a_backup(self):
        backup.build(self.folder)
        before = read_lines(self.folder)
        text = f"·老周\n{shown_time(datetime.datetime(2026, 5, 1, 9, 0))}\n你好\n".encode("utf-8")
        data = make_zip([("聊天记录.txt", text, {})])
        with self.assertRaises(Refused):  # 0.1 还不会把转发包接进备份里的聊天
            self.give(data, chat="c3")
        self.assertEqual(read_lines(self.folder), before)
        self.give(data, new_chat="另一个聊天")
        self.assertTrue(self.agree(self.folder)["ok"])
        self.assertEqual(read_lines(self.folder)[:-1], before)

    def test_random_archives(self):
        """随机的聊天、重叠、跳选、缺图、坏图、换了链接的视频号、倒退的时间，两边都要一致。"""
        chance = random.Random(1219)
        reasons = set()
        for n in range(60):
            folder, moment, story = self.path(f"随机{n}"), datetime.datetime(2026, 5, 1, 9, 0), []
            for i in range(25):
                story.append((chance.choice([ME, "阿宁", "小贝"]), moment, chance.choice(
                    ["好", "嗯", "两行\n\n话", "[语音] 3\"", "[图片]", "图", "图", "视", "视", "", "空行在后\n\n",
                     "[微笑]你好", "[微笑] 你好", "[链接]没有空格", "·小贝\n没有时间", "\n空行在前", "[链接] 标题 <https://example.com>"]), i))
                moment += datetime.timedelta(minutes=chance.choice([0, 0, 1, 3]))
            for p in range(chance.randint(1, 4)):
                start = chance.randrange(20)
                chosen = [m for m in story[start:start + chance.randint(1, 12)] if chance.random() < 0.95]
                if not chosen:
                    continue
                if chance.random() < 0.1:
                    chosen = chosen[::-1]
                blocks, entries = [], []
                marked = {"flags": chance.choice([0, 0x800])}  # iOS 不打 UTF-8 的标志，Mac 打
                for sender, when, text, i in chosen:
                    if text == "视":
                        text = f"[视频号] {chance.choice('云云云山')} https://weixin.qq.com/sph/{p}a{i}"
                    if text == "图":
                        name = f"微信图片_{p}_{i}.png"
                        text = f"[图片] {name}"
                        state = chance.random()
                        if state > 0.15:
                            entries.append((FOLDER + name, picture(i, i, i), {"damage": state < 0.3, **marked}))
                    blocks.append(f"·{sender}\n{shown_time(when)}\n{text}\n")
                undated = len(chosen) == 1 and chance.random() < 0.5
                if undated:
                    blocks = [f"·{chosen[0][0]}\n只有一条\n"]
                data = make_zip([("聊天记录.txt", "\n".join(blocks).encode("utf-8"), marked)] + entries)
                chat = {"chat": "c1"} if os.path.exists(folder) else {"new_chat": "随机"}
                self.give(data, folder=folder, own_name=chance.choice([ME, None, "阿宁"]), **chat)
            if os.path.exists(folder):
                result = self.agree(folder)
                self.assertTrue(result["ok"], result["problems"])
                reasons |= {g["why"] for g in result["gaps"]}
        self.assertEqual(reasons, {"no_shared_messages", "overlap_unclear", "no_time",
                                   "time_goes_back", "not_in_package", "damaged_in_package"})


if __name__ == "__main__":
    unittest.main()
