"""Native macOS Keychain access. Only opaque, app-created item IDs go into SQLite."""

import ctypes as ct
import sys

from .workshop import WorkshopError


class Credentials:
    def __init__(self):
        self.memory = {}
        self.keychain = sys.platform == "darwin"

    def put(self, ref, mode, key):
        if mode == "session":
            self.memory[ref] = key
        else:
            self._keychain("put", ref, key)

    def get(self, ref, mode):
        if mode == "session":
            return self.memory.get(ref, "")
        return self._keychain("get", ref)

    def delete(self, ref, mode):
        if mode == "session":
            self.memory.pop(ref, None)
        else:
            self._keychain("delete", ref)

    def _keychain(self, action, ref, key=""):
        if not self.keychain:
            raise WorkshopError("此系统不支持 macOS 钥匙串，请选仅本次服务。")
        security = ct.CDLL("/System/Library/Frameworks/Security.framework/Security")
        core = ct.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        service, account = b"WriteHERE.studio", ref.encode("ascii")
        args = (None, len(service), service, len(account), account)
        if action == "put":
            secret = key.encode("utf-8")
            status = security.SecKeychainAddGenericPassword(*args, len(secret), secret, None)
            if not status:
                return
        else:
            length, secret, item = ct.c_uint32(), ct.c_void_p(), ct.c_void_p()
            try:
                output = (
                    (ct.byref(length), ct.byref(secret), None)
                    if action == "get"
                    else (None, None, ct.byref(item))
                )
                status = security.SecKeychainFindGenericPassword(*args, *output)
                if not status:
                    if action == "get":
                        return ct.string_at(secret, length.value).decode("utf-8")
                    status = security.SecKeychainItemDelete(item)
                if action == "delete" and status in (0, -25300):
                    return
            finally:
                if secret:
                    security.SecKeychainItemFreeContent(None, secret)
                if item:
                    core.CFRelease(item)
        raise WorkshopError(f"无法访问钥匙串（{status}）。请检查授权或改用仅本次服务。")
