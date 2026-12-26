"""原生管理窗口的本机请求。每个命令读取一个 JSON 对象，标准输出只返回其结果。"""
import base64
import json
import sys

import credentials
import journal
from archive import export_memory, import_memory
from memory import Memory


def handle(db, request):
    """分页列表省略大字段；详情按需取原文。删除和 ZIP 读写仅由 Electron 用户界面调用。"""
    action = request["action"]
    if action == "list":
        return db.search(query=request.get("query", ""), trace=request.get("trace") or None,
                         before=request.get("before"), limit=51)
    if action == "export":
        while journal.ingest(db, wait=True):
            pass
        with db.connect() as c:
            pending = c.execute("SELECT count(*) AS count FROM pending_files").fetchone()["count"]
        return {**export_memory(db, request["path"]), "pending": pending}
    if action == "import":
        return import_memory(db, request["path"])
    if action == "detail":
        row = db.detail(int(request["id"]))
        if not row:
            raise ValueError("记录已删除，请刷新列表")
        detail = {key: row[key] for key in ("id","trace","kind","app","occurred_at","body","blob","mime")}
        if row["image"] is not None:
            detail["bytes"] = len(row["image"])
            if row["mime"] in ("image/png", "image/jpeg", "image/webp", "image/gif"):
                detail["image"] = "data:" + row["mime"] + ";base64," + base64.b64encode(row["image"]).decode("ascii")
        return detail
    if action == "delete":
        event_id = int(request["id"])
        with db.connect() as c:
            # 与消费收件箱的连接串行；移除尚待补录的本事件附件，保留防重放凭证。
            c.execute("SELECT pg_advisory_xact_lock(1820532103)")
            row = c.execute("SELECT blob,trace,kind,body FROM events WHERE id=%s FOR UPDATE", (event_id,)).fetchone()
            if not row:
                return {"removed": 0}
            if row["kind"].startswith("会话 · ") and "sequence" in row["body"]:
                c.execute("DELETE FROM pending_files WHERE trace=%s AND seq=%s", (row["trace"], row["body"]["sequence"]))
            c.execute("DELETE FROM passages WHERE event_id=%s", (event_id,))
            c.execute("DELETE FROM events WHERE id=%s", (event_id,))
            if row["blob"]:
                c.execute("""DELETE FROM blobs WHERE digest=%s
                             AND NOT EXISTS (SELECT 1 FROM events WHERE blob=%s)""", (row["blob"], row["blob"]))
        return {"removed": 1}
    raise ValueError("未知记忆管理操作")


def main():
    """受信父进程通过匿名管道传入选择的文件路径。数据库密码经过实际连接验证后保存在 DPAPI。"""
    try:
        request = json.load(sys.stdin)
        configuring = request.get("action") == "configure"
        db = Memory(password=request["password"] if configuring else credentials.load())
        db.initialize()
        if configuring:
            credentials.save(request["password"])
            result = True
        else:
            result = handle(db, request)
        reply = {"ok": True, "data": result}
    except Exception as error:
        reply = {"ok": False, "error": str(error)}
    print(json.dumps(reply, default=str))
