"""在临时 PostgreSQL 库和专用 WinForms 测试窗口验证真实桌面操作、持久化、故障恢复和向量检索。"""
import json
import os
import subprocess
import sys
import time
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
# 直接验证指定或最近一次构建的 Harness 安装目录。所有被测自动化模块均从发行目录导入。
if len(sys.argv) == 2:
    executable = Path(sys.argv[1]).resolve(strict=True)
else:
    builds = ROOT.parent / ".desktop-build/targets/win-x64/tk-builds"
    executable = next(iter(sorted(builds.glob("*/win-unpacked/DeepSeek Harness.exe"), reverse=True)), None)
    if executable is None:
        raise SystemExit("请先使用 Windows 编译工具打包 DeepSeek Harness")
resources = executable.parent / "resources"
extension = resources / "automation"
os.environ.update({"ZBRAIN_DESKTOP_EXECUTABLE":str(executable),"ZBRAIN_DESKTOP_DIR":str(extension),
                   "ZBRAIN_DESKTOP_CLI":str(resources/"app.asar/dsh/node_modules/@deepseek-ai/dsh-desktop-host/lib/cli.js"),
                   "ZBRAIN_DESKTOP_PYTHON":str(resources/"runtime/primary-runtime/dependencies/python/python.exe")})
sys.path[:0] = [str(extension), str(extension/"vendor")]
import psycopg
from psycopg import sql

import credentials
import desktop
from memory import Memory
from runtime import Runtime, Stopped
from semantic import Encoder


def run(db, target):
    """真实读写测试只针对本次新建的窗口；每项断言覆盖一个可见行为。"""
    trace = uuid4()
    app = target["app"]
    rt = Runtime(db)
    db.grant(trace, app, True)
    rows = rt.perform(trace, target, {"op": "observe"}, None)
    edit = next(r["locator"] for r in rows if r["locator"]["type"] == "EditControl")
    button = next(r["locator"] for r in rows if r["locator"]["type"] == "ButtonControl" and r["name"] == "Apply")
    steps = [{"op":"value","selector":edit,"value":"ZBRAIN-3981","routine":True},
             {"op":"invoke","selector":button,"routine":True}]
    skill = db.save_skill(trace, app, target["title"], "登记发票编号", steps)
    due = datetime.now(timezone.utc)
    job = db.schedule(skill, due, 120)
    rt.run_job(db.claim(), lambda *_: False)
    assert next(j for j in db.jobs() if j["id"] == job)["state"] == "done", db.search(trace=job)
    observations = db.search("Saved ZBRAIN-3981", trace=job)
    assert any(e["kind"] == "控件树" for e in observations)
    assert db.search("2048", kind="OCR")
    screenshot = db.search(kind="窗口截图")[0]
    assert db.detail(screenshot["id"])["image"].startswith(b"\x89PNG")
    future = next(j for j in db.jobs() if j["state"] == "queued")
    db.cancel_queued(future["id"])
    assert not db.claim()
    # 重启后同一数据库可重读完整正文、原图及按时生成的重复任务。
    reopened = Memory(db.options["dbname"], credentials.load())
    assert reopened.search("ZBRAIN-3981", trace=job)
    # 普通动作在撤权时拒绝，停止闩优先阻断已授权的后续调用。
    db.grant(trace, app, False)
    try:
        rt.perform(trace, target, {"op":"observe"}, None)
        raise AssertionError("撤销后仍在执行")
    except Stopped:
        pass
    db.grant(trace, app, True)
    rt.stopped.set()
    try:
        rt.perform(trace, target, {"op":"observe"}, None)
        raise AssertionError("急停后仍在执行")
    except Stopped:
        pass
    rt.stopped.clear()
    secret = "only-for-private-fixture"
    rt.perform(trace, target, {**steps[0],"value":secret,"private":True}, lambda *_: True)
    assert not db.search(secret)
    rt.perform(trace, target, steps[0], lambda *_: True)
    try:
        rt.perform(trace, target, {"op":"key","key":"Tab"}, lambda *_: False)
        raise AssertionError("拒绝后仍在执行")
    except Stopped:
        pass
    # 官方 CUA 真实调用显示指定窗口，验证 MCP、原生 helper 和窗口身份解析。
    rt.perform(trace, target, {"op":"show"}, None)
    rt.perform(trace, target, {"op":"key","key":"Tab"}, lambda *_: True)
    db.attach(trace, app, Path(__file__))
    event = db.search(kind="关联文件")[0]
    assert db.detail(event["id"])["image"] == Path(__file__).read_bytes()
    # 在已崩溃的任务上模拟重新取得独占锁，只标记中断，绝不重复原动作。
    interrupted = db.schedule(skill, due-timedelta(seconds=1))
    assert db.claim()["id"] == interrupted
    rt.recover()
    assert next(j for j in db.jobs() if j["id"] == interrupted)["state"] == "interrupted"
    encoder = Encoder()
    while db.index_one(encoder):
        pass
    hits = db.search(vector=encoder.query("录入票据编号"), kind="技能学习")
    assert db.detail(hits[0]["id"])["body"]["skill"] == str(skill)
    with db.connect() as c:
        result = c.execute("""SELECT (SELECT count(*) FROM events) AS events, (SELECT count(*) FROM blobs) AS blobs,
                              (SELECT count(*) FROM passages) AS passages""").fetchone()
    print(json.dumps(result), flush=True)


def main():
    """专属、唯一的新数据库名和所有者连接限定清理范围，不接触已有数据库。"""
    name = "zbrain_smoke_" + uuid4().hex
    password = credentials.load()
    admin = Memory("postgres", password).connect()
    admin.autocommit = True
    admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        db = Memory(name, password)
        db.initialize()
        title = "ZBrain fixture " + uuid4().hex
        proc = subprocess.Popen(["powershell.exe","-STA","-NoProfile","-ExecutionPolicy","Bypass","-File",
                                 str(Path(__file__).with_name("window.ps1")),title], creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            end = time.monotonic() + 20
            while time.monotonic() < end:
                target = next((w for w in desktop.windows() if w["pid"] == proc.pid and w["title"] == title), None)
                if target:
                    break
                time.sleep(0.15)
            assert target, "独立测试窗口未就绪"
            run(db, target)
            import interfaces
            interfaces.run(db, target)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    finally:
        identity = admin.execute("SELECT current_database() AS db, inet_server_addr()::text AS addr").fetchone()
        assert identity == {"db":"postgres","addr":"127.0.0.1/32"} and name.startswith("zbrain_smoke_")
        admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
        admin.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="zbrain-smoke-inbox-") as inbox:
        os.environ["ZBRAIN_INBOX"] = inbox
        os.environ["HARNESS_MEMORY_CUA_HOME"] = str(Path(inbox)/"cua-home")
        main()
