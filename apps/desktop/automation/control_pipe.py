"""Windows 宿主控制管道。两个插件子进程均需在加载原生库和操作界面时响应宿主退出。"""
import ctypes
import msvcrt
import sys
from ctypes import wintypes

_peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
_peek.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                  ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]


def available():
    """返回可读取的字节数，EOF 返回 None。避免阻塞 CRT 的 stdin 锁影响 ONNX 等原生 DLL 的初始化。"""
    count = wintypes.DWORD()
    handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    if _peek(handle, None, 0, None, ctypes.byref(count), None):
        return count.value
    code = ctypes.get_last_error()
    if code in (109, 233):
        return None
    raise ctypes.WinError(code)
