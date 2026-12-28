"""对真实 stdio、Tk 表单及可用的已打包程序执行入口测试。所有数据均使用调用方创建的隔离库。"""
import json
import hashlib
import os
import subprocess
import sys
import time
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import desktop
import journal
import archive
import manager
import recall_cases


def check_mcp(db, root, env):
    """校验协议握手、工具发现、业务正文保存、敏感字段遮盖及跨连接检索。"""
    requests = [
        {"id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}},
        {"method":"notifications/initialized"},
        {"id":2,"method":"tools/list"},
        {"id":3,"method":"tools/call","params":{"name":"memory_remember","arguments":{
            "name":"核对收据","data":{"amount":79.95,"city":"苏州","api_key":"should-not-persist"}}}},
        {"id":4,"method":"tools/call","params":{"name":"memory_search","arguments":{"query":"苏州"}}},
        # 模型提交的建议必须在本机复核。非法摘要应将同一业务写入一起回滚。
        {"id":5,"method":"tools/call","params":{"name":"memory_remember","arguments":{
            "name":"供应商对账","data":{"amount":40},"category":"流程","summary":"对账前先比对入库单"}}},
        {"id":6,"method":"tools/call","params":{"name":"memory_remember","arguments":{
            "name":"禁止留下的孤立记录","data":{},"category":"结论","summary":"记住密码 abc"}}},
    ]
    frames = "".join(json.dumps({"jsonrpc":"2.0",**req})+"\n" for req in requests)
    result = subprocess.run([env["ZBRAIN_DESKTOP_PYTHON"],"-I",str(Path(env["ZBRAIN_DESKTOP_DIR"])/"entry.py"),"mcp"],input=frames,capture_output=True,
                            env=env,text=True,encoding="utf-8",check=True,timeout=25)
    replies = {r["id"]:r["result"] for r in map(json.loads,result.stdout.splitlines())}
    assert len(replies[2]["tools"]) >= 5
    event = int(replies[3]["content"][0]["text"])
    assert any(r["id"]==event for r in json.loads(replies[4]["content"][0]["text"]))
    assert db.detail(event)["body"]["data"]["amount"] == 79.95 and not db.search("should-not-persist")
    proposal = db.detail(int(replies[5]["content"][0]["text"]))["note"]
    assert proposal["category"] == "流程" and not proposal["enabled"]
    assert replies[6]["isError"] and not db.search("禁止留下的孤立记录")


def check_observer(db, root, env):
    """通过真实 Node 观察器验证完整业务正文、附件原件、去重和敏感字段遮盖。"""
    with tempfile.TemporaryDirectory(prefix="zbrain-journal-") as directory:
        home = Path(directory)
        inbox = home/"inbox"
        raw = "年度结算原件".encode()
        digest = hashlib.sha256(raw).hexdigest()
        obj = home/"attachments/v1/file-objects"/digest[:2]/digest
        obj.parent.mkdir(parents=True)
        event = {"type":"tool/result","time":1730000000000,"seq":12,
                 "data":{"name":"会话归档演练","scope":"app\u0000window","api_key":"fixture-hidden-value",
                         "ref":{"attachmentId":"sha256:"+digest,"name":"结算.txt","bytes":len(raw)}}}
        program = """const listener={on:(name,fn)=>name==='session/event' && fn({id:'fixture-session'},JSON.parse(process.argv[1]))};
                     require('./journal.cjs').apply(listener)"""
        subprocess.run(["node","-e",program,json.dumps(event)],cwd=env["ZBRAIN_DESKTOP_DIR"],check=True,
                       env={**env,"DSH_HOME":str(home),"ZBRAIN_INBOX":str(inbox)})
        path = next(inbox.glob("*.json"))
        saved = path.read_bytes()
        journal.ingest(db,inbox)
        assert len(db.search(digest, kind="附件待补录")) == 1
        obj.write_bytes(raw)
        with db.connect() as c:
            c.execute("UPDATE pending_files SET next_attempt=now() WHERE digest=%s", (digest,))
        path.write_bytes(saved)
        journal.ingest(db,inbox)
        assert len(db.search("会话归档演练")) == 1 and not db.search("fixture-hidden-value")
        imported = db.detail(db.search("会话归档演练")[0]["id"])
        assert imported["body"]["event"]["data"]["scope"] == "app\u0000window"
        hit = db.search("年度结算原件",kind="会话附件")
        assert len(hit) == 1 and db.detail(hit[0]["id"])["image"] == raw
        subprocess.run(["node",str(root/"tests/harness.mjs")],check=True,timeout=110,
                       env={**env,"DSH_HOME":str(home),"ZBRAIN_INBOX":str(inbox)})
        journal.ingest(db,inbox)
        assert db.search("ZBrain offline purchase record",kind="会话 · user/message")
        assert db.search("ZBrain offline receipt",kind="会话 · assistant/message")
        # 注入的历史上下文要有会话事件可查，但不得重新作为用户偏好学习。
        assert len(db.search("核对青竹编号", notes_only=True)) == 1
        assert db.search("先核实当前状态和权限",kind="会话 · user/message")


def check_archive(db):
    """验证真实数据库间的中文原文与附件、重复导入、删除及损坏文件的事务回滚。"""
    from psycopg import sql
    from zipfile import ZipFile
    from memory import Memory
    import credentials
    destination = "harness_import_" + uuid4().hex
    with Memory("postgres",credentials.load()).connect() as admin:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(destination)))
        try:
            other = Memory(destination, credentials.load())
            other.initialize()
            with tempfile.TemporaryDirectory() as folder:
                bundle = Path(folder)/"记忆.zip"
                totals = manager.handle(db, {"action":"export","path":bundle})
                with ZipFile(bundle) as original, ZipFile(Path(folder)/"bad.zip","w") as damaged:
                    for item in original.infolist():
                        raw = original.read(item)
                        damaged.writestr(item, raw+b"!" if item.filename.startswith("blobs/") else raw)
                try:
                    archive.import_memory(other,Path(folder)/"bad.zip")
                    raise AssertionError("损坏附件竟通过校验")
                except ValueError as error:
                    assert "校验" in str(error)
                assert not other.search()
                result = archive.import_memory(other,bundle)
                assert result["records"] == totals["records"] and result["attachments"] == totals["attachments"] > 0
                assert archive.import_memory(other,bundle)["skipped"] == totals["records"]
                # 导入包可恢复摘要，不能替另一台电脑同意把摘要自动发给模型。
                imported = other.search("核对青竹编号", notes_only=True)
                assert len(imported) == 1 and imported[0]["status"] == "已停用"
                assert db.search("核对青竹编号", notes_only=True)[0]["status"] == "可召回"
                for memory in (db,other):
                    hit = memory.search("年度结算原件", kind="会话附件")[0]
                    assert memory.detail(hit["id"])["image"] == "年度结算原件".encode()
                assert manager.handle(other, {"action":"delete","id":hit["id"]})["removed"] == 1
                assert not other.search("年度结算原件",kind="会话附件")
        finally:
            assert admin.execute("SELECT current_database() AS db,inet_server_addr()::text AS ip").fetchone() == {
                "db":"postgres","ip":"127.0.0.1/32"} and destination.startswith("harness_import_")
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(destination)))


def check_exe(db, root, env, target):
    """只启动 DeepSeek Harness；由其托管的调度器领取任务，并从 PostgreSQL 验证动作结果。"""
    exe = Path(env["ZBRAIN_DESKTOP_EXECUTABLE"])
    skill = db.save_skill(uuid4(),target["app"],target["title"],"发行版读取发票",[{"op":"observe"}])
    job = db.schedule(skill,datetime.now().astimezone())
    temp = tempfile.TemporaryDirectory(prefix="harness-automation-test-")
    profile = Path(temp.name)
    proc = subprocess.Popen([str(exe),"--user-data-dir="+str(profile/"electron")],cwd=profile,
                            env={**env,"DSH_HOME":str(profile/"home"),"DSH_TELEMETRY_DISABLED":"1"})
    try:
        end = time.monotonic()+120
        while time.monotonic()<end:
            targets = [w for w in desktop.windows() if w["pid"]==proc.pid]
            # 本机自编译渠道允许自定义窗口标题，按实际进程与可执行文件身份确认。
            found = next((w for w in targets if Path(w["app"]) == exe), None)
            state = next(j["state"] for j in db.jobs() if j["id"]==job)
            if state == "failed":
                raise AssertionError(db.search(trace=job))
            if found and state == "done":
                assert db.search("ZBRAIN-3981",trace=job,kind="控件树") and db.search(trace=job,kind="窗口截图")
                assert db.search(trace=job,kind="OCR")
                return True
            if proc.poll() is not None:
                raise RuntimeError(f"EXE 启动退出 {proc.returncode}")
            time.sleep(0.2)
        raise RuntimeError(f"EXE 主窗口未就绪：{[w['title'] for w in targets]}")
    finally:
        if proc.poll() is None:
            # 测试进程拥有独立的 Chromium 数据目录和进程树；终止此树不触碰用户的桌面会话。
            # 某些短命子进程会在 taskkill 枚举后自行退出，返回 128 的同时主进程已经结束。
            # 以本次 Popen 句柄确认真实退出；仍在运行时保留命令失败原因。
            killed = subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],capture_output=True)
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                killed.check_returncode()
                raise
        temp.cleanup()


def run(db, target):
    """依次使用数据库、源码界面、发布程序完成入口验证。"""
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ,"ZBRAIN_DB":db.options["dbname"],"PYTHONUTF8":"1"}
    # 真实 CUA 执行由 smoke.run 触发。一个按键须能沿同一编号还原请求、派发和返回。
    journal.ingest(db)
    native = [event for event in db.search(kind="会话 · cua/requested") if
              db.detail(event["id"])["body"]["event"]["data"]["method"] == "pressKey"]
    assert native, "CUA 请求未入库"
    operation = db.detail(native[0]["id"])["body"]["event"]["data"]["operationId"]
    for phase in ("submitted", "returned"):
        assert db.search(operation, trace=native[0]["trace"], kind="会话 · cua/"+phase), phase
    recall_cases.run(db)
    check_observer(db,root,env)
    check_mcp(db,root,env)
    check_archive(db)
    with tempfile.TemporaryDirectory(prefix="harness-memory-menu-") as directory:
        subprocess.run(["node",str(root/"tests/menu.mjs"),directory],check=True,env=env,timeout=200)
    print("MCP + archive roundtrip: OK; EXE:", check_exe(db,root,env,target),flush=True)
