"""Integration tests against isolated libraries and deterministic model responses."""

import tempfile
import time
import unittest
from pathlib import Path

from flask import Flask

from backend.serials import style
from backend.serials.api import Library, serial_api
from backend.serials.workshop import WorkshopError, dump
from backend.tests.test_serials import Script


class StyleTests(unittest.TestCase):
    root = "/api/serials"
    url = root + "/tang"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.script = Script()
        self.lib = Library(self.path, lambda name, key: self.script)
        app = Flask(__name__)
        app.register_blueprint(serial_api(self.lib))
        self.http = app.test_client()
        self.book = self.lib.detail("tang")
        self.first = self.book["versions"][-1]["id"]
        self.last = self.book["head"]

    def act(self, action="feedback", book="tang", **fields):
        result = self.http.post(
            self.root + "/" + book,
            json=dict(action=action, revision=self.lib.detail(book)["revision"], **fields),
        )
        self.assertEqual(result.status_code, 200, result.data[:200])
        return result.get_json()

    def generate(self, count=1):
        self.act("run", length=800, count=count)
        for _ in range(300):
            result = self.lib.detail("tang")
            if not result["running"]:
                self.assertFalse(result["error"])
                return result
            time.sleep(0.01)
        self.fail("未完成")

    def chapter(self, vid):
        return self.http.get(self.url + "/versions/" + str(vid)).get_json()

    def test_reactions_and_recall(self):
        target = dict(chapter=self.first, paragraph=0)
        self.act(kind="like", **target)
        data = self.act(kind="dislike", **target)
        self.assertEqual([r["kind"] for r in data["style"]["items"]], ["dislike"])
        self.assertEqual(self.act(kind="dislike", **target)["style"]["items"], [])
        for i in range(3):
            self.act(kind="star", sample=f"他抬手，在纸上写下第{i}个名字。")
        data = self.act(kind="note", note="让陆五说话像在讨价还价。")
        pref = data["style"]
        self.assertTrue(any(x["stable"] and x["trait"] == "细小动作" for x in pref["patterns"]))
        self.assertEqual(pref["items"][0]["person"], "陆五")
        self.assertNotIn("讨价", dump(style.briefing(pref, "", ["沈砚"])))
        self.assertIn("讨价", dump(style.briefing(pref, "", ["陆五"])))
        data = self.act(kind="toggle", id=pref["items"][1]["id"])
        self.assertFalse(any(x["stable"] for x in data["style"]["patterns"]))
        self.assertFalse(self.script.calls)
        self.assertEqual(data["head"], self.last)

    def test_edit_and_restore(self):
        old = self.chapter(self.first)
        new = "她把账本推回桌子那头。"
        data = self.act(kind="edit", chapter=self.first, paragraph=0, text=new)
        self.assertEqual(data["versions"][0]["number"], 2)
        self.assertEqual(data["state"]["decision"], self.book["state"]["decision"])
        self.assertEqual(self.chapter(self.first)["source"], data["head"])
        self.assertEqual(self.chapter(self.first)["text"].splitlines()[0], new)
        self.assertEqual(data["style"]["items"][0]["revised"], new)
        self.assertIn(new, self.http.get(self.url + "/export").get_data(as_text=True))
        more = self.act(kind="edit", chapter=self.last, text="贞观两年，水轮初成。")
        with self.lib.db() as c:
            recent = self.lib.recent(c, "tang", more["head"])
        self.assertEqual(recent["tail"], "贞观两年，水轮初成。")
        self.assertEqual(recent["number"], 3)
        old_branch = self.act("restore", version=self.last)
        self.assertEqual(self.chapter(self.first), old)
        self.assertFalse(old_branch["style"]["items"])
        self.act("restore", version=data["head"])
        self.assertEqual(len(Library(self.path).detail("tang")["style"]["items"]), 1)
        self.assertNotIn("水轮初成", self.chapter(self.last)["text"])

    def test_multi_paragraph_edit_and_rewrite(self):
        chapter = self.chapter(self.first)
        parts = style.paragraphs(chapter["text"])
        self.assertGreaterEqual(len(parts), 6)
        body = dict(source=self.first, chapter=self.first, paragraph=1, paragraphEnd=3, note="合并改")
        req = dict(**body, revision=self.book["revision"], settingsVersion=0, key="k")
        result = self.http.post(self.url + "/rewrite", json=req)
        self.assertEqual(result.status_code, 200, result.data)
        stage, materials = self.script.calls[-1]
        self.assertEqual(stage, "rewrite")
        self.assertIn(parts[1], materials["原文"])
        self.assertIn(parts[3], materials["原文"])
        self.assertNotIn(parts[0], materials["原文"])
        self.assertNotIn(parts[4], materials["原文"])
        self.assertIn("段落范围", materials)
        replacement = "第一段改。\n\n第二段改。"
        data = self.act(kind="edit", chapter=self.first, paragraph=1, paragraphEnd=3, text=replacement)
        item = data["style"]["items"][0]
        self.assertEqual((item["paragraph"], item["paragraph_end"]), (1, 3))
        updated = self.chapter(self.first)["text"]
        self.assertIn(replacement, updated)
        self.assertIn(parts[0], updated)
        self.assertIn(parts[4], updated)
        self.assertNotIn(parts[1], updated)
        self.assertNotIn(parts[3], updated)
        liked = self.act(kind="like", chapter=self.first, paragraph=1, paragraphEnd=3)
        self.assertIn(
            ("like", 1, 3),
            [(r["kind"], r["paragraph"], r["paragraph_end"]) for r in liked["style"]["items"]],
        )
        disliked = self.act(kind="dislike", chapter=self.first, paragraph=1, paragraphEnd=3)
        marks = [(r["kind"], r["paragraph_end"]) for r in disliked["style"]["items"]]
        self.assertIn(("dislike", 3), marks)
        self.assertNotIn(("like", 3), marks)
        noted = self.act(kind="note", chapter=self.first, paragraph=1, paragraphEnd=3, note="多段批注")
        self.assertIn(
            ("note", 1, 3),
            [(r["kind"], r["paragraph"], r["paragraph_end"]) for r in noted["style"]["items"]],
        )

    def test_preview_is_not_consent(self):
        body = dict(source=self.first, chapter=self.first, paragraph=0, note="试试短句")
        req = dict(**body, revision=self.book["revision"], settingsVersion=0, key="test-preview-only")
        result = self.http.post(self.url + "/rewrite", json=req)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(self.lib.detail("tang"), self.book)
        self.assertNotIn(req["key"], dump(self.script.calls))
        self.assertTrue(self.script.calls[0][1]["后文"])
        data = self.act(kind="rewrite", text=result.get_json()["text"], **body)
        self.assertEqual(data["style"]["items"][0]["kind"], "rewrite")
        self.assertEqual(self.http.post(self.url + "/rewrite", json=req).status_code, 409)
        self.assertEqual(len(self.script.calls), 1)
        stale = self.http.post(
            self.url, json=dict(action="feedback", revision=data["revision"], kind="like", **body)
        )
        self.assertEqual(stale.status_code, 400)

    def test_learning_review_recap_and_disable(self):
        self.act(kind="note", note="少写解释，多留白。")
        self.act("decide", index=0, sample=True)
        data = self.generate(2)
        learnt = data["style"]
        self.assertTrue(learnt["items"][0]["rule"])
        self.assertIn("少写解释", self.chapter(data["head"])["trace"]["文风参考"])
        self.assertEqual(learnt["reports"], [dict(number=5, body="完成recap")])
        calls = self.script.calls
        stages = [s for s, _ in calls]
        self.assertEqual(stages.count("analysis"), 1)
        self.assertEqual(stages.count("taste"), 1)
        self.assertEqual(stages.count("style_review"), 2)
        self.assertEqual(len(next(m for k, m in calls if k == "recap")["前几章"]), 4)
        for k, m in calls:
            if k in ("actor", "read", "check"):
                self.assertNotIn("文风经验", m)
            if k == "draft":
                self.assertIn("账本", dump(m["文风经验"]))
        self.generate()
        self.assertIn("完成recap", dump([m for k, m in calls if k == "draft"][-1]))
        disabled = self.act(kind="toggle", id=learnt["items"][0]["id"])
        self.assertFalse(disabled["style"]["reports"])
        self.assertNotIn("留白", dump(style.briefing(disabled["style"], "", [])))
        self.assertFalse(
            self.http.post(self.root + "/settings", json=dict(version=0, autoStyle=False)).get_json()[
                "autoStyle"
            ]
        )
        calls.clear()
        self.act(kind="note", note="第二次批注")
        self.generate()
        self.assertFalse(set(k for k, m in calls) & {"analysis", "taste", "style_review", "recap"})
        self.assertNotIn("文风经验", next(m for k, m in calls if k == "draft"))

    def test_style_revision_and_degraded_mode(self):
        self.act("decide", index=1)
        self.act(kind="note", note="一句话说完。")
        script = self.script

        def model(role, prompt, materials):
            if role == "文风分析":
                raise WorkshopError("unavailable")
            if role == "文风审稿":
                return dump(
                    dict(
                        summary="略重复",
                        issues=[
                            {"quote": "轮转起来了。", "fix": "避免重复"},
                            {"quote": "没有出现的原句", "fix": "无效批评"},
                        ],
                    )
                )
            return script(role, prompt, materials)

        self.script = model
        data = self.generate()
        changes = [m for k, m in script.calls if k == "revise"]
        self.assertEqual(len(changes), 2)
        self.assertNotIn("无效批评", dump(changes))
        self.assertIn("一句话说完", dump(changes))
        self.assertFalse(data["style"]["items"][0]["rule"])
        self.assertIn("学习提示", self.chapter(data["head"])["trace"])

    def test_style_polish_cannot_replace_a_checked_draft_with_an_inconsistent_one(self):
        self.act("decide", index=0)
        script = self.script
        script.repair = True

        def model(role, prompt, materials):
            if role == "文风审稿":
                return dump(
                    dict(summary="可润色", issues=[{"quote": "轮转起来了。", "fix": "调整节奏"}])
                )
            if role == "主笔":
                return ("坏稿" if "原稿" in materials else "定稿") + "轮转起来了。" * 100
            if role == "试读":
                return "读到" + materials["正文"][:2]
            return script(role, prompt, materials)

        self.script = model
        data = self.generate()
        chapter = self.chapter(data["head"])
        self.assertIn("已退回", chapter["trace"]["学习提示"])
        self.assertTrue(chapter["text"].startswith("定稿"))
        self.assertEqual(chapter["bible"]["reader"], "读到定稿")

    def test_middle_of_long_edit_and_reactivation(self):
        old, new = style.difference(
            "头" * 1500 + "原句" + "尾" * 1500, "头" * 1500 + "新句" + "尾" * 1500
        )
        self.assertIn("原句", old)
        self.assertIn("新句", new)
        self.assertLess(len(new), 400)
        data = self.act(kind="like", chapter=self.last)
        fid = data["style"]["items"][0]["id"]
        self.act(kind="toggle", id=fid)
        self.act(kind="dislike", chapter=self.last)
        again = self.act(kind="toggle", id=fid)
        self.assertEqual([r["kind"] for r in again["style"]["items"] if r["enabled"]], ["like"])

    def test_automatic_scope_and_explicit_sharing(self):
        genre = self.book["meta"]["genre"]
        other = self.lib.create(dict(title="别书", genre=genre, idea="别书"))
        third = self.lib.create(dict(title="星空", genre="科幻", idea="星空"))
        for b in ("tang", other):
            for i in range(2):
                self.act(kind="star", sample=f"沈砚伸手递上了第{i}枚铜钱。", book=b)

        def stable(b):
            return {p["scope"] for p in self.lib.detail(b)["style"]["patterns"] if p["stable"]}

        self.assertIn("genre", stable(other))
        self.assertFalse(stable(third))
        self.act(kind="star", sample="他抬了抬手。", book=third)
        self.assertIn("personal", stable(other))
        self.act(kind="star", sample="只给原书的秘密", scope="genre", note="对白简短")
        self.act(kind="note", note="所有作品少写套话", scope="personal")
        self.act(kind="note", note="只在本书写账房", scope="book")
        theirs = dump(self.lib.detail(other)["style"])
        self.assertIn("对白简短", theirs)
        self.assertIn("少写套话", theirs)
        self.assertNotIn("秘密", theirs)
        self.assertNotIn("账房", theirs)
        self.assertNotIn("对白简短", dump(self.lib.detail(third)["style"]))
