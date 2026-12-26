"""对真实 stdio、Tk 表单及可用的已打包程序执行入口测试。所有数据均使用调用方创建的隔离库。"""
import json
import hashlib
import os
import subprocess
import sys
import time
import tkinter as tk
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import desktop
import journal
from studio import Studio


def check_mcp(db, root, env):
    """校验协议握手、工具发现、业务正文保存、敏感字段遮盖及跨连接检索。"""
    requests = [
        {"id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}},
        {"method":"notifications/initialized"},
        {"id":2,"method":"tools/list"},
        {"id":3,"method":"tools/call","params":{"name":"memory_remember","arguments":{
            "name":"核对收据","data":{"amount":79.95,"city":"苏州","api_key":"should-not-persist"}}}},
        {"id":4,"method":"tools/call","params":{"name":"memory_search","arguments":{"query":"苏州"}}},
    ]
    frames = "".join(json.dumps({"jsonrpc":"2.0",**req})+"\n" for req in requests)
    result = subprocess.run([sys.executable,str(root/"mcp.py")],input=frames,capture_output=True,
                            env=env,text=True,encoding="utf-8",check=True,timeout=25)
    replies = {r["id"]:r["result"] for r in map(json.loads,result.stdout.splitlines())}
    assert len(replies[2]["tools"]) >= 5
    event = int(replies[3]["content"][0]["text"])
    assert any(r["id"]==event for r in json.loads(replies[4]["content"][0]["text"]))
    assert db.detail(event)["body"]["data"]["amount"] == 79.95 and not db.search("should-not-persist")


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
        program = """const listener={on:(name,fn)=>fn({id:'fixture-session'},JSON.parse(process.argv[1]))};
                     require('./journal.cjs').apply(listener)"""
        subprocess.run(["node","-e",program,json.dumps(event)],cwd=root,check=True,
                       env={**env,"DSH_HOME":str(home),"ZBRAIN_INBOX":str(inbox)})
        path = next(inbox.glob("*.json"))
        saved = path.read_bytes()
        journal.ingest(db,inbox)
        assert len(db.search(kind="附件待补录")) == 1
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


def check_gui(db, target):
    """从表单触发选择窗口、查看控件、关键字查询、任务时间线和紧急停止。"""
    root = tk.Tk()
    root.withdraw()
    studio = Studio(root,db)
    try:
        studio.window.current(studio.targets.index(target))
        studio.choose(None)
        studio.act({"op":"observe"})
        end = time.monotonic()+25
        while studio.busy and time.monotonic()<end:
            root.update()
            time.sleep(0.03)
        assert studio.ctree.get_children(), studio.status.get()
        studio.query.insert(0,"ZBRAIN-3981")
        studio.search()
        assert studio.mtree.get_children()
        studio.timeline(studio.trace)
        assert studio.tabs.index(studio.tabs.select()) == 2
        studio.toggle_stop()
        assert studio.rt.stopped.is_set()
        studio.toggle_stop()
        assert not studio.rt.stopped.is_set()
    finally:
        studio.close()
        root.mainloop()


def check_exe(db, root, env, target):
    """通过已打包的工作台执行一次真实窗口观察并查询截图，覆盖发行版中的 UIA、OCR 及数据库驱动。"""
    exe = root/"out/ZBrain/ZBrain.exe"
    if not exe.exists():
        return False
    skill = db.save_skill(uuid4(),target["app"],target["title"],"发行版读取发票",[{"op":"observe"}])
    job = db.schedule(skill,datetime.now().astimezone())
    proc = subprocess.Popen([str(exe)],env=env)
    try:
        end = time.monotonic()+35
        while time.monotonic()<end:
            targets = [w for w in desktop.windows() if w["pid"]==proc.pid]
            found = next((w for w in targets if w["title"]=="ZBrain 智能桌面自动化"),None)
            state = next(j["state"] for j in db.jobs() if j["id"]==job)
            if state == "failed":
                raise AssertionError(db.search(trace=job))
            if found and state == "done":
                assert db.search("ZBRAIN-3981",trace=job,kind="控件树") and db.search(trace=job,kind="窗口截图")
                assert db.search(trace=job,kind="OCR")
                desktop.user.PostMessageW(found["hwnd"],0x10,0,0)
                assert proc.wait(timeout=20)==0
                return True
            if proc.poll() is not None:
                raise RuntimeError(f"EXE 启动退出 {proc.returncode}")
            time.sleep(0.2)
        raise RuntimeError(f"EXE 主窗口未就绪：{[w['title'] for w in targets]}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def run(db, target):
    """依次使用数据库、源码界面、发布程序完成入口验证。"""
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ,"ZBRAIN_DB":db.options["dbname"],"PYTHONUTF8":"1"}
    check_observer(db,root,env)
    check_mcp(db,root,env)
    check_gui(db,target)
    print("MCP + Tk: OK; EXE:", check_exe(db,root,env,target),flush=True)
