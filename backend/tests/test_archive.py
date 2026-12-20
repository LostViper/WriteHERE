import json
import tempfile
import time
import unittest
from pathlib import Path

from flask import Flask
from backend.serials.api import Library, serial_api
from backend.serials.workshop import dump
from backend.tests.test_serials import Script


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "library.db"
        self.script = Script()
        self.open_library()
        self.book = "tang"

    def open_library(self):
        self.lib = Library(self.file, lambda name, key: self.script)
        app = Flask(__name__)
        app.register_blueprint(serial_api(self.lib))
        self.http = app.test_client()

    def change(self, action, **data):
        self.lib.act(
            self.book, dict(action=action, revision=self.lib.detail(self.book)["revision"], **data)
        )
        for _ in range(300):
            state = self.lib.detail(self.book)
            if not state["running"]:
                self.assertFalse(state["error"])
                return state["head"]
            time.sleep(0.01)
        self.fail("未完成")

    def view(self, at=None, status=200):
        result = self.http.get(
            "/api/serials/" + self.book + "/archive" + ("?at=" + str(at) if at else "")
        )
        self.assertEqual(result.status_code, status, result.data[:200])
        return result.get_json()

    def test_legacy_backfill_and_edit(self):
        data = self.view()
        first = data["pages"][0]["id"]
        self.assertEqual([len(p["records"]) for p in data["pages"]], [8, 9])
        self.assertEqual(len(data["base"]), 10)
        self.assertNotIn("三更", dump(self.view(first)))
        self.assertEqual(self.view()["head"], data["head"])
        self.change("feedback", chapter=first, kind="edit", paragraph=0, text="石莺踏进了磨坊。")
        self.assertTrue(self.view()["pages"][0]["edited"])
        self.assertFalse(self.view(first)["pages"][0]["edited"])
        before = self.lib.detail(self.book)
        with self.lib.db(True) as c:
            c.execute("DROP TABLE archive_pages")
        self.open_library()
        self.assertEqual(self.lib.detail(self.book), before)
        self.assertEqual(self.view()["pages"][1], data["pages"][1])
        self.assertEqual(self.view()["pages"][0]["records"], data["pages"][0]["records"])
        self.assertFalse(self.script.calls)

    def test_only_active_path(self):
        original = self.view()["head"]
        a = self.change("decide", index=0, sample=True)
        self.assertEqual(len(self.view()["pages"][-1]["records"]), 4)
        self.assertIn("三家齐到", dump(self.view()))
        self.assertFalse(self.view(original)["choices"])
        self.change("restore", version=original)
        self.change("decide", index=1, sample=True)
        self.view(a, 400)
        alt = self.view()
        self.assertEqual(len(alt["pages"]), 3)
        self.assertIn("白相公", dump(alt))
        self.assertNotIn("三家齐到", dump(alt))
        self.assertIn("石莺如何记账", alt["pages"][-1]["threads"]["added"])
        self.assertIn("母样权属和验收", alt["pages"][-1]["threads"]["removed"])
        self.change("restore", version=a)
        self.assertNotIn("白相公", dump(self.view()))

    def test_new_book_changes_recalled_without_leaking_to_actors(self):
        self.book = self.lib.create(dict(title="新作", genre="架空历史", idea="账房"))
        self.assertFalse(self.view()["pages"])
        self.assertFalse(self.view()["base"])
        scripted = self.script

        def model(role, prompt, materials):
            answer = scripted(role, prompt, materials)
            stage = scripted.calls[-1][0]
            if stage == "proposal":
                response = json.loads(answer)
                response["bible"]["foundations"] = [dict(kind="制度", name="记账", detail="旧法手抄")]
                return dump(response)
            if stage == "check":
                response = json.loads(answer)
                response["archive"] = [
                    dict(kind="制度", name="记账", detail="改为另留副本", quote="轮转起来了。"),
                    dict(
                        kind="关系", name="陆五", other="沈砚", detail="一起交货", quote="轮转起来了。"
                    ),
                    dict(kind="规则", name="无效设定", detail="无据", quote="不存在的文字"),
                    dict(kind="关系", name="陆五", other="不存在", detail="无据", quote="轮转起来了。"),
                    None,
                ]
                return dump(response)
            return answer

        self.script = model
        self.change("run")
        self.assertEqual(len(self.view()["base"]), 1)
        self.change("decide", index=0)
        self.change("run", count=2, length=800)
        data = self.view()
        self.assertEqual([len(p["records"]) for p in data["pages"]], [2, 2])
        self.assertEqual(data["pages"][1]["known"], {"陆五": ["已交货"]})
        self.assertFalse(data["pages"][1]["resources"]["added"])
        self.assertIn("文风审稿", data["trace"])
        drafts = [m["创作档案现状"] for s, m in scripted.calls if s == "draft"]
        self.assertIn("旧法手抄", dump(drafts[0]))
        self.assertIn("另留副本", dump(drafts[1]))
        self.assertNotIn("旧法手抄", dump(drafts[1]))
        self.assertNotIn("旧法手抄", dump([m for k, m in scripted.calls if k == "draft"][1]))
        for stage, materials in scripted.calls:
            if stage in ("actor", "read"):
                self.assertNotIn("创作档案现状", materials)
            self.assertNotIn("无效设定", dump(materials))

    def test_unchecked_revisions_cannot_add_records(self):
        self.change("decide", index=1)
        scripted = self.script

        def model(role, prompt, materials):
            answer = scripted(role, prompt, materials)
            if scripted.calls[-1][0] == "check":
                return dump(
                    dict(
                        errors=["不通过"],
                        archive=[dict(kind="规则", name="假", detail="假", quote="轮转起来了。")],
                    )
                )
            return answer

        self.script = model
        before = self.view()
        self.lib.act(
            self.book, dict(action="run", length=800, revision=self.lib.detail(self.book)["revision"])
        )
        for _ in range(300):
            result = self.lib.detail(self.book)
            if not result["running"]:
                break
            time.sleep(0.01)
        self.assertIn("未通过", result["error"])
        self.assertEqual(before, self.view())
