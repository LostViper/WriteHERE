import os
import sys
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

    def test_file_key_is_encrypted_survives_restart_and_is_removed_on_clear(self):
        if sys.platform != "win32":
            self.skipTest("encrypted file storage relies on Windows DPAPI")
        self.save(endpoint="https://example.org/a", storage="file", key="local-secret")
        self.assertEqual(self.read()["source"], "file")
        self.assertNotIn(b"local-secret", self.path.read_bytes())
        sealed = self.path.with_name("credentials.json").read_bytes()
        self.assertNotIn(b"local-secret", sealed)
        self.restart()
        with self.library.db() as c:
            prefs = self.library.preferences
            self.assertEqual(prefs.resolve(prefs.read(c)), "local-secret")
        self.assertEqual(self.save(clearKey=True)["source"], "none")
        self.restart()
        self.assertEqual(self.read()["source"], "none")
        self.assertFalse(self.path.with_name("credentials.json").exists())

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

    def test_role_services_and_batch_default_are_isolated(self):
        saved = self.save(
            model="standard", endpoint="https://main.test/v1", key="main-credential",
            providers={"other": {"name": "乙", "endpoint": "https://other.test/v1",
                                 "model": "writer", "key": "other-credential"}},
            roles={"主笔": "novel", "总编": "plan", "试读": " "},
            roleProviders={"主笔": "other", "试读": "other"},
        )
        self.assertEqual(saved.get("roleProviders"), {"主笔": "other"})
        self.assertEqual(saved["providers"]["other"]["source"], "session")
        self.assertNotIn("credential", str(saved))
        self.assertNotIn("ref", saved["providers"]["other"])
        self.assertNotIn(b"other-credential", self.path.read_bytes())
        with self.library.db() as c:
            prefs = self.library.preferences
            call = prefs.client(prefs.read(c), "batch", "only-for-main")
        seen = []
        def send(client, path, data=None, timeout=None):
            seen.append((client.base, client.key, data["model"]))
            return {"choices": [{"message": {"content": "OK"}}]}
        with patch.object(Model, "send", send):
            for role in ("主笔", "总编", "试读"):
                call(role, "测试", {})
        self.assertEqual(seen, [
            ("https://other.test/v1", "other-credential", "novel"),
            ("https://main.test/v1", "only-for-main", "plan"),
            ("https://main.test/v1", "only-for-main", "batch"),
        ])
        self.save(roles={"主笔": ""})
        self.assertFalse(self.read()["roleProviders"])
        self.assertEqual(self.read()["providers"]["other"]["source"], "session")
        self.restart()
        self.assertEqual(self.read()["providers"]["other"]["source"], "none")

    def test_service_probe_uses_only_its_own_key_and_never_sends_a_chapter(self):
        provider = dict(name="乙", endpoint="https://second.test", model="candidate")
        conf = self.save(endpoint="https://first.test", key="first-secret",
                         providers={"svc": {**provider, "key": "second-secret"}},
                         roles={"主笔": "fiction"}, roleProviders={"主笔": "svc"})
        seen = []
        def send(client, path, data=None, timeout=None):
            seen.append((client.base, client.key, path, data))
            if path == "/models":
                return {"data": [{"id": "available"}]}
            return {"choices": [{"message": {"content": "OK"}}]}
        with patch.object(Model, "send", send):
            r = self.http.post(self.url + "/test", json={**conf, "testRole": "主笔"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(seen[-1][:2], ("https://second.test", "second-secret"))
            self.assertEqual(seen[-1][3]["model"], "fiction")
            self.assertNotIn("贞观", str(seen))
            data = {**conf, "targetProvider": "svc", "key": "unsaved-primary",
                    "providers": {"svc": {**provider, "key": "unsaved-secondary"}}}
            self.assertEqual(self.http.post(self.url + "/models", json=data).get_json()["models"], ["available"])
            self.assertEqual(seen[-1][:3], ("https://second.test", "unsaved-secondary", "/models"))
            data["providers"]["svc"] = {**provider, "endpoint": "http://localhost:2233/v1"}
            self.assertEqual(self.http.post(self.url + "/test", json=data).status_code, 200)
            self.assertEqual(seen[-1][:2], ("http://localhost:2233/v1", ""))
            self.assertEqual(self.read(), conf)
            chapter = self.library.detail("tang")["versions"][-1]["id"]
            payload = dict(chapter=chapter,source=chapter,paragraph=0,revision=self.library.detail("tang")["revision"],
                           settingsVersion=conf["version"])
            result = self.http.post("/api/serials/tang/rewrite", json=payload)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(seen[-1][:2], ("https://second.test", "second-secret"))
            self.assertEqual(seen[-1][3]["model"], "fiction")

    def test_default_provider_controls_unassigned_roles_and_batch(self):
        conf = self.save(
            model="root", endpoint="https://root.test/v1",
            providers={"svc": {"name": "DeepSeek", "endpoint": "https://deepseek.test/v1",
                               "model": "deepseek-chat", "key": "provider-secret"}},
            defaultProvider="svc", roles={"总编": "planner"},
        )
        with self.library.db() as c:
            prefs = self.library.preferences
            call = prefs.client(prefs.read(c))
            batch = prefs.client(prefs.read(c), "batch-model")
        seen = []
        def send(client, path, data=None, timeout=None):
            seen.append((client.base, client.key, data["model"]))
            return {"choices": [{"message": {"content": "OK"}}]}
        with patch.object(Model, "send", send):
            call("总编", "规划", {})
            call("试读", "试读", {})
            batch("试读", "试读", {})
        self.assertEqual(seen, [
            ("https://deepseek.test/v1", "provider-secret", "planner"),
            ("https://deepseek.test/v1", "provider-secret", "deepseek-chat"),
            ("https://deepseek.test/v1", "provider-secret", "batch-model"),
        ])
        catalog = self.http.get("/api/serials").get_json()
        self.assertEqual(catalog["model"], "deepseek-chat")
        self.assertEqual(catalog["provider"], "deepseek.test")
        response = self.http.post(self.url, json={"version": conf["version"], "providers": {}})
        self.assertEqual(response.status_code, 400)

    def test_temperature_falls_from_role_to_service_to_global(self):
        conf = self.save(
            model="root", endpoint="https://root.test/v1", temperature=0.7,
            providers={
                "hot": {"name": "甲", "endpoint": "https://hot.test/v1", "model": "hot-model",
                        "temperature": 0.3},
                "plain": {"name": "乙", "endpoint": "https://plain.test/v1", "model": "plain-model"},
            },
            roles={"主笔": "hot-model", "试读": "plain-model", "总编": "root"},
            roleProviders={"主笔": "hot", "试读": "plain"},
            roleTemperatures={"主笔": 1.1},
        )
        with self.library.db() as c:
            call = self.library.preferences.client(self.library.preferences.read(c))
        seen = []
        def send(client, path, data=None, timeout=None):
            seen.append((client.base, data["model"], data.get("temperature")))
            return {"choices": [{"message": {"content": "OK"}}]}
        with patch.object(Model, "send", send):
            for role in ("主笔", "试读", "总编"):
                call(role, "测试", {})
        self.assertEqual(seen, [
            ("https://hot.test/v1", "hot-model", 1.1),
            ("https://plain.test/v1", "plain-model", 0.7),
            ("https://root.test/v1", "root", 0.7),
        ])
        for bad in ({"roleTemperatures": {"作家": 1}}, {"roleTemperatures": {"总编": 3}},
                    {"providers": {"hot": {"name": "甲", "endpoint": "https://hot.test/v1",
                                           "temperature": "high"}}}):
            with self.subTest(bad=bad):
                self.assertEqual(
                    self.http.post(self.url, json={"version": self.read()["version"], **bad}).status_code,
                    400,
                )
        self.save(roles={"主笔": "", "试读": "plain-model", "总编": "root"})
        self.assertEqual(self.read()["roleTemperatures"], {})

    def test_remove_service_key_and_reject_dangling_roles(self):
        profile = dict(name="服务", endpoint="https://other.test/v1", model="another")
        conf = self.save(providers={"svc": {**profile, "key": "second-secret"}},
                         roles={"主笔": "different"}, roleProviders={"主笔": "svc"})
        for overrides in ({"providers": {}}, {"roleProviders": {"主笔":"unknown"}},
                          {"providers": {"svc": {**profile, "endpoint": "http://notlocal.test"}}},
                          {"providers": {"svc": {**profile, "key":"bad key"}}},
                          {"providers": {"__proto__": profile}}, {"roleProviders": {"未知角色":"svc"}}):
            with self.subTest(fields=list(overrides)):
                resp = self.http.post(self.url, json={"version":conf["version"], **overrides})
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(self.read(), conf)
        self.save(providers={"svc":{**profile, "clearKey":True}})
        self.assertFalse(self.library.preferences.secrets.memory)
        self.save(providers={}, roles={}, roleProviders={})
        self.assertEqual(self.read().get("providers"), {})

    def test_role_keychain_roundtrip_and_failure_never_falls_back(self):
        store = {}
        def keychain(op, ref, key=""):
            if op == "put":
                store[ref] = key
            elif op == "get":
                return store[ref]
            else:
                del store[ref]
        with patch("backend.serials.credentials.Credentials._keychain", side_effect=keychain):
            provider = dict(name="专用", model="writer", endpoint="https://other.test/v1")
            self.save(endpoint="http://localhost:2222/v1",
                      providers={"extra": {**provider, "storage":"keychain", "key":"credential-2"}},
                      roles={"主笔":"writer"}, roleProviders={"主笔":"extra"})
            self.restart()
            self.assertEqual(len(store), 1)
            with self.library.db() as c:
                prefs = self.library.preferences
                call = prefs.client(prefs.read(c))
            from backend.serials.workshop import WorkshopError
            with patch.object(Model, "send", side_effect=WorkshopError("不可用")) as send:
                with self.assertRaisesRegex(WorkshopError, "主笔"):
                    call("主笔", "写作", {})
                self.assertEqual(send.call_count, 1)
            self.save(providers={"extra": {**provider, "endpoint":"https://changed.test/v1"}})
            self.assertFalse(store)
            self.assertEqual(self.read()["providers"]["extra"]["source"], "none")


if __name__ == "__main__":
    unittest.main()
