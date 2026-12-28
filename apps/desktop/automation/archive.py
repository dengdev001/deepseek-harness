"""长期记忆的版本化交换格式。归档只含事件和原始附件；权限、密码、任务队列均属于当前设备。"""
import hashlib
import json
import re
import tempfile
from pathlib import Path
from uuid import UUID
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

import notes

FORMAT = {"format": "deepseek-harness-memory", "version": 1}
DIGEST = re.compile(r"[0-9a-f]{64}")


def export_memory(db, destination):
    """使用同一数据库快照导出；压缩包关闭并成功落盘后才替换用户选择的目标。"""
    destination = Path(destination)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
        output = Path(temporary.name)
    try:
        records = attachments = 0
        with db.connect() as c, ZipFile(output, "w", ZIP_DEFLATED, allowZip64=True) as archive:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            archive.writestr("manifest.json", json.dumps(FORMAT))
            with c.cursor(name="memory_events") as rows, archive.open("events.jsonl", "w", force_zip64=True) as stream:
                # 保留可读摘要和范围。设备开关、向量和召回许可不随备份传播。
                rows.execute("""SELECT e.id,e.memory_id,e.occurred_at,e.trace,e.app,e.kind,e.body,e.searchable,e.blob,
                                CASE WHEN n.event_id IS NOT NULL THEN json_build_object(
                                    'category',n.category,'content',n.content,'workspace',n.workspace) END AS note
                                FROM events e LEFT JOIN recall_notes n ON n.event_id=e.id ORDER BY e.id""")
                for row in rows:
                    stream.write((json.dumps(row, default=str, separators=(",", ":")) + "\n").encode("ascii"))
                    records += 1
            with c.cursor(name="memory_files") as files:
                files.itersize = 1
                files.execute("""SELECT b.* FROM blobs b WHERE EXISTS (SELECT 1 FROM events e WHERE e.blob=b.digest)""")
                for blob in files:
                    archive.writestr("blobs/" + blob["digest"], blob["body"])
                    archive.writestr("media/" + blob["digest"], blob["mime"])
                    attachments += 1
        output.replace(destination)
        return {"records": records, "attachments": attachments}
    finally:
        output.unlink(missing_ok=True)


def restore_links(body, kind, ids):
    """旧版动作记录使用本库自增编号关联前序事件；跨库时只改写已定义的业务引用字段。"""
    fields = {
        "OCR": ("screenshot_event",), "OCR 不可用": ("screenshot_event",),
        "操作确认": ("request",), "操作已派发": ("request",), "操作完成": ("request",),
        "操作中止": ("request",), "模型调用结果": ("request", "event"), "模型调用失败": ("request",),
    }
    if kind not in fields or not isinstance(body, dict):
        return
    for key in fields[kind]:
        if isinstance(body.get(key), int):
            body[key] = ids.get(body[key])
    if kind == "模型调用结果" and isinstance(body.get("events"), list):
        body["events"] = [ids[i] for i in body["events"] if i in ids]


def import_memory(db, source):
    """逐项读取压缩包，不解压到磁盘。摘要、格式或数据库写入失败时回滚全部变更。"""
    with ZipFile(source) as archive, db.connect() as c:
        names = set(archive.namelist())
        if len(names) != len(archive.infolist()) or archive.getinfo("manifest.json").file_size > 4096:
            raise ValueError("压缩包目录或清单无效")
        if json.loads(archive.read("manifest.json")) != FORMAT:
            raise ValueError("不支持的记忆包格式或版本")
        expected = {"manifest.json", "events.jsonl"}
        ids, seen, digests = {}, set(), set()
        added = skipped = 0
        # 同库多个导入操作串行提交；实际唯一性仍由数据库的 memory_id 约束保证。
        c.execute("SELECT pg_advisory_xact_lock(1820532104)")
        with archive.open("events.jsonl") as stream:
            for line in stream:
                row = json.loads(line)
                uid = UUID(row["memory_id"])
                original = row["id"]
                if type(original) is not int or original <= 0 or original in ids or uid in seen:
                    raise ValueError("记忆包包含无效或重复的记录编号")
                seen.add(uid)
                digest = row["blob"]
                if digest is not None and digest not in digests:
                    if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
                        raise ValueError("附件编号无效")
                    path, media = "blobs/" + digest, "media/" + digest
                    if archive.getinfo(path).file_size >= 1 << 30 or archive.getinfo(media).file_size > 4096:
                        raise ValueError("附件超过数据库支持的大小")
                    raw = archive.read(path)
                    if hashlib.sha256(raw).hexdigest() != digest:
                        raise ValueError("附件摘要校验失败")
                    c.execute("INSERT INTO blobs VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                              (digest, archive.read(media).decode("utf-8"), raw))
                    digests.add(digest)
                    expected.update((path, media))
                existing = c.execute("SELECT id FROM events WHERE memory_id=%s", (uid,)).fetchone()
                if existing:
                    ids[original] = existing["id"]
                    skipped += 1
                    continue
                body = row["body"]
                restore_links(body, row["kind"], ids)
                local = c.execute("""INSERT INTO events(memory_id,occurred_at,trace,app,kind,body,searchable,blob)
                    VALUES (%s,%s,%s,%s,%s,%s::json,%s,%s) RETURNING id""",
                    (uid,row["occurred_at"],UUID(row["trace"]),row["app"],row["kind"],
                     json.dumps(body),row["searchable"],digest)).fetchone()
                # 兼容无摘要的旧版记忆包。导入的摘要必须经本机用户复核后再启用。
                note = row.get("note")
                if note is not None:
                    notes.save(c, local["id"], note["category"], note["content"], note["workspace"], False)
                ids[original] = local["id"]
                added += 1
        if names != expected:
            raise BadZipFile("记忆包包含未声明的文件")
    return {"records": added, "skipped": skipped, "attachments": len(digests)}
