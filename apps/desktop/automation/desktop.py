"""Windows 目标发现、后台控件读取和操作。每次派发前重新解析窗口及控件。"""
import ctypes
import io
import json
import os
import re
import subprocess
import tempfile
from ctypes import wintypes as w
from pathlib import Path

import uiautomation as ui
from PIL import ImageGrab

import native

user = ctypes.WinDLL("user32", use_last_error=True)
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.restype = w.HANDLE
kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
kernel.CloseHandle.argtypes = [w.HANDLE]
ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def window_info(hwnd):
    """读取当前 HWND 的内核进程路径和标题，只列普通可访问、有标题的可见窗口。"""
    if not user.IsWindowVisible(hwnd):
        return None
    length = user.GetWindowTextLengthW(hwnd)
    if not length:
        return None
    title = ctypes.create_unicode_buffer(length + 1)
    user.GetWindowTextW(hwnd, title, len(title))
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    handle = kernel.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return None
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = w.DWORD(len(path))
        if not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            return None
        return dict(hwnd=hwnd, pid=pid.value, app=os.path.normcase(path.value), title=title.value)
    finally:
        kernel.CloseHandle(handle)


def windows():
    """列举可选目标的标识；此处不读取窗口内容。"""
    result = []

    @ENUM
    def collect(hwnd, _):
        """EnumWindows 回调持续枚举，直到操作系统返回最后一个窗口。"""
        target = window_info(hwnd)
        if target:
            result.append(target)
        return True

    if not user.EnumWindows(collect, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def current(target):
    """同句柄复用、标题变化和进程重启都需要由用户重新选择窗口。"""
    if window_info(target["hwnd"]) != target:
        raise RuntimeError("目标窗口已关闭或身份已变化，请重新选择")
    return ui.ControlFromHandle(target["hwnd"])


PRIVATE_FIELD = re.compile(r"password|passcode|api[ _-]?key|access[ _-]?token|secret|credential|密码|口令|密钥|令牌|验证码", re.I)


def protected(control):
    """密码模式以及明确命名的口令字段均视为私密；不通过读取其值来判断敏感性。"""
    return control.IsPassword or bool(PRIVATE_FIELD.search(control.AutomationId) or PRIVATE_FIELD.search(control.Name))


def locator(control):
    """以稳定的自动化 ID 优先匹配；同 ID 的多个控件在执行时报告歧义。"""
    identifier = control.AutomationId
    return {"type": control.ControlTypeName, "id": identifier,
            "name": "" if identifier or protected(control) else control.Name}


def read_controls(root):
    """保留层级、名称、定位符和可读取的值；密码控件不读取值和名称。"""
    rows = []
    for control, depth in ui.WalkControl(root, includeTop=True):
        private = protected(control)
        row = dict(locator=locator(control), depth=depth, protected=private)
        if not private:
            row["name"] = control.Name
            value = control.GetPattern(ui.PatternId.ValuePattern)
            if value:
                row["value"] = value.Value
        rows.append(row)
    return rows


def find_control(root, selector):
    """流程回放使用当前控件树解析选择器，拒绝缺失或重复匹配。"""
    matches = [control for control, _ in ui.WalkControl(root, includeTop=True) if locator(control) == selector]
    if len(matches) != 1:
        raise ValueError(f"定位符匹配 {len(matches)} 个控件，请重新演示")
    return matches[0]


def capture(target):
    """只抓取目标窗口原始图像，PNG 与 OCR 使用同一份字节。"""
    current(target)
    if user.IsIconic(target["hwnd"]):
        raise RuntimeError("窗口已最小化，恢复窗口后可截取图像")
    data = io.BytesIO()
    ImageGrab.grab(window=target["hwnd"]).save(data, format="PNG")
    return data.getvalue()


def recognize(image):
    """Windows PowerShell 提供系统 WinRT 投影；临时图像在处理完毕时移除。"""
    with tempfile.TemporaryDirectory(prefix="zbrain-ocr-") as folder:
        path = Path(folder) / "window.png"
        path.write_bytes(image)
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                               "-File", str(Path(__file__).with_name("ocr.ps1")), str(path)],
                              capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
        if proc.returncode:
            raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip())
        return json.loads(proc.stdout.decode("utf-8-sig"))


def demonstration(target):
    """显式演示模式中辨认鼠标所在的目标窗口控件。仅采集目标应用的动作。"""
    root = current(target)
    x, y = ui.GetCursorPos()
    hit = ui.ControlFromPoint(x, y)
    if not hit or hit.GetTopLevelControl().NativeWindowHandle != target["hwnd"] or protected(hit):
        return None
    if hit.GetPattern(ui.PatternId.InvokePattern):
        return {"op": "invoke", "selector": locator(hit)}
    box = root.BoundingRectangle
    if not (box.left <= x < box.right and box.top <= y < box.bottom):
        return None
    return {"op": "click", "point": [min(999, (x-box.left)*1000//box.width()),
                                      min(999, (y-box.top)*1000//box.height())]}


def apply_step(target, step, check, trace):
    """优先走后台 UIA 模式；窗口、按键及坐标操作交给 Harness 官方原生提供方。"""
    root = current(target)
    op = step["op"]
    if op in ("invoke", "value"):
        control = find_control(root, step["selector"])
        if protected(control):
            raise ValueError("受保护控件请由用户手动输入")
        pattern = control.GetPattern(ui.PatternId.InvokePattern if op == "invoke" else ui.PatternId.ValuePattern)
        if not pattern:
            raise ValueError("该控件未提供请求的 UI Automation 模式")
        check()
        if op == "invoke":
            pattern.Invoke()
        else:
            pattern.SetValue(step["value"])
        return {"provider": "Windows UI Automation", "dispatched": True}
    return native.execute(target["app"], target["title"], target["hwnd"], op, step.get("key", step.get("point")), check,
                          record_history=not step.get("private", False), parent_trace=trace)
