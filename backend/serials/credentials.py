"""Secret storage: process memory, macOS Keychain, or a DPAPI-protected file. Only opaque IDs go into SQLite."""

import base64
import ctypes as ct
import json
import os
import sys

from .workshop import WorkshopError


class _Blob(ct.Structure):
    _fields_ = [("cbData", ct.c_uint32), ("pbData", ct.POINTER(ct.c_ubyte))]


class Credentials:
    def __init__(self, path=None):
        self.memory = {}
        self.keychain = sys.platform == "darwin"
        # The file holds DPAPI blobs, which only the current Windows account can decrypt.
        self.file = path if sys.platform == "win32" else None

    def put(self, ref, mode, key):
        if mode == "session":
            self.memory[ref] = key
        elif mode == "file":
            self._file("put", ref, key)
        else:
            self._keychain("put", ref, key)

    def get(self, ref, mode):
        if mode == "session":
            return self.memory.get(ref, "")
        if mode == "file":
            return self._file("get", ref)
        return self._keychain("get", ref)

    def delete(self, ref, mode):
        if mode == "session":
            self.memory.pop(ref, None)
        elif mode == "file":
            self._file("delete", ref)
        else:
            self._keychain("delete", ref)

    def _dpapi(self, protect, data):
        crypt32 = ct.CDLL("crypt32", use_last_error=True)
        kernel32 = ct.WinDLL("kernel32", use_last_error=True)
        kernel32.LocalFree.argtypes = [ct.c_void_p]
        kernel32.LocalFree.restype = ct.c_void_p
        buffer = (ct.c_ubyte * len(data)).from_buffer_copy(data)
        source = _Blob(len(data), ct.cast(buffer, ct.POINTER(ct.c_ubyte)))
        target = _Blob()
        call = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        if not call(ct.byref(source), None, None, None, None, 0, ct.byref(target)):
            raise WorkshopError("无法加解密本机密钥，请检查当前系统账户或改用仅本次服务。")
        try:
            return ct.string_at(target.pbData, target.cbData)
        finally:
            kernel32.LocalFree(ct.cast(target.pbData, ct.c_void_p))

    def _file(self, action, ref, key=""):
        if not self.file:
            raise WorkshopError("此系统不支持加密的本机文件保存，请选仅本次服务。")
        try:
            data = {}
            if self.file.exists():
                data = json.loads(self.file.read_text(encoding="utf-8"))
            if action == "get":
                sealed = data.get(ref)
                if not sealed:
                    return ""
                try:
                    return self._dpapi(False, base64.b64decode(sealed)).decode("utf-8")
                except WorkshopError:
                    # Another Windows account or a damaged entry behaves like a missing key.
                    return ""
            if action == "put":
                data[ref] = base64.b64encode(self._dpapi(True, key.encode("utf-8"))).decode("ascii")
            else:
                data.pop(ref, None)
            if not data:
                self.file.unlink(missing_ok=True)
            else:
                tmp = self.file.with_name(self.file.name + ".tmp")
                tmp.write_text(json.dumps(data), encoding="utf-8")
                os.replace(tmp, self.file)
        except (OSError, ValueError):
            raise WorkshopError("无法读写本机密钥文件，请检查目录权限或改用仅本次服务。") from None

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
