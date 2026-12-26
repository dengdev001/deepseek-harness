"""官方 CUA stdio 客户端。只向已选窗口发送界面支持的操作；参数通过 JSON 字面量传递。"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

def harness_root():
    """源码版及仓库内的目录发行版自动寻找同一份 Harness；外置部署可指定源码目录。"""
    if os.getenv("ZBRAIN_HARNESS_ROOT"):
        return Path(os.environ["ZBRAIN_HARNESS_ROOT"])
    start = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()
    for folder in start.parents:
        if (folder / "apps/cli/lib/bin.js").is_file():
            return folder
    raise FileNotFoundError("请编译 Harness，或设置 ZBRAIN_HARNESS_ROOT 指向已构建的项目根目录")


def execute(app, title, hwnd, operation, argument, check, record_history=True, parent_trace=None):
    """独立连接隔离每次执行，在官方窗口清单再次核对句柄和标题，避免操作同名应用的另一窗口。"""
    # 安装版通过 Electron 的 Node 模式运行随包的官方 CLI；源码测试使用已编译的仓库 CLI。
    if "ZBRAIN_DESKTOP_CLI" in os.environ:
        root = Path(__file__).resolve().parent
        command = [os.environ["ZBRAIN_DESKTOP_EXECUTABLE"], "--expose-internals", os.environ["ZBRAIN_DESKTOP_CLI"]]
    else:
        root = harness_root()
        command = ["node", str(root / "apps/cli/lib/bin.js")]
    env = {**os.environ, "DSH_CUA_CONSENT": "allow",
           "DSH_HOME": os.getenv("HARNESS_MEMORY_CUA_HOME") or str(Path(os.environ["LOCALAPPDATA"]) / "ZBrain/cua-home")}
    if parent_trace:
        env["HARNESS_MEMORY_PARENT_TRACE"] = str(parent_trace)
    env.pop("PGPASSWORD", None)
    if "ZBRAIN_DESKTOP_CLI" in os.environ:
        env["ELECTRON_RUN_AS_NODE"] = "1"
    # 应用路径、标题和按键均为数据。程序模板由本模块固定，不接受自定义脚本。
    prefix = ("var app = await cua.getApp(" + json.dumps(app) + ");"
              "var targets = (await app.getWindows()).filter(w => w.title === " + json.dumps(title) +
              " && w.windowId === " + json.dumps(str(hwnd)) + ");"
              "if (targets.length !== 1) throw Error('目标窗口已经变化');"
              "var win = await app.getWindow(targets[0].windowId);")
    actions = {
        "show": "await win.show()",
        "key": "await win.pressKey(" + json.dumps(argument) + ")",
        "click": "(await win.getAccessibilityTree(), await win.click(" + json.dumps(argument) + ", {normalized:true}))",
    }
    code = prefix + "var result = " + actions[operation] + ";inspect(JSON.stringify(result));"
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                                      "clientInfo": {"name": "zbrain", "version": "1"}}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {"name": "cua_run_code",
            "arguments": {"code": code, "description": "ZBrain 桌面操作", "timeoutMs": 30000}}},
    ]
    # 保持 stdin 打开直到服务返回结果，启动和执行共用超时；超时终止本次创建的子进程树。
    # 隐私步骤仅由上层保存执行事实，辅助会话不投递按键和窗口内容。
    overlay = ["--patch", str(Path(__file__).with_name("journal.cordis.yml"))] if record_history else []
    proc = subprocess.Popen([*command, "--profile", "cua-mcp", *overlay], cwd=root, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW)
    messages = queue.Queue()

    def receive():
        """独占 stdout，逐帧交给调用线程处理，EOF 解除等待。"""
        try:
            for line in proc.stdout:
                messages.put(json.loads(line))
        finally:
            messages.put(None)

    reader = threading.Thread(target=receive, daemon=True)
    reader.start()
    try:
        for request in requests:
            check()
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", **request}) + "\n")
            proc.stdin.flush()
            if "id" not in request:
                continue
            end = time.monotonic() + 90
            while True:
                try:
                    reply = messages.get(timeout=0.25)
                except queue.Empty:
                    check()
                    if time.monotonic() >= end:
                        raise TimeoutError("等待官方 CUA 超时")
                    continue
                if reply is None:
                    raise RuntimeError("官方 cua-mcp 已退出，请检查 Node 和 apps/cli/lib/bin.js")
                if reply.get("id") == request["id"]:
                    break
            if "error" in reply:
                raise RuntimeError(str(reply["error"]))
        result = reply["result"]
        if result.get("isError"):
            raise RuntimeError(" ".join(item.get("text", "") for item in result["content"]))
        texts = [item["text"] for item in result["content"] if item["type"] == "text"]
        if not texts or not json.loads(texts[0]).get("dispatched"):
            raise RuntimeError(f"CUA 未派发操作：{texts}")
        return result
    except BaseException:
        # 确认取消、窗口变化或超时时终止本次连接的进程树，阻断仍在准备的输入。
        if proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        raise
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            proc.wait(timeout=5)
        reader.join(timeout=1)
        proc.stdout.close()
