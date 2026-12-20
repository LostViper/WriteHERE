"""Branch, continuity and learning boundaries using a temporary library and scripted agents."""

import json
import tempfile
import time
import unittest
from pathlib import Path

from backend.serials import archive, pilot, style
from backend.serials.api import Library
from backend.serials.workshop import dump
from backend.tests.test_serials import Script


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.db"
        self.script = Script()
        self.adjust = {}
        self.lib = Library(self.path, lambda *args: self.call)
        self.act("decide", index=0)
        self.base = self.detail()["head"]
        self.first = self.detail()["versions"][-1]["id"]

    def call(self, role, prompt, materials):
        raw = self.script(role, prompt, materials)
        stage = self.script.calls[-1][0]
        if stage == "volume_review":
            return dump(self.adjust.get(stage, {"met": True, "reason": "已核验异地交付。"}))
        if stage not in self.adjust:
            return raw
        patch = self.adjust[stage]
        if callable(patch):
            patch = patch(materials)
        return dump({**json.loads(raw), **patch})

    def detail(self):
        return self.lib.detail("tang")

    def view(self, at=None):
        with self.lib.db() as c:
            return archive.view(self.lib, c, "tang", str(at) if at else None)

    def act(self, action, **fields):
        self.lib.act("tang", dict(action=action, revision=self.detail()["revision"], **fields))
        return self.detail()

    def generate(self, count=1):
        self.act("run", count=count, length=800)
        for _ in range(500):
            result = self.detail()
            if not result["running"]:
                return result
            time.sleep(0.01)
        self.fail("job timed out")

    def test_invalid_decision_stops_before_commit(self):
        for stage in ("check", "plan"):
            with self.subTest(stage=stage):
                self.adjust = {stage: {"decision": {"question": "能否交图？"}}}
                out = self.generate(2)
                self.assertEqual(out["head"], self.base)
                self.assertIn("决策", out["error"])

    def test_repair_decision_and_stop_batch(self):
        cards = iter([{"question": "谁管母样？"}, pilot.CARD])
        self.adjust["check"] = lambda _: {"decision": next(cards)}
        out = self.generate(3)
        self.assertFalse(out["error"], out["error"])
        self.assertEqual(out["versions"][0]["number"], 3)
        self.assertEqual(out["state"]["decision"], pilot.CARD)

    def test_reject_unverified_jump_and_early_finish(self):
        for patch in ({"volume": 2}, {"volume": 3}, {"finished": True}):
            with self.subTest(patch=patch):
                self.adjust["plan"] = patch
                out = self.generate()
                self.assertEqual(out["head"], self.base)
                self.assertIn("卷", out["error"])

    def test_volume_needs_verified_branch_local_evidence(self):
        self.adjust["check"] = {"volumeEnd": {"quote": "不存在的引文", "detail": "异地复造"}}
        self.assertEqual(self.generate()["head"], self.base)
        self.adjust["check"] = {"volumeEnd": {"quote": "轮转起来了。", "detail": "异地复造"}}
        approved = self.generate()
        self.assertFalse(approved["error"], approved["error"])
        self.assertEqual(self.view()["pages"][-1]["volumeEnd"]["quote"], "轮转起来了。")
        self.adjust = {"plan": {"volume": 2}}
        out = self.generate()
        self.assertFalse(out["error"], out["error"])
        self.assertEqual(out["state"]["bible"]["volume"], 2)
        scene = [m for s, m in self.script.calls if s == "scene"][-1]
        self.assertEqual(scene["本卷卷卡"]["name"], pilot.VOLUMES[1]["name"])
        self.adjust["plan"] = {"volume": 1}
        self.assertEqual(self.generate()["head"], out["head"])
        self.act("restore", version=approved["head"])
        edited = self.act("feedback", chapter=approved["head"], kind="edit", text="换成另一段正文。")
        self.adjust["plan"] = {"volume": 2}
        self.assertEqual(self.generate()["head"], edited["head"])
        self.assertFalse(self.view()["pages"][-1]["volumeEnd"].get("valid", True))
        self.assertTrue(self.view(approved["head"])["pages"][-1]["volumeEnd"]["valid"])
        self.act("restore", version=self.base)
        self.assertEqual(self.generate()["head"], self.base)

    def test_unrelated_quote_does_not_pass_volume_review(self):
        self.adjust["check"] = {"volumeEnd": {"quote": "轮转起来了。", "detail": "已完成"}}
        self.adjust["volume_review"] = {"met": False, "reason": "只试转，未见异地复造。"}
        result = self.generate()
        self.assertFalse(result["error"], result["error"])
        self.assertFalse(self.view()["pages"][-1].get("volumeEnd"))
        self.assertIn("未见异地复造", dump(self.view()["trace"]))
        self.adjust = {"plan": {"volume": 2}}
        self.assertEqual(self.generate()["head"], result["head"])

    def test_silent_decision_drop_on_retry_is_rejected(self):
        for stage in ("check", "plan"):
            with self.subTest(stage=stage):
                cards = iter([{"question": "谁管母样？"}, None])
                self.adjust = {stage: lambda _: {"decision": next(cards)}}
                out = self.generate()
                self.assertEqual(out["head"], self.base)
                self.assertIn("决策", out["error"])

    def test_approved_last_volume_can_finish(self):
        limit = len(pilot.VOLUMES)
        for volume in range(1, limit + 1):
            self.adjust = {"plan": {"volume": volume},
                           "check": {"volumeEnd": {"quote": "轮转起来了。", "detail": "完成目标"}}}
            result = self.generate()
            self.assertFalse(result["error"], result["error"])
        self.adjust = {"plan": {"finished": True}}
        result = self.generate(2)
        self.assertFalse(result["error"], result["error"])
        self.assertTrue(result["state"]["finished"])
        self.assertEqual(result["versions"][0]["kind"], "完结")

    def test_threads_are_incremental_and_history_follows_branch(self):
        initial = self.detail()["state"]["bible"]["threads"]
        first = self.generate()
        self.assertEqual(first["state"]["bible"]["threads"], initial + ["运费"])
        changes = [
            dict(action=action, name=name, detail="已核验" + name, quote="轮转起来了。")
            for action, name in zip(("advance", "resolve", "abandon", "plant"),
                                    [*initial[:3], "缺少铁料"])
        ]
        self.adjust["check"] = {"threadChanges": changes, "threads": initial}
        second = self.generate()
        self.assertFalse(second["error"], second["error"])
        self.assertEqual(second["state"]["bible"]["threads"], [initial[0], initial[3], "运费", "缺少铁料"])
        ledger = {r["name"]: r for r in self.view()["threadRecords"]}
        for change in changes:
            event = ledger[change["name"]]["history"][-1]
            self.assertEqual(event["action"], change["action"])
            self.assertEqual(event["chapter"], 4)
            self.assertEqual(event["quote"], change["quote"])
        self.assertNotIn("缺少铁料", dump(self.view(first["head"])))
        self.adjust["check"] = {"threads": initial}
        third = self.generate()
        self.assertNotIn(initial[1], third["state"]["bible"]["threads"])
        self.assertIn("已核验" + initial[0], dump([m for k, m in self.script.calls if k == "plan"][-1]))
        self.act("restore", version=first["head"])
        self.assertNotIn("缺少铁料", dump(self.view()))
        self.act("restore", version=second["head"])
        self.assertEqual(ledger, {r["name"]: r for r in self.view()["threadRecords"]})

    def test_bad_thread_events_cannot_clear_memory(self):
        name = self.detail()["state"]["bible"]["threads"][0]
        event = dict(action="resolve", name=name, detail="履约", quote="轮转起来了。")
        for changes in ([{**event, "quote": "并未出现"}], [{**event, "name": "陌生线索"}],
                        [event, event], [{**event, "action": "delete"}]):
            with self.subTest(changes=changes):
                self.adjust["check"] = {"threadChanges": changes}
                out = self.generate()
                self.assertEqual(out["head"], self.base)
                self.assertIn("伏笔", out["error"])

    def test_version_note_never_becomes_style_memory(self):
        target = dict(chapter=self.first, paragraph=0, kind="note")
        local = self.act("feedback", **target, note="这里先不解释")
        self.assertEqual(local["style"]["items"][0]["scope"], "version")
        self.act("feedback", **target, scope="book", note="对白要克制")
        self.act("feedback", chapter=self.first, paragraph=1, kind="edit", text="更换后文。")
        out = self.generate()
        self.assertFalse(out["error"], out["error"])
        self.assertNotIn("这里先不解释", dump(self.script.calls))
        self.assertIn("对白要克制", dump(self.script.calls))
        self.assertNotIn("这里先不解释", dump(style.briefing(out["style"], "", [])))
        self.assertIn("这里先不解释", dump(out["style"]["items"]))

    def test_migration_is_idempotent_and_preserves_manuscript(self):
        self.act("feedback", kind="note", chapter=self.first, paragraph=0, note="这版的修改")
        with self.lib.db(True) as c:
            c.execute("DROP TABLE IF EXISTS serial_migrations")
            c.execute("UPDATE feedback SET scope='book', generalize=1")
            for row in c.execute("SELECT id,data FROM versions").fetchall():
                state = json.loads(row["data"])
                state["bible"].pop("volumes", None)
                c.execute("UPDATE versions SET data=? WHERE id=?", (dump(state), row["id"]))
            c.execute("DELETE FROM archive_pages")
            original = c.execute("SELECT data FROM versions ORDER BY id").fetchall()
        self.lib = Library(self.path)
        first = self.detail()
        self.assertEqual(first["state"]["bible"].get("volumes"), pilot.VOLUMES)
        self.assertEqual(first["style"]["items"][0]["scope"], "version")
        self.assertEqual(len(self.view()["pages"]), 2)
        self.assertTrue(self.view()["threadRecords"])
        self.lib = Library(self.path)
        self.assertEqual(first, self.detail())
        with self.lib.db() as c:
            self.assertEqual(original, c.execute("SELECT data FROM versions ORDER BY id").fetchall())
            self.assertGreater(c.execute("SELECT count(*) FROM serial_migrations").fetchone()[0], 0)

    def test_fifty_chapters_survive_restarts(self):
        def changes(materials):
            chapter = materials["下一章"]
            event = dict(action="plant", name=f"线索{chapter}", detail="等待下轮试转", quote="轮转起来了。")
            end = None
            if chapter % 10 == 0:
                end = dict(quote=event["quote"], detail=materials["卷末验收目标"])
            return {"threads": [], "threadChanges": [event], "volumeEnd": end}

        self.adjust["plan"] = lambda m: {"volume": max(m["可选卷号"])}
        self.adjust["check"] = changes
        for _ in range(5):
            result = self.generate(10)
            self.assertFalse(result["error"], result["error"])
            self.lib = Library(self.path, lambda *args: self.call)
        pages = self.view()["pages"]
        self.assertEqual(len(pages), 52)
        self.assertEqual([p["volume"] for p in pages], [1 + i // 10 for i in range(52)])
        self.assertEqual(sum(s == "volume_review" for s, _ in self.script.calls), 5)
        self.assertEqual(len(self.detail()["state"]["bible"]["threads"]), 54)
