import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask
from backend.serials.api import Library, serial_api
from backend.serials.workshop import Model


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.restart()

    def restart(self):
        self.library = Library(self.path)
        app = Flask(__name__)
        app.register_blueprint(serial_api(self.library))
        self.http = app.test_client()
        self.url = "/api/serials/settings"

    def read(self):
        return self.http.get(self.url).get_json()

    def save(self, **data):
        data.setdefault("version", self.read()["version"])
        response = self.http.post(self.url, json=data)
        self.assertEqual(response.status_code, 200, response.data)
        return response.get_json()

    def test_save_and_restart(self):
        updated = self.save(
            model="base",
            roles={"主笔": "writer"},
            count=7,
            length=3100,
            revisions=1,
            guide="尽量留白",
            spacing=22,
            font=17,
            temperature=0.4,
            timeout=100,
        )
        self.restart()
        self.assertEqual(updated, self.read())
        self.assertEqual(self.http.get("/api/serials").get_json()["preferences"], updated)
        self.assertEqual(self.http.get("/api/serials/tang").get_json()["head"], 2)
        self.assertEqual(self.http.post(self.url, json={"version": 0, "count": 3}).status_code, 400)

    def test_session_key_scoped_to_exact_endpoint(self):
        one = self.save(
            endpoint="https://example.org/a/chat/completions", storage="session", key="temporary-secret"
        )
        self.assertEqual(one["endpoint"], "https://example.org/a")
        self.assertEqual(one["source"], "session")
        self.assertNotIn(b"temporary-secret", self.path.read_bytes())
        self.assertNotIn("temporary-secret", str(self.read()))
        with self.library.db() as c:
            prefs = self.library.preferences
            old = prefs.read(c)
            self.assertEqual(prefs.resolve(old), "temporary-secret")
            candidate, _ = prefs.candidate(old, {"version": 1, "endpoint": "https://example.org/b"})
            self.assertEqual(prefs.resolve(candidate), "")
        self.assertEqual(self.save(endpoint="https://example.org/b")["source"], "none")
        self.assertFalse(prefs.secrets.memory)
        self.save(storage="session", key="new-temp")
        self.restart()
        self.assertEqual(self.read()["source"], "none")

    def test_env_key_is_not_forwarded(self):
        with patch.dict(os.environ, OPENAI_API_KEY="not-for-third-parties"):
            self.assertEqual(self.read()["source"], "environment")
            self.save(endpoint="http://127.0.0.1:5114/v1")
            with self.library.db() as c:
                conf = self.library.preferences.read(c)
                self.assertFalse(self.library.preferences.client(conf).key)
            self.assertNotIn("not-for-third-parties", str(self.read()))

    def test_private_key_restored_replaced_and_removed(self):
        store = {}

        def fake_store(action, ref, key=""):
            if action == "put":
                store[ref] = key
            elif action == "get":
                return store[ref]
            else:
                del store[ref]

        with patch("backend.serials.credentials.Credentials._keychain", side_effect=fake_store):
            self.save(storage="keychain", key="private-api-token")
            self.restart()
            with self.library.db() as c:
                prefs = self.library.preferences
                self.assertEqual(prefs.resolve(prefs.read(c)), "private-api-token")
            self.save(storage="keychain", key="replacement")
            self.assertEqual(list(store.values()), ["replacement"])
            self.assertEqual(self.save(clearKey=True)["source"], "none")
            self.assertFalse(store)
            self.assertNotIn(b"private-api-token", self.path.read_bytes())

    def test_model_probe_and_role_selection(self):
        conf = self.save(
            endpoint="http://localhost:1234/v1",
            model="default",
            roles={"主笔": "fiction"},
            timeout=90,
            temperature=0.7,
        )
        with patch.object(
            Model, "send", return_value={"choices": [{"message": {"content": "OK"}}]}
        ) as send:
            self.assertEqual(self.http.post(self.url + "/test", json=conf).status_code, 200)
            self.assertNotIn("贞观", str(send.call_args))
            call = self.library.preferences.client(conf)
            call("主笔", "写作", {})
            self.assertEqual(send.call_args.args[1]["model"], "fiction")
            self.assertEqual(send.call_args.args[1]["temperature"], 0.7)
            call("总编", "提案", {})
            self.assertEqual(send.call_args.args[1]["model"], "default")
            self.assertEqual(call.timeout, 90)
        with patch.object(Model, "send", return_value={"data": [{"id": "m2"}, {"id": "m1"}]}):
            self.assertEqual(
                self.http.post(self.url + "/models", json=conf).get_json()["models"], ["m1", "m2"]
            )

    def test_reject_bad_values_without_changes(self):
        before = self.read()
        for fields in (
            {"endpoint": "file:///tmp/key"},
            {"endpoint": "http://example.org"},
            {"endpoint": "https://key@example.org/v1"},
            {"endpoint": "https://example.org/v1?key=hidden"},
            {"count": True},
            {"font": 90},
            {"revisions": -1},
            {"temperature": 3},
            {"model": " "},
            {"roles": {"作家": 5}},
            {"storage": "exposed", "key": "private"},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(
                    self.http.post(self.url, json={"version": 0, **fields}).status_code, 400
                )
        self.assertEqual(before, self.read())


if __name__ == "__main__":
    unittest.main()
