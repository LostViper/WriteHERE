"""Validated, library-wide preferences. Never persist credentials in book snapshots."""

import json
import uuid
from urllib.parse import urlsplit

from .workshop import ROLES, WorkshopError, dump, settings, key_from_env, Model
from .credentials import Credentials

ROLE_NAMES = list(dict.fromkeys(role for role, _ in ROLES.values()))
LIMITS = {
    "count": (1, 10),
    "length": (800, 6000),
    "timeout": (10, 600),
    "revisions": (0, 3),
    "font": (15, 25),
    "spacing": (15, 25),
}


def defaults():
    conf = settings()
    return dict(
        model=conf["model"],
        endpoint=endpoint(conf["endpoint"]),
        count=3,
        length=2500,
        timeout=180,
        revisions=2,
        font=18,
        spacing=20,
        guide="",
        autoStyle=True,
        roles={},
        temperature=None,
    )


def short(value, label, size=200):
    if not isinstance(value, str) or len(value) > size or any(ord(ch) < 32 for ch in value):
        raise WorkshopError(f"{label} 含无效字符或过长。")
    return value.strip()


def endpoint(value):
    value = short(value, "接口地址", 500).rstrip("/")
    value = value.removesuffix("/chat/completions").rstrip("/")
    try:
        url = urlsplit(value)
        host = url.hostname
        local = host in ("127.0.0.1", "localhost", "::1")
        if (
            not host
            or url.username is not None
            or url.query
            or url.fragment
            or url.port == 0
            or "\\" in value
            or not value.isascii()
            or any(c.isspace() for c in value)
            or (url.scheme != "https" and not (local and url.scheme == "http"))
        ):
            raise ValueError
    except ValueError:
        raise WorkshopError(
            "请输入 HTTPS 接口地址，不带账号或查询参数。本机服务也可用 HTTP。"
        ) from None
    return value


def validate(data, current):
    conf = {k: data.get(k, current[k]) for k in defaults()}
    conf["endpoint"] = endpoint(conf["endpoint"])
    conf["model"] = short(conf["model"], "模型名称")
    if not conf["model"]:
        raise WorkshopError("请填写默认模型。")
    for k, (lo, hi) in LIMITS.items():
        if type(conf[k]) is not int or not lo <= conf[k] <= hi:
            raise WorkshopError(f"{k} 应为 {lo} 至 {hi} 的整数。")
    temp = conf["temperature"]
    if temp is not None and (type(temp) not in (int, float) or not 0 <= temp <= 2):
        raise WorkshopError("温度须为 0 至 2 的数值或留空。")
    if not isinstance(conf["guide"], str) or len(conf["guide"]) > 2000:
        raise WorkshopError("通用写作要求最多 2000 字。")
    if type(conf["autoStyle"]) is not bool:
        raise WorkshopError("请检查文风学习开关。")
    if not isinstance(conf["roles"], dict) or not set(conf["roles"]) <= set(ROLE_NAMES):
        raise WorkshopError("请检查角色分工。")
    conf["roles"] = {k: short(v, "角色模型") for k, v in conf["roles"].items() if short(v, "角色模型")}
    return conf


class Preferences:
    def __init__(self):
        self.secrets = Credentials()

    def read(self, c):
        row = c.execute("SELECT data FROM preferences WHERE id=1").fetchone()
        return {**defaults(), "version": 0, **(json.loads(row[0]) if row else {})}

    @staticmethod
    def env_key(address):
        return (key_from_env() or "") if address == defaults()["endpoint"] else ""

    def public(self, conf):
        saved = conf.copy()
        ref = saved.pop("ref", None)
        mode = saved.pop("mode", None)
        if mode == "session" and not self.secrets.get(ref, mode):
            mode = None
        address = conf["endpoint"]
        source = mode or ("environment" if self.env_key(address) else "none")
        local = urlsplit(address).hostname in ("localhost", "127.0.0.1", "::1")
        return dict(
            **saved,
            source=source,
            keychain=self.secrets.keychain,
            roleNames=ROLE_NAMES,
            configured=source != "none"
            or local
            or (address == defaults()["endpoint"] and settings()["configured"]),
            defaults=defaults(),
        )

    def resolve(self, conf, override=""):
        if override:
            return override
        if conf.get("ref"):
            key = self.secrets.get(conf["ref"], conf["mode"])
            if key:
                return key
        return self.env_key(conf["endpoint"])

    def candidate(self, old, data):
        if data.get("version") != old["version"]:
            raise WorkshopError("设置已在其他页面更改，请刷新后再试。")
        conf = validate(data, old)
        key = short(data.get("key", ""), "API Key", 2048)
        if key and (not key.isascii() or any(ch.isspace() for ch in key)):
            raise WorkshopError("API Key 只能包含非空白的 ASCII 字符。")
        if (
            not key
            and not data.get("clearKey")
            and conf["endpoint"] == old["endpoint"]
            and old.get("ref")
        ):
            conf.update(ref=old["ref"], mode=old["mode"])
        return conf, key

    def save(self, c, data):
        old = self.read(c)
        conf, key = self.candidate(old, data)
        if key:
            mode = data.get("storage", "session")
            if mode not in ("keychain", "session"):
                raise WorkshopError("密钥保存方式无效。")
            ref = uuid.uuid4().hex
            self.secrets.put(ref, mode, key)
            conf.update(ref=ref, mode=mode)
        conf["version"] = old["version"] + 1
        try:
            c.execute("INSERT OR REPLACE INTO preferences(id,data) VALUES(1,?)", (dump(conf),))
            if old.get("ref") and conf.get("ref") != old["ref"]:
                self.secrets.delete(old["ref"], old["mode"])
        except Exception:
            if key:
                self.secrets.delete(ref, mode)
            raise
        return self.public(conf)

    def client(self, conf, model="", key=""):
        return Model(model or conf["model"], self.resolve(conf, key), conf)
