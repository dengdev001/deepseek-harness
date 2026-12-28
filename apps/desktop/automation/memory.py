"""ZBrain 的本地数据库入口。业务状态与对应记忆共用事务，桌面副作用之前单独提交操作意图。"""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json, Jsonb


class Memory:
    """只连接回环地址；libpq 负责读取 PGPASSWORD 或用户的 pgpass.conf。"""

    def __init__(self, db=None, password=None):
        self.options = dict(host="127.0.0.1", port=os.getenv("PGPORT", "5432"),
                            user=os.getenv("PGUSER", "postgres"), dbname=db or os.getenv("ZBRAIN_DB", "zbrain"),
                            connect_timeout=5, options="-c search_path=zbrain_desktop,public", row_factory=dict_row)
        if password:
            self.options["password"] = password

    def connect(self):
        """每次操作单独持有短连接，避免界面、索引和调度线程共享事务。"""
        return psycopg.connect(**self.options)

    def initialize(self):
        """首次运行建立扩展和表；事务锁避免两个窗口同时迁移。"""
        with self.connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(1820532101)")
            # 已完成迁移时只读版本号，日常管理请求无需再次对事件表申请 DDL 锁。
            if c.execute("SELECT to_regclass('zbrain_desktop.migrations') AS table_name").fetchone()["table_name"]:
                if c.execute("SELECT 1 FROM migrations WHERE version=4").fetchone():
                    return
            c.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))

    def write(self, c, trace, app, kind, body, image=None, mime="image/png"):
        """保留原始结构及完整可搜索文本，图片按原文件字节去重。调用方负责提交。"""
        digest = None
        if image is not None:
            digest = hashlib.sha256(image).hexdigest()
            c.execute("INSERT INTO blobs VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (digest, mime, image))
        searchable = f"{kind} {app}\n" + json.dumps(body, ensure_ascii=False)
        # UTF-16 来源可保留未配对代理字符。检索列显示转义，原始 JSON 保留完整码点。
        searchable = searchable.encode("utf-8","backslashreplace").decode("utf-8")
        return c.execute("""INSERT INTO events(trace,app,kind,body,searchable,blob)
                            VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
                         (trace, app, kind, Json(body), searchable, digest)).fetchone()["id"]

    def record(self, trace, app, kind, body, image=None):
        """独立提交观察或结果；无法落库时让调用方停止后续动作。"""
        with self.connect() as c:
            return self.write(c, trace, app, kind, body, image)

    def grant(self, trace, app, allowed):
        """按可执行文件绝对路径保存本机授权，同时保留撤销历史。"""
        with self.connect() as c:
            c.execute("""INSERT INTO apps VALUES (%s,%s) ON CONFLICT(path)
                         DO UPDATE SET granted=excluded.granted""", (app, allowed))
            self.write(c, trace, app, "应用授权", {"allowed": allowed})

    def allowed(self, app):
        """每一步重新读授权，使撤销对后续操作生效。"""
        with self.connect() as c:
            return bool(c.execute("SELECT 1 FROM apps WHERE path=%s AND granted", (app,)).fetchone())

    def save_skill(self, trace, app, title, name, steps):
        """不可变版本保存演示步骤，与原演示时间线关联。"""
        if not name.strip() or not steps:
            raise ValueError("请输入技能名称并至少演示一个步骤")
        skill = uuid4()
        with self.connect() as c:
            c.execute("INSERT INTO skills(id,name,app,title,steps) VALUES (%s,%s,%s,%s,%s)",
                      (skill, name, app, title, Jsonb(steps)))
            self.write(c, trace, app, "技能学习", dict(skill=str(skill), name=name, title=title, steps=steps))
        return skill

    def skills(self):
        """供调度表单列出已学习的全部版本，新版本优先。"""
        with self.connect() as c:
            return c.execute("SELECT * FROM skills ORDER BY created_at DESC").fetchall()

    def schedule(self, skill, due, repeat=0):
        """每次运行有独立任务 ID，作为审批、结果和操作的共同时间线。"""
        job = uuid4()
        with self.connect() as c:
            app = c.execute("SELECT app FROM skills WHERE id=%s", (skill,)).fetchone()["app"]
            c.execute("INSERT INTO jobs VALUES (%s,%s,%s,'queued',%s)", (job, skill, due, repeat))
            self.write(c, job, app, "任务排程", dict(skill=str(skill), due=due.isoformat(), repeat=repeat))
        return job

    def jobs(self):
        """显示待执行、运行中和最近结束的任务。"""
        with self.connect() as c:
            return c.execute("""SELECT j.*, s.name FROM jobs j JOIN skills s ON s.id=j.skill
                                ORDER BY (state IN ('queued','running')) DESC, due_at DESC LIMIT 250""").fetchall()

    def claim(self):
        """仅由持有桌面执行锁的工作进程调用，同事务领取一个到期任务并写记忆。"""
        with self.connect() as c:
            row = c.execute("""SELECT j.*,s.name,s.app,s.title,s.steps FROM jobs j JOIN skills s ON j.skill=s.id
                               WHERE state='queued' AND due_at<=now() ORDER BY due_at,j.id
                               FOR UPDATE OF j SKIP LOCKED LIMIT 1""").fetchone()
            if row:
                c.execute("UPDATE jobs SET state='running' WHERE id=%s", (row["id"],))
                self.write(c, row["id"], row["app"], "任务开始", {"name": row["name"]})
            return row

    def cancel_queued(self, job):
        """原子取消尚未领取的任务，避免界面刷新后误取消已开始的物理操作。"""
        with self.connect() as c:
            row = c.execute("""UPDATE jobs j SET state='cancelled' FROM skills s WHERE j.id=%s
                               AND j.state='queued' AND s.id=j.skill RETURNING s.app""", (job,)).fetchone()
            if not row:
                raise ValueError("该任务已离开队列，运行中请使用紧急停止")
            self.write(c, job, row["app"], "取消排队", {})

    def finish(self, job, state, reason=""):
        """终态及下一周期同事务提交。取消、失败或中断时不重试物理动作。"""
        with self.connect() as c:
            row = c.execute("""UPDATE jobs SET state=%s WHERE id=%s AND
                               (state='running' OR (state='queued' AND %s='cancelled')) RETURNING *""",
                            (state, job, state)).fetchone()
            if not row:
                raise ValueError("任务状态已变化")
            app = c.execute("SELECT app FROM skills WHERE id=%s", (row["skill"],)).fetchone()["app"]
            self.write(c, job, app, "任务结束", dict(state=state, reason=reason))
            if state == "done" and row["repeat_seconds"]:
                child = uuid4()
                due = datetime.now(timezone.utc) + timedelta(seconds=row["repeat_seconds"])
                c.execute("INSERT INTO jobs VALUES (%s,%s,%s,'queued',%s)", (child, row["skill"], due, row["repeat_seconds"]))
                self.write(c, child, app, "任务排程", dict(previous=str(job), due=due.isoformat(), skill=str(row["skill"])))

    def search(self, query="", vector=None, trace=None, before=None, limit=100, kind=None, notes_only=False):
        """可分页回看整条时间线；关键字按字面匹配，语义模式按每个事件最接近的段落排序。"""
        filters, params = [], []
        if trace:
            filters.append("e.trace=%s")
            params.append(trace)
        if before:
            filters.append("e.id<%s")
            params.append(before)
        if kind:
            filters.append("e.kind=%s")
            params.append(kind)
        if notes_only:
            filters.append("n.event_id IS NOT NULL")
        if query and vector is None:
            filters.append("(strpos(lower(n.content),lower(%s))>0 OR strpos(lower(e.searchable),lower(%s))>0)")
            params.extend((query,query))
        where = " WHERE " + " AND ".join(filters) if filters else ""
        order = " ORDER BY e.id DESC"
        join = ""
        if vector is not None:
            join = """ JOIN (SELECT event_id,min(embedding <=> %s::vector) AS distance
                             FROM passages GROUP BY event_id) p ON p.event_id=e.id"""
            params.insert(0, str(vector))
            order = " ORDER BY p.distance,e.id DESC"
        with self.connect() as c:
            # 列表优先展示摘要与实时状态。原始事件正文仍由详情接口提供。
            return c.execute("""SELECT e.id,e.trace,e.app,e.kind,e.occurred_at,e.blob,n.category,
                                CASE WHEN n.event_id IS NULL THEN NULL WHEN NOT n.enabled THEN '已停用'
                                     WHEN n.expires_at<=now() THEN '已过期' ELSE '可召回' END AS status,
                                left(coalesce(n.content,e.searchable),230) AS preview
                                FROM events e LEFT JOIN recall_notes n ON n.event_id=e.id""" +
                             join + where + order + " LIMIT %s", (*params, limit)).fetchall()

    def detail(self, event_id):
        """按需加载完整记录，列表滚动时不读取历史图片。"""
        with self.connect() as c:
            return c.execute("""SELECT e.*,b.body AS image,b.mime,
                                CASE WHEN n.event_id IS NOT NULL THEN json_build_object(
                                'content',n.content,'category',n.category,'workspace',n.workspace,
                                'enabled',n.enabled,'changed_at',n.changed_at,'expires_at',n.expires_at,
                                'expired',n.expires_at<=now()) END AS note
                                FROM events e LEFT JOIN blobs b ON e.blob=b.digest
                                LEFT JOIN recall_notes n ON n.event_id=e.id WHERE e.id=%s""", (event_id,)).fetchone()

    def attach(self, trace, app, path):
        """用户显式关联的文件按原始字节保存，UTF-8 文本同时参与全文和向量检索。"""
        import mimetypes
        data = path.read_bytes()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = {"name": path.name, "size": len(data), "mime": mime}
        if mime.startswith("text/") or path.suffix.lower() in (".json", ".jsonl", ".csv", ".md"):
            try:
                body["text"] = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                body["encoding"] = "非 UTF-8，保留原始文件"
        with self.connect() as c:
            return self.write(c, trace, app, "关联文件", body, data, mime)

    def index_one(self, encoder):
        """原文先入库，后台分段建索引。事务失败自动回滚，下次可以继续。"""
        with self.connect() as c:
            # 新摘要优先于整库原文，修正后重新编码。行锁保证较旧的向量不会覆盖刚保存的修订。
            note = c.execute("""SELECT event_id,content FROM recall_notes WHERE enabled AND embedding IS NULL
                                AND (expires_at IS NULL OR expires_at>now()) ORDER BY event_id
                                FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
            if note:
                c.execute("UPDATE recall_notes SET embedding=%s::vector WHERE event_id=%s",
                          (str(encoder.query(note["content"])),note["event_id"]))
                return True
            row = c.execute("""SELECT id,searchable FROM events WHERE NOT indexed ORDER BY id
                               FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
            if not row:
                return False
            for i, vector in enumerate(encoder.passages(row["searchable"])):
                c.execute("INSERT INTO passages VALUES (%s,%s,%s::vector)", (row["id"], i, str(vector)))
            c.execute("UPDATE events SET indexed=true WHERE id=%s", (row["id"],))
        return True
