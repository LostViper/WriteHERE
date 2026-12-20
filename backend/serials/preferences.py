"""Validated, library-wide preferences. Never persist credentials in book snapshots."""

import json
import re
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
        providers={},
        roleProviders={},
        defaultProvider="",
        roleTemperatures={},
        temperature=None,
    )


def temperature(value, label):
    if value is not None and (type(value) not in (int, float) or not 0 <= value <= 2):
        raise WorkshopError(f"{label}须为 0 至 2 的数值或留空。")
    return value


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
    temperature(conf["temperature"], "温度")
    if not isinstance(conf["guide"], str) or len(conf["guide"]) > 2000:
        raise WorkshopError("通用写作要求最多 2000 字。")
    if type(conf["autoStyle"]) is not bool:
        raise WorkshopError("请检查文风学习开关。")
    if not isinstance(conf["roles"], dict) or not set(conf["roles"]) <= set(ROLE_NAMES):
        raise WorkshopError("请检查角色分工。")
    conf["roles"] = {k: short(v, "角色模型") for k, v in conf["roles"].items() if short(v, "角色模型")}
    providers = conf["providers"]
    if not isinstance(providers, dict):
        raise WorkshopError("请检查模型服务列表。")
    conf["providers"] = {}
    for pid, raw in providers.items():
        if (not isinstance(pid, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", pid)
                or pid in ("constructor", "prototype", "default") or not isinstance(raw, dict)):
            raise WorkshopError("模型服务标识无效。")
        name = short(raw.get("name", ""), "服务名称", 60)
        if not name or name == "默认服务" or any(p["name"] == name for p in conf["providers"].values()):
            raise WorkshopError("各服务名称不能为空或重复。")
        conf["providers"][pid] = {
            "name": name,
            "endpoint": endpoint(raw.get("endpoint", "")),
            "model": short(raw.get("model", ""), "服务模型"),
            "temperature": temperature(raw.get("temperature"), "服务温度"),
        }
    default_provider = conf["defaultProvider"]
    if not isinstance(default_provider, str) or (
        default_provider and default_provider not in conf["providers"]
    ):
        raise WorkshopError("请选择一个仍然可用的默认服务。")
    choices = conf["roleProviders"]
    if not isinstance(choices, dict) or not set(choices) <= set(ROLE_NAMES):
        raise WorkshopError("请检查角色对应的服务。")
    conf["roleProviders"] = {}
    for role, pid in choices.items():
        if not isinstance(pid, str):
            raise WorkshopError("请检查角色对应的服务。")
        if pid and role in conf["roles"]:
            if pid not in conf["providers"]:
                raise WorkshopError(f"请为{role}选择可用服务，或清空角色模型。")
            conf["roleProviders"][role] = pid
    role_temperatures = conf["roleTemperatures"]
    if not isinstance(role_temperatures, dict) or not set(role_temperatures) <= set(ROLE_NAMES):
        raise WorkshopError("请检查角色温度。")
    conf["roleTemperatures"] = {
        role: temperature(value, "角色温度")
        for role, value in role_temperatures.items()
        if role in conf["roles"]
    }
    return conf


def credential(target, previous, raw):
    """Only the same service ID and normalized URL can retain a stored key."""
    key = short(raw.get("key", ""), "API Key", 2048)
    if key and (not key.isascii() or any(ch.isspace() for ch in key)):
        raise WorkshopError("API Key 只能包含非空白的 ASCII 字符。")
    if key and raw.get("storage", "session") not in ("keychain", "session", "file"):
        raise WorkshopError("密钥保存方式无效。")
    if (not key and not raw.get("clearKey") and previous.get("ref")
            and target["endpoint"] == previous["endpoint"]):
        target.update(ref=previous["ref"], mode=previous["mode"])
    return key


def stored_refs(conf):
    return {p["ref"]: p["mode"] for p in (conf, *conf["providers"].values()) if p.get("ref")}


class Preferences:
    def __init__(self, path=None):
        self.secrets = Credentials(path)

    def read(self, c):
        row = c.execute("SELECT data FROM preferences WHERE id=1").fetchone()
        return {**defaults(), "version": 0, **(json.loads(row[0]) if row else {})}

    @staticmethod
    def env_key(address):
        return (key_from_env() or "") if address == defaults()["endpoint"] else ""

    def public_service(self, service, primary=False):
        saved = service.copy()
        ref = saved.pop("ref", None)
        mode = saved.pop("mode", None)
        if mode in ("session", "file") and not self.secrets.get(ref, mode):
            mode = None
        address = service["endpoint"]
        source = mode or ("environment" if primary and self.env_key(address) else "none")
        local = urlsplit(address).hostname in ("localhost", "127.0.0.1", "::1")
        return dict(
            **saved,
            source=source,
            configured=source != "none" or local
            or (primary and address == defaults()["endpoint"] and settings()["configured"]),
        )

    def public(self, conf):
        data = self.public_service(conf, primary=True)
        data["providers"] = {pid: self.public_service(p) for pid, p in conf["providers"].items()}
        return dict(**data, keychain=self.secrets.keychain, file=bool(self.secrets.file),
                    roleNames=ROLE_NAMES, defaults=defaults())

    def resolve(self, conf, override="", *, primary=True):
        if override:
            return override
        if conf.get("ref"):
            key = self.secrets.get(conf["ref"], conf["mode"])
            if key:
                return key
        return self.env_key(conf["endpoint"]) if primary else ""

    def candidate(self, old, data):
        if data.get("version") != old["version"]:
            raise WorkshopError("设置已在其他页面更改，请刷新后再试。")
        conf = validate(data, old)
        key = credential(conf, old, data)
        for pid, profile in conf["providers"].items():
            credential(profile, old["providers"].get(pid, {}), data.get("providers", {}).get(pid, {}))
        return conf, key

    def save(self, c, data):
        old = self.read(c)
        conf, _ = self.candidate(old, data)
        created = {}
        try:
            for pid, profile in [("", conf), *conf["providers"].items()]:
                raw = data.get("providers", {}).get(pid, {}) if pid else data
                key = raw.get("key", "").strip()
                if key:
                    mode = raw.get("storage", "session")
                    ref = uuid.uuid4().hex
                    self.secrets.put(ref, mode, key)
                    created[ref] = mode
                    profile.update(ref=ref, mode=mode)
            conf["version"] = old["version"] + 1
            c.execute("INSERT OR REPLACE INTO preferences(id,data) VALUES(1,?)", (dump(conf),))
            c.commit()
        except Exception:
            for ref, mode in created.items():
                self.secrets.delete(ref, mode)
            raise
        for ref, mode in (stored_refs(old).items() - stored_refs(conf).items()):
            self.secrets.delete(ref, mode)
        return self.public(conf)

    def service(self, conf, pid, model, key=""):
        pid = pid or conf.get("defaultProvider", "")
        if not pid:
            return Model(model or conf["model"], self.resolve(conf, key), conf)
        if pid not in conf["providers"]:
            raise WorkshopError("找不到指定的模型服务。")
        p = conf["providers"][pid]
        return Model(model or p["model"] or conf["model"], self.resolve(p, key, primary=False),
                     {**p, "roles": conf["roles"], "timeout": conf["timeout"],
                      "roleTemperatures": conf["roleTemperatures"],
                      "temperature": p["temperature"] if p["temperature"] is not None
                      else conf["temperature"]})

    def probe(self, old, data, *, listing=False):
        conf, key = self.candidate(old, data)
        role = data.get("testRole")
        if role is not None and role not in ROLE_NAMES:
            raise WorkshopError("请检查测试角色。")
        pid = (conf["roleProviders"].get(role, "") or conf.get("defaultProvider", "")) if role else data.get("targetProvider", "")
        if not isinstance(pid, str) or (pid and pid not in conf["providers"]):
            raise WorkshopError("请选择有效的模型服务。")
        if pid:
            key = data.get("providers", {}).get(pid, {}).get("key", "").strip()
        profile = conf["providers"][pid] if pid else conf
        model = conf["roles"].get(role, profile["model"])
        if not listing and not model:
            raise WorkshopError("请先填写要测试的模型名称。")
        return self.service(conf, pid, model, key)

    def client(self, conf, model="", key=""):
        # Freeze all selected transports before starting the background job.
        default = self.service(conf, "", model, key)
        clients = {}
        for role, pid in conf["roleProviders"].items():
            if pid not in clients:
                clients[pid] = self.service(conf, pid, conf["roles"][role])
            default.routes[role] = clients[pid]
        return default

    def writer(self, conf, key=""):
        pid = conf["roleProviders"].get("主笔", "")
        if pid and key:
            raise WorkshopError("主笔使用独立服务，请在工坊设置中为该服务填写密钥。")
        return self.service(conf, pid, conf["roles"].get("主笔", ""), key)
