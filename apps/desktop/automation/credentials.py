"""用 Windows 当前用户 DPAPI 保存专用数据库凭据。明文只在本进程内用于建立连接。"""
import ctypes
import os
from ctypes import wintypes
from pathlib import Path
from tempfile import NamedTemporaryFile

PATH = Path(os.environ["LOCALAPPDATA"]) / "ZBrain/studio/postgres.dpapi"


class Blob(ctypes.Structure):
    """Win32 DATA_BLOB 的长度和缓冲区。"""
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def transform(data, encrypt):
    """当前用户域和禁用交互标志确保无桌面提示；系统返回的内存必须由 LocalFree 释放。"""
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    target = Blob()
    api = ctypes.WinDLL("crypt32", use_last_error=True)
    action = api.CryptProtectData if encrypt else api.CryptUnprotectData
    if not action(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(target.data)


def save(password):
    """数据库连接验证成功后保存密码；替换前写完临时文件。"""
    PATH.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=PATH.parent, delete=False) as handle:
        handle.write(transform(password.encode("utf-8"), True))
        temp = Path(handle.name)
    temp.replace(PATH)


def load():
    """环境变量或 pgpass 可用于开发及测试；用户保存的 DPAPI 密码只在本机解密。"""
    if "PGPASSWORD" in os.environ or not PATH.exists():
        return None
    return transform(PATH.read_bytes(), False).decode("utf-8")
