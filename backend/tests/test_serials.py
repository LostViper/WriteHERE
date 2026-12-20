import json
import os
import tempfile
import threading
import time
import unittest
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch

from flask import Flask

from backend.serials import pilot
from backend.serials.api import Library, serial_api
from backend.serials.workshop import (
    Model, ROLES, dump, recall, valid_bible, valid_volumes, volume_cards,
)


class Script:
    """Fixed responses, with the same role boundaries as the real HTTP adapter."""

    def __init__(self):
        self.calls = []
        self.repair = False
        self.stop_at = 0
        self.invalid = False

    def __call__(self, role, prompt, materials):
        step = next(name for name, (_, instruction) in ROLES.items() if instruction in prompt)
        self.calls.append((step, materials))
        if step == "taste":
            return dump(
                {
                    "rules": [
                        {"id": r["id"], "rule": "用账本上的动作交代利害。"} for r in materials["样本"]
                    ]
                }
            )
        if step == "style_review":
            return dump(dict(issues=[], summary="节奏平稳"))
        if step == "rewrite":
            return "陆五把账本压在秤砣底下。"
        if step == "proposal":
            return dump(dict(bible=pilot.BIBLE, decision=pilot.CARD))
        if step == "plan":
            if self.invalid:
                return "[]"
            if materials["下一章"] == self.stop_at:
                return dump({"decision": pilot.CARD})
            return dump(
                {
                    "title": "试转",
                    "volume": 1,
                    "actors": ["沈砚", "陆五"],
                    "pressure": "失去订单",
                    "verify": "验收",
                }
            )
        if step == "check":
            if self.repair and "坏稿" in materials["正文"]:
                return dump({"errors": ["重新核验"]})
            return dump(
                dict(
                    errors=[],
                    event="交货",
                    summary="试转完毕",
                    known={"陆五": ["已交货"]},
                    resources=["余两枚钱"],
                    threads=["运费"],
                    decision=None,
                )
            )
        if step in ("draft", "revise"):
            return ("坏稿" if self.repair and step == "draft" else "定稿") + "轮转起来了。" * 100
        return "完成" + step


class SerialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "books.db"
        self.script = Script()
        self.lib = Library(self.file, lambda name, key: self.script)
        app = Flask(__name__)
        app.register_blueprint(serial_api(self.lib))
        self.client = app.test_client()
        self.root = "/api/serials"
        self.url = self.root + "/tang"

    def detail(self):
        return self.client.get(self.url).get_json()

    def act(self, operation, **kwargs):
        kwargs.setdefault("revision", self.detail()["revision"])
        response = self.client.post(self.url, json=dict(action=operation, **kwargs))
        self.assertEqual(response.status_code, 200, response.data[:200])
        return response.get_json()

    def wait(self):
        for _ in range(300):
            data = self.detail()
            if not data["running"]:
                return data
            time.sleep(0.01)
        self.fail("job timeout")

    def test_pilot_restore_and_isolation(self):
        old = self.detail()
        a = self.act("decide", index=0, sample=True)
        self.assertIn("第三把锁", self.client.get(self.url + "/export").get_data(as_text=True))
        self.assertEqual(a["state"]["choices"][0]["answer"], "三家共管，公开验货")
        self.act("restore", version=old["head"])
        b = self.act("decide", index=1, sample=True)
        manuscript = self.client.get(self.url + "/export").get_data(as_text=True)
        self.assertIn("白相公", manuscript)
        self.assertNotIn("第三把锁", manuscript)
        self.assertNotIn("共管", dump(b["state"]))
        self.assertEqual(Library(self.file).detail("tang")["head"], b["head"])
        self.assertEqual(self.act("restore", version=a["head"])["state"], a["state"])
        self.assertEqual(
            self.client.post(
                self.url, json={"action": "decide", "revision": old["revision"]}
            ).status_code,
            409,
        )

    def test_decision_required(self):
        old = self.detail()
        for action in (
            {"action": "run"},
            {"action": "decide", "index": -1},
            {"action": "decide", "index": 0, "sample": True, "note": "改动"},
        ):
            self.assertGreaterEqual(
                self.client.post(self.url, json={**action, "revision": old["revision"]}).status_code,
                400,
            )
        self.assertEqual(self.detail()["head"], old["head"])
        self.act("decide", note="交给第四人")
        self.assertIsNone(self.detail()["state"]["decision"])
        self.assertEqual(self.detail()["versions"][0]["number"], 2)

    def test_new_book_and_pause(self):
        vid = self.detail()["head"]
        create = self.client.post(self.root, json={"title": "星", "genre": "科幻", "idea": "归航"})
        self.url = self.root + "/" + create.get_json()["id"]
        self.assertEqual(self.client.get(self.url + "/versions/" + str(vid)).status_code, 400)
        self.act("run", count=5, length=800)
        proposal = self.wait()
        self.assertEqual(proposal["versions"][0]["kind"], "提案")
        self.act("decide", index=0, note="守约")
        self.act("guide", guide="让石莺做主")
        self.script.stop_at = 3
        self.act("run", count=6, length=800, key="test-never-store")
        data = self.wait()
        self.assertFalse(data["error"])
        self.assertTrue(data["state"]["decision"])
        self.assertEqual(data["versions"][0]["number"], 2)
        self.assertEqual(data["state"]["bible"]["known"]["陆五"], ["第1章 · 已交货", "第2章 · 已交货"])
        self.assertNotIn(b"test-never-store", self.file.read_bytes())
        self.assertEqual(
            [m["作者指示"] for s, m in self.script.calls if s == "plan"], ["让石莺做主"] * 3
        )

    def test_repair_and_perspectives(self):
        self.script.repair = True
        self.act("decide", index=1)
        self.act("run", length=800)
        data = self.wait()
        self.assertFalse(data["error"])
        self.assertEqual(data["versions"][0]["number"], 3)
        self.assertNotIn("坏稿", self.client.get(self.url + "/export").get_data(as_text=True))
        self.assertEqual([s for s, _ in self.script.calls].count("check"), 2)
        for stage, m in self.script.calls:
            if stage == "actor":
                self.assertEqual(set(m), {"姓名", "处境", "已知"})
                if m["姓名"] == "陆五":
                    self.assertNotIn("前世", dump(m))
            if stage == "read":
                self.assertEqual(set(m), {"正文", "旧笔记", "前章末尾"})

    def test_invalid_output_never_advances(self):
        self.script.invalid = True
        original = self.act("decide", index=0)
        self.act("run")
        failed = self.wait()
        self.assertIn("格式", failed["error"])
        self.assertEqual(failed["head"], original["head"])

    def test_cancel_prevents_late_commit(self):
        event = threading.Event()
        finish = threading.Event()

        def slow(*args):
            event.set()
            finish.wait(3)
            return dump({"decision": pilot.CARD})

        self.lib.provider = lambda *args: slow
        original = self.act("decide", index=0)
        self.act("run")
        self.assertTrue(event.wait(1))
        self.act("stop")
        finish.set()
        self.act("guide", guide="另存分支")
        time.sleep(0.05)
        self.assertEqual(self.detail()["versions"][1]["id"], original["head"])
        self.assertIsNone(self.detail()["state"]["decision"])

    def test_http_model_roundtrip(self):
        script = self.script
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                messages = payload["messages"]
                response = script("", messages[0]["content"], json.loads(messages[1]["content"]))
                requests.append((script.calls[-1][0], self.path, payload["model"],
                                 self.headers.get("Authorization")))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(dump({"choices": [{"message": {"content": response}}]}).encode())

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.shutdown)
        with patch.dict(os.environ, WRITEHERE_BASE_URL="http://127.0.0.1:%d/v1" % server.server_port):
            self.lib.provider = Model
            self.act("decide", index=0)
            self.act("run", count=2, length=800)
            result = self.wait()
            self.assertFalse(result["error"], result["error"])
            self.assertEqual(result["versions"][0]["number"], 4)
            self.assertIn(
                "第3章 · 已交货", [m for stage, m in script.calls if stage == "actor"][-1]["已知"]
            )

            requests.clear()
            extra = f"http://127.0.0.1:{server.server_port}/writing/v1"
            saved = self.client.post(self.root + "/settings", json=dict(
                version=0, providers={"author": {"name":"写作", "endpoint":extra, "key":"writer-test"}},
                roleProviders={"主笔":"author", "试读":"author"},
                roles={"主笔":"writer", "试读":"reader", "总编":"planner"},
            ))
            self.assertEqual(saved.status_code, 200)
            self.act("run", count=1, length=800, model="batch", key="base-test")
            result = self.wait()
            self.assertFalse(result["error"], result["error"])
            self.assertIn(("draft", "/writing/v1/chat/completions", "writer", "Bearer writer-test"), requests)
            self.assertIn(("read", "/writing/v1/chat/completions", "reader", "Bearer writer-test"), requests)
            self.assertIn(("scene", "/v1/chat/completions", "planner", "Bearer base-test"), requests)
            self.assertIn(("check", "/v1/chat/completions", "batch", "Bearer base-test"), requests)
            chapter = self.client.get(self.url + "/versions/" + str(result["head"])).get_json()
            usage = chapter["trace"].get("模型分工", {})
            self.assertIn("writer", usage.get("主笔", ""))
            self.assertIn("batch", usage.get("连续性编辑", ""))
            self.assertNotIn("writer-test", dump(chapter))

    def test_recall_balances_recent_and_relevant(self):
        past = ["第1章 · 陆五的母样藏在床底"] + [f"第{i}章 · 下雨了" for i in range(2, 1001)]
        subset = recall(past, "寻找陆五失踪的母样", 12)
        self.assertEqual(len(subset), 12)
        self.assertEqual(subset[0], past[0])
        self.assertEqual(subset[-6:], past[-6:])
        self.assertEqual(len(past), 1000)

    def test_restart_abandoned_job(self):
        with self.lib.db(True) as c:
            c.execute("UPDATE books SET job='abandoned' WHERE id='tang'")
        state = Library(self.file).detail("tang")
        self.assertFalse(state["running"])
        self.assertTrue(state["state"]["decision"])
        self.assertIn("中断", state["error"])

    def test_volume_cards_normalize_legacy(self):
        self.assertTrue(valid_bible(pilot.BIBLE))
        self.assertTrue(valid_volumes(pilot.BIBLE["volumes"], pilot.BIBLE["arc"]))
        legacy = {k: v for k, v in pilot.BIBLE.items() if k != "volumes"}
        self.assertTrue(valid_bible(legacy))
        cards = volume_cards(legacy)
        self.assertEqual(len(cards), len(legacy["arc"]))
        self.assertEqual(cards[0]["name"], "借水")
        self.assertEqual(cards[0]["finish"], "")
        self.assertEqual(volume_cards(pilot.BIBLE), pilot.BIBLE["volumes"])

    def test_proposal_stores_volumes_and_steers_plan(self):
        create = self.client.post(self.root, json={"title": "星", "genre": "科幻", "idea": "归航"})
        self.url = self.root + "/" + create.get_json()["id"]
        self.act("run", length=800)
        proposal = self.wait()
        bible = proposal["state"]["bible"]
        self.assertTrue(valid_volumes(bible["volumes"], bible["arc"]))
        self.act("decide", index=0)
        self.act("run", length=800)
        self.wait()
        plans = [m for s, m in self.script.calls if s == "plan"]
        self.assertEqual(plans[-1]["本卷卷卡"]["name"], bible["volumes"][0]["name"])
        for stage, m in self.script.calls:
            if stage in ("actor", "read"):
                self.assertNotIn("本卷卷卡", m)

    def test_check_shape_drift_is_repaired(self):
        self.act("decide", index=0)
        scripted = self.script

        def model(role, prompt, materials):
            answer = scripted(role, prompt, materials)
            if scripted.calls[-1][0] == "check":
                return dump(
                    dict(
                        errors=[""],
                        event="交货",
                        summary="试转完毕",
                        newCast={"陆五": "重复的人物", "新人": "新来的"},
                        known={"陆五": ["已交货"], "外部人": ["不该进来"]},
                        resources=[],
                        threads=None,
                        decision={},
                    )
                )
            return answer

        self.script = model
        self.act("run", length=800)
        data = self.wait()
        self.assertFalse(data["error"], data["error"])
        bible = data["state"]["bible"]
        self.assertEqual(bible["cast"]["新人"], "新来的")
        self.assertNotIn("重复的人物", dump(bible["cast"]))
        self.assertNotIn("外部人", dump(bible["known"]))
        self.assertTrue(bible["resources"] and bible["threads"])
        self.assertIsNone(data["state"]["decision"])

    def test_progress_reaches_hundred_after_batch(self):
        self.act("decide", index=0)
        self.act("run", count=2, length=800)
        data = self.wait()
        self.assertFalse(data["error"], data["error"])
        self.assertEqual(data["progress"], 100)
        status = self.client.get(self.url + "/status").get_json()
        self.assertEqual(status["progress"], 100)
        self.assertFalse(status["running"])

    def test_check_missing_summary_reports_reason(self):
        self.act("decide", index=0)
        before = self.detail()["head"]
        scripted = self.script

        def model(role, prompt, materials):
            answer = scripted(role, prompt, materials)
            if scripted.calls[-1][0] == "check":
                return dump(dict(errors=[], event="交货", resources=[], threads=[], known={}))
            return answer

        self.script = model
        self.act("run", length=800)
        data = self.wait()
        self.assertIn("summary", data["error"])
        self.assertEqual(data["head"], before)
        self.assertFalse(data["state"]["decision"])


if __name__ == "__main__":
    unittest.main()
