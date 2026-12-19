"""第一套工具的测试。运行：python3 -m unittest discover tests"""
import datetime
import itertools
import json
import os
import random
import shutil
import tempfile
import unittest
import zipfile
from unittest import mock

import helpers
from helpers import PACKAGES, REFUSED, expected, manifest, records, save, snapshot

import build_archive
import make_samples
from make_samples import FOLDER, ME, hiking_group, keys, make_zip, package, picture, studio_chat
from social_archive import archive
from social_archive.archive import check, import_package, restore, set_teach
from social_archive.package import LIMITS, Refused, kind_of, parse_text

HELLO = "·阿宁\n2026年5月1日 09:03\n早\n".encode("utf-8")


class Case(unittest.TestCase):
    def setUp(self):
        self.place = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.place)
        self.folder = os.path.join(self.place, "归档")

    def path(self, name):
        return os.path.join(self.place, name)

    def put(self, data, name="包.zip"):
        with open(self.path(name), "wb") as f:
            f.write(data)
        return self.path(name)

    def give(self, data, **how):
        """把一段字节当成包导入。"""
        if "chat" not in how:
            how.setdefault("new_chat", "虚构聊天")
        how.setdefault("own_name", ME)
        return import_package(self.put(data), how.pop("folder", self.folder), **how)

    def ok(self, folder=None):
        result = check(folder or self.folder)
        self.assertTrue(result["ok"], result["problems"])
        return result

    def gaps(self):
        return [(g["what"], g["why"]) for g in manifest(self.folder)["gaps"]]


class Samples(Case):
    """导入全部样本，和剧本逐条比。"""

    def setUp(self):
        super().setUp()
        self.chats = build_archive.build(self.folder)
        self.answer = expected()
        self.keys_of = {}
        for item, original in zip(self.answer["imports"], manifest(self.folder)["originals"]):
            self.assertEqual(original["name"], item["package"])
            for index, key in enumerate(item["messages"], 1):
                self.keys_of[original["sha256"], index] = key

    def key(self, record):
        """一条记录对应剧本里的哪一条。它的每个出处都必须指向同一条。"""
        found = {self.keys_of[s["original"], s["index"]] for s in record["seen_in"]}
        self.assertEqual(len(found), 1, "两条不同的消息被当成了一条")
        return found.pop()

    def test_every_message_matches_the_script(self):
        for title, stretches in self.answer["stretches"].items():
            mine = [r for r in records(self.folder) if r["chat"] == self.chats[title]]
            found = [[self.key(r) for r in group] for _, group in
                     itertools.groupby(mine, key=lambda r: r["stretch"])]
            self.assertEqual(found, stretches)
        for record in records(self.folder):
            truth = self.answer["truth"][self.key(record)]
            self.assertEqual(record["from"]["name"], truth["from"])
            self.assertEqual(record["time"]["value"], truth["time"])
            self.assertEqual(record["source_number_why"], "source_gave_none")
            if truth["text"] is None:
                self.assertEqual(record["type"], "image")
            else:
                self.assertEqual(record["text"], truth["text"])
            if self.key(record) == "G21":  # 使用者说的名字不在这个包里，仍是确定的“不是我”
                self.assertIs(record["own"], False)
            self.assertEqual(record["own"], truth["own"])

    def test_gaps_match_the_script(self):
        ids = {r["id"]: self.key(r) for r in records(self.folder)}
        found = [{"what": g["what"], "why": g["why"], "from": ids[g["from"]], "to": ids[g["to"]]}
                 for g in manifest(self.folder)["gaps"]]
        self.assertCountEqual(found, self.answer["gaps"])
        self.assertEqual(len(self.ok()["gaps"]), len(self.answer["gaps"]))

    def test_originals_are_kept_byte_for_byte(self):
        for original in manifest(self.folder)["originals"]:
            with open(os.path.join(self.folder, original["path"]), "rb") as kept, \
                    open(os.path.join(PACKAGES, original["name"]), "rb") as given:
                self.assertEqual(kept.read(), given.read())

    def test_same_packages_again_add_nothing(self):
        before = snapshot(self.folder)
        build_archive.build(self.folder)
        for item in self.answer["imports"]:  # 换个说法、换个文件名也一样
            shutil.copy(os.path.join(PACKAGES, item["package"]), self.path("改了名.zip"))
            done = import_package(self.path("改了名.zip"), self.folder, new_chat="别的标题")
            self.assertEqual((done["already"], done["added"]), (True, 0))
        self.assertEqual(snapshot(self.folder), before)

    def test_bad_samples_are_refused_and_change_nothing(self):
        before = snapshot(self.place)
        self.assertEqual(self.answer["refused"], sorted(os.listdir(REFUSED)))
        for name in self.answer["refused"]:
            with self.assertRaises(Refused, msg=name):
                import_package(os.path.join(REFUSED, name), self.folder, chat="c1")
        self.assertEqual(snapshot(self.place), before)

    def test_generator_still_makes_these_packages(self):
        """各机器的压缩结果可能不同，所以比里面的内容。"""
        place = self.path("样本")
        os.makedirs(place)
        with mock.patch.object(make_samples, "HERE", place):
            make_samples.main()
        with open(os.path.join(place, "expected.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), self.answer)
        self.assertEqual(sorted(os.listdir(os.path.join(place, "packages"))),
                         sorted(os.listdir(PACKAGES)))
        for name in os.listdir(PACKAGES):
            with zipfile.ZipFile(os.path.join(PACKAGES, name)) as kept, \
                    zipfile.ZipFile(os.path.join(place, "packages", name)) as made:
                self.assertEqual([(i.filename, i.CRC, i.file_size) for i in kept.infolist()],
                                 [(i.filename, i.CRC, i.file_size) for i in made.infolist()])

    def test_sample_archive_in_the_repository_is_current(self):
        kept = os.path.join(helpers.ROOT, "samples", "archive")
        self.assertEqual(snapshot(kept), snapshot(self.folder))


class Joining(Case):
    def setUp(self):
        super().setUp()
        self.story = studio_chat()

    def add(self, first, last, stamp, **how):
        return self.give(package(self.story, keys("T", first, last), stamp), **how)

    def contents(self, folder):
        return [(r["stretch"], r["from"], r["own"], r["time"], r["type"],
                 r["text"] if r["type"] == "text" else None, [f.get("sha256") for f in r["files"]],
                 sorted((s["original"], s["index"]) for s in r["seen_in"])) for r in records(folder)]

    def test_order_of_import_does_not_matter(self):
        parts = [package(self.story, keys("T", a, b), s) for a, b, s in
                 [(1, 100, "20260503_214512"), (96, 170, "20260504_081020"),
                  (201, 240, "20260510_200733"), (90, 110, "20260511_120001")]]
        results = []
        for n, order in enumerate(itertools.permutations(parts)):
            folder = self.path(f"归档{n}")
            for i, part in enumerate(order):
                self.give(part, folder=folder, **({"chat": "c1"} if i else {}))
            results.append(self.contents(folder))
        self.assertEqual(len(results[0]), 210)
        for result in results[1:]:
            self.assertEqual(result, results[0])

    def test_a_later_package_closes_the_gap_and_keeps_old_ids(self):
        self.add(1, 100, "20260503_214512")
        self.add(130, 200, "20260504_081020", chat="c1")
        self.assertIn(("messages", "no_shared_messages"), self.gaps())
        old = {r["id"] for r in records(self.folder)}
        self.add(95, 135, "20260505_081020", chat="c1")
        self.assertNotIn(("messages", "no_shared_messages"), self.gaps())
        self.assertEqual({r["stretch"] for r in records(self.folder)}, {1})
        self.assertEqual(len(records(self.folder)), 200)
        self.assertLessEqual(old, {r["id"] for r in records(self.folder)})

    def test_another_package_can_supply_a_missing_picture(self):
        self.add(110, 130, "20260504_081020")
        self.assertEqual(self.gaps(), [("file", "not_in_package")])
        kind, label, _ = self.story["T120"]["file"]
        self.story["T120"]["file"] = (kind, label, picture(1, 2, 3))
        self.add(115, 135, "20260506_081020", chat="c1")
        self.assertEqual(self.gaps(), [])
        self.assertEqual(len(records(self.folder)), 26)

    def test_a_missing_picture_does_not_count_as_equal(self):
        """叠住三条，其中一条缺图：只有两条完全相同，不够。"""
        self.add(110, 121, "20260504_081020")
        self.add(119, 130, "20260506_081020", chat="c1")
        self.assertEqual(len(records(self.folder)), 24)
        self.assertIn(("order", "overlap_unclear"), self.gaps())

    def test_a_channel_gets_a_new_link_every_time(self):
        """微信每次转出，都给同一条视频号换一个新链接。接得上，但这一条不能当作证据。"""
        link = "https://weixin.qq.com/sph/"
        for n, (shown, again, shared, rows) in enumerate([
                (f"[视频号] 山顶的云 {link}AbCd12", f"[视频号] 山顶的云 {link}xYz987", 4, 6),
                (f"[视频号] 山顶的云 {link}AbCd12", f"[视频号] 山顶的云 {link}xYz987", 3, 9),  # 只有两条完全相同
                (f"[视频号] 山顶的云 {link}AbCd12", f"[视频号] 山脚的云 {link}xYz987", 4, 10),
                (f"[视频号] 山顶的云 {link}AbCd12", "[视频号] 山顶的云", 4, 10),
                (f"[视频号] 山顶的云 {link}AbCd12 完", f"[视频号] 山顶的云 {link}xYz987 完", 4, 10),
                ("[视频号] 山顶的云 https://example.com/1", "[视频号] 山顶的云 https://example.com/2", 4, 10),
                (f"[链接] 山顶的云 {link}AbCd12", f"[链接] 山顶的云 {link}xYz987", 4, 10)]):
            with self.subTest(again=again, shared=shared):
                noon = datetime.datetime(2026, 5, 1, 12, 0)
                story = {f"T{i}": {"from": "阿宁", "time": noon + datetime.timedelta(minutes=i),
                                   "text": t, "file": None}
                         for i, t in enumerate(["在吗", "看这个", shown, "好看", "哈哈", "收工"], 1)}
                first = 6 - shared
                folder = self.path(f"归档{n}")
                self.give(package(story, keys("T", 1, 5), "20260503_214512"), folder=folder)
                story["T3"]["text"] = again
                self.give(package(story, keys("T", first, 6), "20260504_081020"), folder=folder, chat="c1")
                kept = records(folder)
                self.assertEqual(len(kept), rows)
                self.assertEqual([r["text"] for r in kept if r["seen_in"][0]["index"] == 3][0], shown)
                self.assertEqual(helpers.second_reader(folder), self.ok(folder))

    def test_a_damaged_picture_still_counts_for_the_minutes(self):
        """三条完全相同的都在同一分钟，另一分钟只有一张坏图：坏图的时间也对得上，所以接。"""
        noon = datetime.datetime(2026, 5, 1, 12, 0)
        for n, (minute, rows) in enumerate([(1, 6), (0, 10)]):
            story = {f"T{i}": {"from": "阿宁", "time": noon, "text": t, "file": None}
                     for i, t in enumerate(["在吗", "好", "嗯", "哈哈", "", "收工"], 1)}
            story["T1"]["time"] = noon - datetime.timedelta(minutes=5)
            story["T5"].update(time=noon + datetime.timedelta(minutes=minute),
                               file=("image", None, picture(1, 2, 3)))
            story["T6"]["time"] = noon + datetime.timedelta(minutes=5)
            folder = self.path(f"归档{n}")
            self.give(package(story, keys("T", 1, 5), "20260503_214512", damaged=("T5",)), folder=folder)
            self.give(package(story, keys("T", 2, 6), "20260504_081020"), folder=folder, chat="c1")
            self.assertEqual(len(records(folder)), rows)
            self.assertEqual(helpers.second_reader(folder), self.ok(folder))

    def test_two_equal_messages_in_one_minute_stay_two(self):
        self.add(1, 100, "20260503_214512")
        self.add(96, 170, "20260504_081020", chat="c1")
        twice = [r for r in records(self.folder) if r["seen_in"][0]["index"] in (99, 100)
                 and r["seen_in"][0]["original"] == manifest(self.folder)["originals"][0]["sha256"]]
        self.assertEqual([r["text"] for r in twice], ["好", "好"])
        self.assertEqual(twice[0]["time"], twice[1]["time"])

    def test_equal_messages_within_one_minute_are_not_proof(self):
        """前一包的最后三条和后一包的头三条一样，又都在同一分钟：也许真的说了两遍。"""
        noon = datetime.datetime(2026, 5, 1, 12, 0)
        for n, three in enumerate((["好", "好", "好"], ["好", "嗯", "哈哈"])):
            texts = ["在吗"] + three + three + ["收工"]
            story = {f"T{i}": {"from": "阿宁", "time": noon, "text": t, "file": None}
                     for i, t in enumerate(texts, 1)}
            story["T1"]["time"] = noon - datetime.timedelta(minutes=5)
            story["T8"]["time"] = noon + datetime.timedelta(minutes=5)
            folder = self.path(f"归档{n}")
            self.give(package(story, keys("T", 1, 4), "20260503_214512"), folder=folder)
            self.give(package(story, keys("T", 5, 8), "20260504_081020"), folder=folder, chat="c1")
            self.assertEqual(len(records(folder)), 8)
            self.assertEqual([g["why"] for g in manifest(folder)["gaps"]], ["overlap_unclear"])

    def test_random_chats_never_lose_a_message(self):
        """很多重复的短句和视频号，随便切成几包。接上的必须是真的同一条，没接上的必须都还在。"""
        chance = random.Random(20261219)
        joined = apart = 0
        for _ in range(1500):
            moment, story = datetime.datetime(2026, 5, 1, 9, 0), []
            for n in range(30):
                kind, text = chance.choice([("text", "好"), ("text", "嗯"), ("text", "哈哈"), ("channel", "云")])
                story.append({"name": chance.choice("甲乙"), "text": text,
                              "time": moment.strftime("%Y-%m-%dT%H:%M"), "raw_time": "虚构",
                              "type": kind, "files": []})
                moment += datetime.timedelta(minutes=chance.choice([0, 0, 0, 1, 2]))
            packages, truth = [], []
            for p in range(chance.randint(2, 5)):
                start = chance.randrange(28)
                chosen = list(range(start, min(30, start + chance.randint(2, 14))))
                truth.append(chosen)
                packages.append({"sha256": f"{p:064x}", "own_name": None,
                                 "messages": [story[i] if story[i]["type"] == "text" else
                                              {**story[i], "text": f"[视频号] 云 https://weixin.qq.com/sph/{p}a{i}"}
                                              for i in chosen]})
            made = archive.make_records("c1", packages)
            kept = []
            for record in made:
                real = {truth[int(s["original"], 16)][s["index"] - 1] for s in record["seen_in"]}
                self.assertEqual(len(real), 1, "两条不同的消息被当成了一条")
                kept.append((record["stretch"], real.pop()))
            self.assertEqual({n for _, n in kept}, {n for chosen in truth for n in chosen})
            for _, group in itertools.groupby(kept, key=lambda x: x[0]):
                numbers = [n for _, n in group]
                self.assertEqual(numbers, list(range(numbers[0], numbers[0] + len(numbers))))
            joined += any(len(r["seen_in"]) > 1 for r in made)
            apart += any(g["why"] == "overlap_unclear" for g in archive.find_gaps(made))
        self.assertGreater(joined, 300)  # 两种情形都真的测到了
        self.assertGreater(apart, 300)


class People(Case):
    def test_same_nickname_never_joins_people_or_chats(self):
        story = studio_chat()
        self.give(package(story, keys("T", 1, 30), "20260503_214512"), new_chat="阿宁")
        self.give(package(story, keys("T", 1, 31), "20260504_081020"), new_chat="阿宁")
        self.assertEqual([c["id"] for c in manifest(self.folder)["chats"]], ["c1", "c2"])
        self.assertEqual(len(records(self.folder)), 61)
        for record in records(self.folder):
            self.assertEqual(record["from"], {"name": record["from"]["name"], "account": None,
                                              "account_why": "source_gave_none"})
            self.assertEqual(len(record["seen_in"]), 1)

    def test_own_words_stay_unknown_unless_the_person_says(self):
        story = studio_chat()
        self.give(package(story, keys("T", 1, 30), "20260503_214512"), own_name=None)
        self.assertEqual({(r["own"], r["own_why"]) for r in records(self.folder)},
                         {(None, "person_did_not_say")})
        self.give(package(story, keys("T", 20, 50), "20260504_081020"), chat="c1")
        known = [r for r in records(self.folder) if r["own"] is not None]
        self.assertEqual(len(known), 31)
        self.ok()

    def test_pasted_chat_with_my_name_is_not_taken_as_my_words(self):
        text = ("·阿宁\n2026年5月2日 10:00\n你看她去年说的：\n\n"
                f"·{ME}\n2025年1月1日 08:00\n我再也不画画了\n\n·{ME}\n2026年5月2日 10:01\n那是气话\n")
        self.give(make_zip([("聊天记录.txt", text.encode("utf-8"), {})]))
        self.assertEqual({(r["own"], r["own_why"]) for r in records(self.folder)},
                         {(None, "cannot_tell")})
        self.assertEqual(self.gaps(), [("order", "time_goes_back")])
        self.ok()

    def test_teaching_a_model_is_off_until_decided(self):
        self.give(package(studio_chat(), keys("T", 1, 5), "20260503_214512"))
        self.assertEqual(manifest(self.folder)["sources"][0]["may_teach"], "unknown")
        with self.assertRaises(Refused):
            set_teach(self.folder, "s1", "own_words", None)
        set_teach(self.folder, "s1", "own_words", "我自己决定，只用我写的")
        source = manifest(self.folder)["sources"][0]
        self.assertEqual((source["may_teach"], source["may_teach_why"]),
                         ("own_words", "我自己决定，只用我写的"))
        self.ok()


class Unsafe(Case):
    """不可信的 ZIP。"""

    def refuse(self, data, limits=LIMITS):
        path = self.put(data)
        before = snapshot(self.place)
        with self.assertRaises(Refused):
            import_package(path, self.folder, new_chat="虚构", limits=limits)
        self.assertEqual(snapshot(self.place), before)
        self.assertFalse(os.path.exists(self.folder))

    def with_member(self, name, data=b"x", **options):
        return make_zip([("聊天记录.txt", HELLO, {}), (name, data, options)])

    def test_names_that_point_outside(self):
        for name in ("../a", "/a", "a/../../b", "a\\b", "C:/a", "a//b", "./a", "a\nb", "a\x00b", "/"):
            with self.subTest(name=name):
                self.refuse(self.with_member(name))

    def test_odd_members(self):
        self.refuse(self.with_member("link", b"/etc/passwd", mode=0o120777))
        self.refuse(self.with_member("locked", flags=1))
        self.refuse(self.with_member("聊天记录.TXT"))
        self.refuse(self.with_member("聊天.txt".encode("gbk")))
        self.refuse(make_zip([("聊天记录.txt", HELLO, {}), ("甲/a.png", b"1", {}), ("乙/a.png", b"2", {})]))

    def test_name_marked_differently_in_two_places(self):
        """目录里没打 UTF-8 标志，文件头里却打了，名字又不是 UTF-8。"""
        data = bytearray(make_zip([("聊天记录.txt", HELLO, {})]))
        data[7] |= 0x08
        data[30] = 0xB0
        self.refuse(bytes(data))

    def test_sizes(self):
        big = self.with_member("big.bin", bytes(300_000))
        self.assertLess(len(big), 2000)
        self.refuse(big, {**LIMITS, "unpacked_bytes": 200_000})
        self.refuse(make_zip([("聊天记录.txt", HELLO * 100, {})]), {**LIMITS, "text_bytes": 1000})
        self.refuse(self.with_member("a"), {**LIMITS, "members": 1})
        self.refuse(self.with_member("a"), {**LIMITS, "zip_bytes": 50})

    def test_a_member_bigger_than_it_claims_is_damage(self):
        name = "微信图片_1.png"
        text = f"·阿宁\n2026年5月1日 09:03\n[图片] {name}\n".encode("utf-8")
        self.give(make_zip([("聊天记录.txt", text, {}),
                            (FOLDER + name, bytes(5_000_000), {"claimed_size": 10})]))
        self.assertEqual(self.gaps(), [("file", "damaged_in_package")])
        self.assertEqual(manifest(self.folder)["media"], [])

    def test_text_that_cannot_be_read(self):
        self.refuse(b"")
        self.refuse(b"not a zip")
        self.refuse(make_zip([]))
        self.refuse(make_zip([("聊天记录.txt", HELLO * 50, {"damage": True})]))
        self.refuse(make_zip([("聊天记录.txt", "·阿宁\n2026年5月1日 09:03\n早\n".encode("gbk"), {})]))
        self.refuse(make_zip([("聊天记录.txt", "随便写的".encode("utf-8"), {})]))
        self.refuse(make_zip([("聊天记录.txt", "·甲\n2026年13月40日 09:03\n早\n".encode("utf-8"), {})]))

    def test_body_is_kept_as_written(self):
        body = ("第一行\n\n第三行 \u2028 还有\t制表符\n·不是名字\n2026年5月1日 没有时刻\n"
                "·前面没有空行\n2026年5月1日 09:05\n所以还是正文")
        text = f"\ufeff·阿宁\n2026年5月1日 09:03\n{body}\n\n·{ME}\n2026年5月1日 09:04\n\n"
        self.give(make_zip([("聊天记录.txt", text.encode("utf-8"), {})]))
        self.assertEqual([r["text"] for r in records(self.folder)], [body, ""])
        self.ok()


class Parsing(unittest.TestCase):
    def test_empty_bodies_and_blank_lines(self):
        head = "2026年5月1日 09:03"
        for text, bodies in {
            f"·甲\n{head}\n\n\n·乙\n{head}\n\n": ["", ""],
            f"·甲\n{head}\n\n·乙\n{head}\n": ["", ""],
            f"·甲\n{head}\n\n\n\n·\n{head}\n好": ["\n", "好"],
            f"·甲\n{head}\n一\n\n\n\n·乙\n{head}\n二\n\n": ["一\n\n", "二\n"],
            f"·甲\r\n{head}\r\n一\r\n二\r\n": ["一\n二"],
            f"·甲\n没有时间\n\n·乙\n{head}\n好\n": [f"没有时间\n\n·乙\n{head}\n好"],
        }.items():
            with self.subTest(text):
                self.assertEqual([m[3] for m in parse_text(text)], bodies)

    def test_kinds(self):
        for body, kind in {
            "[图片] a.png": "image", "[视频] a b.mp4": "video", "[文件] a": "file", "[图片]": "image",
            "[图片] a\n还有": "text", "[链接]无空格": "link", "[视频号] 云\n两行": "channel",
            "[语音] 12\"": "unsure", "[微笑]": "unsure", "[微笑]你好": "text", "[" + "长" * 21 + "]": "text",
            "": "text", "[图片]a": "text",
        }.items():
            with self.subTest(body):
                self.assertEqual(kind_of(body)[0], kind)


class Keeping(Case):
    """写入、核对、恢复。"""

    def setUp(self):
        super().setUp()
        self.story = studio_chat()
        self.give(package(self.story, keys("T", 1, 60), "20260503_214512"))

    def second(self):
        return self.give(package(self.story, keys("T", 50, 120), "20260504_081020"), chat="c1")

    def test_unknown_fields_and_kinds_survive(self):
        lines, described = records(self.folder), manifest(self.folder)
        lines[3]["x_note"] = "别的软件写的"
        lines.append({"kind": "post", "id": "p1", "text": "虚构的朋友圈"})
        described["counts"] = {"message": 60, "post": 1}
        described["x_tool"] = {"a": 1}
        save(self.folder, lines, described)
        self.ok()
        self.second()
        after = records(self.folder)
        self.assertEqual(after[3]["x_note"], "别的软件写的")
        self.assertEqual(after[-1], lines[-1])
        self.assertEqual(manifest(self.folder)["x_tool"], {"a": 1})
        self.assertEqual(self.ok()["counts"], {"message": 120, "post": 1})

    def test_stopping_halfway_never_breaks_the_archive(self):
        before = snapshot(self.folder)
        for point in ("load", "make_records", "write"):
            with mock.patch.object(archive, point, side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.second()
            self.assertEqual(snapshot(self.folder), before, point)
        # 断电：来不及清理，只写了一部分
        os.makedirs(os.path.join(self.folder, ".incoming", "media"))
        with open(os.path.join(self.folder, ".incoming", "records.jsonl"), "w") as f:
            f.write("half")
        self.ok()
        self.second()
        self.assertEqual(self.ok()["counts"], {"message": 120})

    def test_stopping_while_moving_in_is_finished_next_time(self):
        whole = self.path("对照")
        shutil.copytree(self.folder, whole)
        path = self.put(package(self.story, keys("T", 50, 120), "20260504_081020"))
        when = {"chat": "c1", "own_name": ME, "now": "2026-12-19T00:00:00Z"}
        import_package(path, whole, **when)
        real, steps = os.replace, len(snapshot(whole)) - len(snapshot(self.folder)) + 3
        for stop in range(steps):
            folder = self.path(f"停在{stop}")
            shutil.copytree(self.folder, folder)
            moved = []

            def stopping(source, target):
                if os.path.dirname(source).startswith(os.path.join(folder, ".incoming")) \
                        and os.path.exists(os.path.join(folder, ".incoming", "READY")):
                    if len(moved) == stop:
                        raise KeyboardInterrupt
                    moved.append(target)
                real(source, target)
            with mock.patch.object(os, "replace", stopping):
                with self.assertRaises(KeyboardInterrupt):
                    import_package(path, folder, **when)
            self.assertTrue(import_package(path, folder, **when)["already"])
            self.assertEqual(snapshot(folder), snapshot(whole))

    def test_restore_is_identical_and_can_go_on(self):
        goal = self.path("新电脑/归档")
        self.assertEqual(restore(self.folder, goal), self.ok())
        self.assertEqual(snapshot(goal), snapshot(self.folder))
        done = self.give(package(self.story, keys("T", 50, 120), "20260504_081020"),
                         folder=goal, chat="c1")
        self.assertEqual(done["added"], 60)
        self.ok(goal)

    def test_restore_into_a_folder_that_exists_but_is_empty(self):
        os.makedirs(self.path("空的"))
        restore(self.folder, self.path("空的"))
        self.assertEqual(snapshot(self.path("空的")), snapshot(self.folder))

    def test_restore_only_into_an_empty_place(self):
        os.makedirs(self.path("有东西"))
        with open(self.path("有东西/别动我.txt"), "w") as f:
            f.write("别动我")
        before = snapshot(self.place)
        for goal in ("有东西", "归档", "归档/里面", "有东西/别动我.txt"):
            with self.assertRaises(Refused, msg=goal):
                restore(self.folder, self.path(goal))
        self.assertEqual(snapshot(self.place), before)

    def test_damaged_archive_is_not_restored_or_added_to(self):
        media = manifest(self.folder)["media"][0]["path"]
        with open(os.path.join(self.folder, media), "r+b") as f:
            f.seek(20)
            f.write(b"?")
        self.assertEqual(check(self.folder)["problems"], [{"code": "file_changed", "path": media}])
        before = snapshot(self.folder)
        with self.assertRaises(Refused):
            restore(self.folder, self.path("新"))
        self.assertFalse(os.path.exists(self.path("新")))
        with self.assertRaises(Refused):
            self.second()
        self.assertEqual(snapshot(self.folder), before)

    def test_other_folders_are_left_alone(self):
        os.makedirs(self.path("照片"))
        with open(self.path("照片/a.txt"), "w") as f:
            f.write("a")
        with self.assertRaises(Refused):
            self.give(package(self.story, keys("T", 1, 5), "20260503_214512"), folder=self.path("照片"))
        self.assertEqual(os.listdir(self.path("照片")), ["a.txt"])

    def test_sums_file_works_without_our_tools(self):
        import subprocess
        done = subprocess.run(["shasum", "-a", "256", "-c", "SHA256SUMS"], cwd=self.folder,
                              capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
