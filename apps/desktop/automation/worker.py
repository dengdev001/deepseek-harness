"""预装插件的后台任务。父 Host 关闭管道即停止本次订阅，归档、向量索引及排程各自推进。"""
import ctypes
import json
import os
import sys
from threading import Event, Thread

import credentials
import control_pipe
import journal
import notes
from memory import Memory


def run():
    """数据库断线期间，事件仍在收件箱。下次连接成功后迁移并消费尚未提交的事件。"""
    stopped = Event()

    unavailable = Event()
    database = None
    encoder = None

    def parent_pipe():
        """宿主每个请求都有独立编号。只读已到达的管道数据，避免阻塞 Windows 的原生库加载。"""
        pending = bytearray()
        while not stopped.wait(0.04):
            count = control_pipe.available()
            if count is None:
                stopped.set()
                return
            # 数据库尚未连接时也要排空管道，否则宿主关闭后未读数据会遮住 EOF。
            if count:
                pending.extend(os.read(sys.stdin.fileno(), count))
            if database is not None or unavailable.is_set():
                while b"\n" in pending:
                    line, _, pending = pending.partition(b"\n")
                    request = json.loads(line)
                    try:
                        if database is None:
                            raise ConnectionError("数据库正在重连")
                        matches = notes.recall(database, request["workspace"], request["query"], encoder)
                        reply = {"id":request["id"], "matches":matches}
                    except Exception as error:
                        report("自动召回", error)
                        reply = {"id":request["id"], "failed":True}
                    try:
                        print(json.dumps(reply), flush=True)
                    except BrokenPipeError:
                        stopped.set()
                        return

    def report(label, error):
        """只输出错误类别；会话内容、连接串和参数留在本地存储中。"""
        print(f"{label}: {type(error).__name__}", file=sys.stderr, flush=True)

    def index(db, encoder_type, install):
        """模型准备和索引失败可独立重试。召回与索引共享一个只读推理会话。"""
        nonlocal encoder
        while not stopped.is_set():
            try:
                install()
                encoder = encoder_type()
                while not stopped.is_set():
                    if not db.index_one(encoder):
                        stopped.wait(2)
            except Exception as error:
                report("语义索引", error)
                stopped.wait(60)

    def schedule(db, desktop, runtime):
        """仅持锁者派发动作；用户演示期间交由技能面板持锁，避免两个消费者操作同一窗口。"""
        rt = runtime

        def confirm(target, step):
            """敏感操作显示原生确认框，默认选中拒绝。"""
            message = target["title"] + "\n" + json.dumps(step, ensure_ascii=False)
            return ctypes.windll.user32.MessageBoxW(None, message, "DeepSeek Harness · 确认操作", 0x124) == 6

        def watch():
            """即使正在读取窗口，F12 和父进程退出仍会阻止后续动作。"""
            while not stopped.wait(0.05):
                if desktop.user.GetAsyncKeyState(0x7B) & 0x8000 and not rt.stopped.is_set():
                    rt.stopped.set()
                    with db.connect() as c:
                        c.execute("UPDATE control_state SET paused=true WHERE singleton")
            rt.stopped.set()

        # UIA 的 COM apartment 属于当前执行线程，退出时在同一线程释放。
        with desktop.ui.UIAutomationInitializerInThread():
            Thread(target=watch, daemon=True).start()
            recovered = False
            while not stopped.wait(0.6):
                try:
                    with db.connect() as c:
                        if not c.execute("SELECT pg_try_advisory_lock(1820532102) AS ok").fetchone()["ok"]:
                            continue
                        if not recovered:
                            rt.recover()
                            recovered = True
                        if c.execute("SELECT paused FROM control_state WHERE singleton").fetchone()["paused"]:
                            continue
                        rt.stopped.clear()
                        job = db.claim()
                        if job:
                            rt.run_job(job, confirm)
                except Exception as error:
                    report("桌面排程", error)
                    stopped.wait(3)

    Thread(target=parent_pipe, daemon=True).start()
    ready = False
    while not stopped.is_set():
        try:
            if not ready:
                db = Memory(password=credentials.load())
                db.initialize()
                # 快速重启时优先归档上次退出前的陈述，让新会话首轮也能查到。
                journal.ingest(db)
                database = db
                # Windows 加载 UIA 和 ONNX 的原生 DLL 时须顺序初始化，避免两个加载线程互相等待。
                import desktop
                from runtime import Runtime
                from semantic import Encoder, install
                Thread(target=index, args=(db, Encoder, install), daemon=True).start()
                Thread(target=schedule, args=(db, desktop, Runtime(db)), daemon=True).start()
                ready = True
            if not journal.ingest(db):
                stopped.wait(1)
        except Exception as error:
            unavailable.set()
            report("记忆收件箱", error)
            stopped.wait(5)
