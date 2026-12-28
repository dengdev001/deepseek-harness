"""将装有长期记忆插件的会话消息、工具参数、结果和附件导入 PostgreSQL，断线或崩溃后可重放收件箱。"""
import hashlib
import json
import mimetypes
import os
import re
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5
from psycopg.types.json import Jsonb

import notes

DIGEST = re.compile(r"sha256:([0-9a-f]{64})")


def references(value):
    """只识别有内容摘要的 Harness 附件卡片，不访问聊天或工具正文中的任意路径。"""
    if isinstance(value, dict):
        digest = DIGEST.fullmatch(str(value.get("attachmentId", "")))
        if digest and (isinstance(value.get("mediaType"), str) or isinstance(value.get("name"), str)):
            yield digest[1], value
        for item in value.values():
            yield from references(item)
    elif isinstance(value, list):
        for item in value:
            yield from references(item)


def import_files(db, c):
    """每个附件单独提交。文件暂缺时写明原因并延后重试，后续事件及可用附件照常入库。"""
    pending = c.execute("SELECT * FROM pending_files WHERE next_attempt<=now() ORDER BY next_attempt LIMIT 100").fetchall()
    for row in pending:
        ref, digest = row["ref"], row["digest"]
        key = (row["trace"],row["seq"],digest)
        root = Path(row["source_home"])/"attachments"/"v1"
        candidates = [root/kind/digest[:2]/digest for kind in ("objects","file-objects")]
        info = {"sequence":row["seq"],"reference":ref}
        if "name" in ref:
            info["name"] = ref["name"]
        try:
            source = next((p for p in candidates if p.is_file()), None)
            if not source:
                raise FileNotFoundError("原始附件暂不可读")
            content = source.read_bytes()
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError("附件内容与引用的摘要不一致")
        except (OSError, ValueError) as error:
            reason = str(error)
            if reason != row["last_error"]:
                db.write(c,row["trace"],"Harness","附件待补录",{**info,"reason":reason})
            c.execute("""UPDATE pending_files SET last_error=%s, next_attempt=now()+interval '1 minute'
                         WHERE (trace,seq,digest)=(%s,%s,%s)""",(reason,*key))
        else:
            media = ref.get("mediaType") or mimetypes.guess_type(ref["name"])[0] or "application/octet-stream"
            if media.startswith("text/") or media == "application/json":
                try:
                    info["text"] = content.decode("utf-8-sig")
                except UnicodeDecodeError:
                    info["encoding"] = "非 UTF-8，保留原始文件"
            db.write(c,row["trace"],"Harness","会话附件",info,content,media)
            c.execute("DELETE FROM pending_files WHERE (trace,seq,digest)=(%s,%s,%s)",key)
        c.commit()


def ingest(db, folder=None, wait=False):
    """唯一来源键与业务记录同事务写入；提交后才移除收件箱文件，重复导入不会制造第二条记录。"""
    folder = Path(folder or os.getenv("ZBRAIN_INBOX") or Path(os.environ["LOCALAPPDATA"])/"ZBrain/studio/inbox")
    # 并发的 MCP 客户端或工作台可能同时刷新收件箱，数据库事务锁限定每批只有一个消费者。
    with db.connect() as c:
        # 用户导出时等待正在消费的事务，以完整纳入点击导出前已收到的本地事件。
        if wait:
            c.execute("SELECT pg_advisory_lock(1820532103)")
        elif not c.execute("SELECT pg_try_advisory_lock(1820532103) AS ok").fetchone()["ok"]:
            return 0
        paths = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime_ns)
        consumed = []
        for path in paths[:150]:
            packet = json.loads(path.read_bytes())
            home = Path(packet["home"])
            event, session = packet["event"], packet["session"]
            trace = uuid5(NAMESPACE_URL, f"zbrain:{home}:{session}")
            if "receipt" in packet:
                # 技能回放通过独立 CUA 子会话执行，原生步骤沿用父任务时间线。
                if packet.get("parentTrace"):
                    trace = UUID(packet["parentTrace"])
                claim = c.execute("""INSERT INTO native_receipts(receipt) VALUES (%s)
                                     ON CONFLICT DO NOTHING RETURNING seq""", (packet["receipt"],)).fetchone()
                if claim is None:
                    consumed.append(path)
                    continue
                origin = (trace, -claim["seq"])
            else:
                origin = (trace, int(event["seq"]))
            claim = c.execute("""INSERT INTO harness_events(trace,seq) VALUES (%s,%s)
                                 ON CONFLICT DO NOTHING RETURNING seq""",origin).fetchone()
            if claim:
                note = {"session":session,"sequence":origin[1],"event":event}
                # 以 Host 解析的目录定位项目，绝不读取消息正文中声称的目录。
                if packet.get("workspace"):
                    note["workspace"] = packet["workspace"]
                event_id = db.write(c, trace, "Harness", "会话 · "+event["type"], note)
                if event["type"] == "user/message":
                    notes.learn(c, event_id, event["data"], packet.get("workspace"), event["time"])
                c.execute("UPDATE events SET occurred_at=to_timestamp(%s) WHERE id=%s", (event["time"]/1000, event_id))
                for digest, ref in dict(references(event)).items():
                    c.execute("""INSERT INTO pending_files(trace,seq,digest,source_home,ref)
                                 VALUES (%s,%s,%s,%s,%s)""", (*origin,digest,str(home),Jsonb(ref)))
            consumed.append(path)
        # 确保事务在删除文件前提交。删除时另一消费者可能已领取同一份已落库文件。
        c.commit()
        for path in consumed:
            path.unlink(missing_ok=True)
        import_files(db,c)
    return len(consumed)
