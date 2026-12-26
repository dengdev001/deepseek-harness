"""ZBrain Windows 桌面工作台。Tk 线程负责界面，桌面执行、OCR 和向量索引分别在后台运行。"""
import json
import queue
import threading
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from uuid import uuid4

import psycopg
import uiautomation as ui

import credentials
import desktop
import journal
from memory import Memory
from runtime import Runtime, Stopped
from semantic import Encoder, install


def selected(tree):
    """读取用户当前选中的唯一记录，避免无选择时误用上一条数据。"""
    items = tree.selection()
    if not items:
        raise ValueError("请先选择一条记录")
    return items[0]


def table(parent, columns):
    """可缩放的有表头列表，记录主键保存在 Treeview 的行标识中。"""
    box = ttk.Frame(parent)
    box.pack(fill="both", expand=True, pady=5)
    tree = ttk.Treeview(box, columns=[c[0] for c in columns], show="headings", selectmode="browse", height=9)
    for name, width in columns:
        tree.heading(name, text=name)
        tree.column(name, width=width, minwidth=55)
    bar = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    tree.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    return tree


class Studio:
    """交互控制、技能、任务与长期记忆共用同一数据库，执行线程串行操作桌面。"""

    def __init__(self, root, memory):
        self.root, self.db = root, memory
        self.rt = Runtime(memory)
        self.trace = uuid4()
        self.targets, self.steps, self.controls = [], [], {}
        self.armed = self.was_pressed = self.was_f8 = self.busy = False
        self.schedule_gate = threading.Lock()
        self.job_running = False
        self.target = None
        self.worker_input, self.messages = queue.Queue(), queue.Queue()
        self.closing = threading.Event()
        self.encoder = None
        self.before = self.filter_trace = None
        self.desktop_lock = memory.connect()
        if not self.desktop_lock.execute("SELECT pg_try_advisory_lock(1820532102) AS ok").fetchone()["ok"]:
            self.desktop_lock.close()
            raise RuntimeError("本数据库已有 ZBrain 工作台在执行桌面任务")
        self.desktop_lock.commit()
        self.rt.recover()
        with memory.connect() as c:
            if c.execute("SELECT paused FROM control_state WHERE singleton").fetchone()["paused"]:
                self.rt.stopped.set()
        root.title("ZBrain 智能桌面自动化")
        root.geometry("1040x690")
        root.minsize(840, 560)
        outer = ttk.Frame(root, padding=14)
        outer.pack(fill="both", expand=True)
        head = ttk.Frame(outer)
        head.pack(fill="x")
        ttk.Label(head, text="ZBrain · 桌面自动化", font=("Microsoft YaHei UI", 16, "bold")).pack(side="left")
        self.stop_button = self.button(head, "恢复执行" if self.rt.stopped.is_set() else "紧急停止  F12", self.toggle_stop, "right")
        self.status = tk.StringVar(value="选择目标窗口，授权后即可观察或演示。")
        tabs = ttk.Notebook(outer)
        tabs.pack(fill="both", expand=True, pady=10)
        panels = []
        for name in ("窗口与演示", "技能与任务", "长期记忆"):
            panel = ttk.Frame(tabs, padding=10)
            tabs.add(panel, text=name)
            panels.append(panel)
        self.desktop_panel(panels[0])
        self.jobs_panel(panels[1])
        self.memory_panel(panels[2])
        ttk.Label(outer, textvariable=self.status, wraplength=950).pack(anchor="w")
        self.refresh_windows()
        self.refresh_jobs()
        self.search()
        self.threads = [threading.Thread(target=fn, daemon=True) for fn in (self.worker, self.indexer, self.watch_stop, self.import_sessions)]
        for thread in self.threads:
            thread.start()
        self.root.after(50, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def button(self, parent, text, action, side="left"):
        """所有按钮通过相同的异常提示呈现可操作的失败原因。"""
        def dispatch():
            try:
                action()
            except Exception as error:
                self.status.set(str(error))
                messagebox.showerror("ZBrain", str(error), parent=self.root)
        button = ttk.Button(parent, text=text, command=dispatch)
        button.pack(side=side, padx=2, pady=2)
        return button

    def row(self, parent):
        """按工作顺序排列同一组表单和操作。"""
        frame = ttk.Frame(parent)
        frame.pack(fill="x", pady=3)
        return frame

    def desktop_panel(self, panel):
        """绑定授权目标、查看当前控件或记录可复用的演示。"""
        line = self.row(panel)
        ttk.Label(line, text="目标窗口").pack(side="left")
        self.window = ttk.Combobox(line, state="readonly", width=58)
        self.window.pack(side="left", fill="x", expand=True, padx=5)
        self.window.bind("<<ComboboxSelected>>", self.choose)
        self.button(line, "刷新", self.refresh_windows)
        self.button(line, "授权", lambda: self.grant(True))
        self.button(line, "撤销", lambda: self.grant(False))
        line = self.row(panel)
        self.button(line, "观察窗口", lambda: self.act({"op": "observe"}))
        self.button(line, "显示窗口", lambda: self.act({"op": "show"}))
        self.button(line, "发送按键", self.key)
        self.button(line, "关联文件", self.attach)
        self.private = tk.BooleanVar()
        ttk.Checkbutton(line, text="隐私步骤（只记事实）", variable=self.private).pack(side="left", padx=7)
        self.ctree = table(panel, [("控件名称", 260), ("类型", 130), ("自动化 ID", 180), ("当前值", 230)])
        line = self.row(panel)
        self.button(line, "调用选中控件", lambda: self.control_step("invoke"))
        self.button(line, "填写选中控件", lambda: self.control_step("value"))
        self.demo_button = self.button(line, "开始演示", self.toggle_demo)
        self.button(line, "保存为技能", self.save_skill)
        self.button(line, "清空本次步骤", self.reset_steps)
        self.step_text = tk.StringVar(value="演示时点击目标窗口，或将鼠标移到目标上按 F8 标记一步。")
        ttk.Label(panel, textvariable=self.step_text, wraplength=870).pack(anchor="w", pady=4)

    def jobs_panel(self, panel):
        """允许立即执行、定时执行、循环执行和取消排队中的任务。"""
        line = self.row(panel)
        ttk.Label(line, text="技能版本").pack(side="left")
        self.skill = ttk.Combobox(line, state="readonly", width=50)
        self.skill.pack(side="left", padx=5)
        self.button(line, "按描述找技能", self.find_skill)
        self.button(line, "刷新任务", self.refresh_jobs)
        line = self.row(panel)
        ttk.Label(line, text="开始时间（本地，空为立即）").pack(side="left")
        self.when = ttk.Entry(line, width=21)
        self.when.pack(side="left", padx=4)
        ttk.Label(line, text="重复间隔（分钟，0 为单次）").pack(side="left")
        self.repeat = ttk.Spinbox(line, from_=0, to=525600, width=7)
        self.repeat.set("0")
        self.repeat.pack(side="left")
        self.button(line, "加入任务队列", self.schedule)
        self.jtree = table(panel, [("技能", 250), ("运行状态", 100), ("到期时间", 190), ("任务编号", 260)])
        line = self.row(panel)
        self.button(line, "取消排队任务", self.cancel)
        self.button(line, "查看任务记忆", lambda: self.timeline(selected(self.jtree)))
        ttk.Label(panel, text="时间示例 2027-01-15 09:30。保持工作台运行，同一桌面的任务按到期顺序执行。").pack(anchor="w")

    def memory_panel(self, panel):
        """关键词、语义及单任务时间线共用一个原始数据浏览入口。"""
        line = self.row(panel)
        ttk.Label(line, text="搜索记忆").pack(side="left")
        self.query = ttk.Entry(line, width=46)
        self.query.pack(side="left", fill="x", expand=True, padx=6)
        self.query.bind("<Return>", lambda _: self.search())
        self.button(line, "原文搜索", self.search)
        self.button(line, "语义搜索", lambda: self.search(semantic=True))
        self.button(line, "显示全部", self.clear_search)
        self.mtree = table(panel, [("时间", 150), ("记录类型", 95), ("应用", 125), ("内容摘要", 460)])
        self.mtree.bind("<Double-1>", lambda _: self.detail())
        line = self.row(panel)
        self.button(line, "查看原文 / 附件", self.detail)
        self.button(line, "同一时间线", lambda: self.timeline(self.db.detail(int(selected(self.mtree)))["trace"]))
        self.button(line, "更早的记录", lambda: self.search(older=True))
        self.tabs = panel.master

    def refresh_windows(self):
        """重新列举当前窗口，保留仍存在的精确选择。"""
        self.targets = desktop.windows()
        self.window["values"] = [f"{w['title']}  ·  {Path(w['app']).name} [{w['hwnd']}]" for w in self.targets]
        if self.target in self.targets:
            self.window.current(self.targets.index(self.target))
        else:
            self.window.set("")
            self.target = None
        self.db.record(self.trace, "", "窗口发现", {"windows": self.targets})

    def choose(self, _):
        """切换目标产生新的操作时间线，防止两应用演示步骤混用。"""
        if self.busy or self.armed or self.steps:
            if self.target in self.targets:
                self.window.current(self.targets.index(self.target))
            self.status.set("请先结束演示，保存或清空步骤，并等待当前操作结束。")
            return
        self.target = self.targets[self.window.current()]
        self.trace = uuid4()
        self.ctree.delete(*self.ctree.get_children())
        self.db.record(self.trace, self.target["app"], "选择窗口", self.target)
        self.status.set("已授权" if self.db.allowed(self.target["app"]) else "请先授权此应用")

    def require_target(self):
        """明确选择目标后才允许读取内容。"""
        if self.target is None:
            raise ValueError("请先选择目标窗口")
        return self.target

    def grant(self, allowed):
        """授权按当前应用路径持久化；撤销同时结束演示。"""
        target = self.require_target()
        self.db.grant(self.trace, target["app"], allowed)
        if not allowed and self.armed:
            self.toggle_demo()
        self.status.set(("已授权 " if allowed else "已撤销 ") + target["app"])

    def act(self, step):
        """将显式操作交给唯一执行线程，避免与定时任务并发输入。"""
        target = self.require_target()
        if self.busy:
            raise ValueError("请等待当前桌面操作结束")
        step["private"] = self.private.get()
        self.busy = True
        self.worker_input.put((self.trace, target, step, self.armed))
        self.status.set("正在操作并保存结果…")

    def key(self):
        """只接受独立按键名；敏感字符不得作为技能明文保存。"""
        key = simpledialog.askstring("发送按键", "Windows 按键名，例如 Tab、Enter、Down")
        if key:
            self.act({"op": "key", "key": key})

    def control_step(self, op):
        """选取刚观察到的语义控件，值参数从显式输入获得。"""
        control = self.controls[selected(self.ctree)]
        if control["protected"]:
            raise ValueError("受保护的密码控件请手动操作")
        step = {"op": op, "selector": control["locator"]}
        if op == "value":
            value = simpledialog.askstring("填写控件", "新值", show="*" if self.private.get() else "")
            if value is None:
                return
            step["value"] = value
        self.act(step)

    def attach(self):
        """保存用户选取的文件原件与当前时间线关系。"""
        target = self.require_target()
        self.rt.check(target)
        if self.private.get():
            raise ValueError("隐私模式不归档原始文件")
        name = filedialog.askopenfilename(title="为当前时间线关联文件")
        if name:
            self.db.attach(self.trace, target["app"], Path(name))
            self.status.set("文件原件已保存到长期记忆")

    def toggle_demo(self):
        """仅显式开启时捕获目标内点击，使用 F8 也可只标记目标。"""
        if not self.armed:
            self.rt.check(self.require_target())
            if self.private.get():
                raise ValueError("请在常规模式开始演示")
        with self.schedule_gate:
            if not self.armed and self.job_running:
                raise ValueError("请等待正在执行的定时任务结束后再开始演示")
            self.armed = not self.armed
        self.demo_button.configure(text="结束演示" if self.armed else "开始演示")
        self.db.record(self.trace, self.target["app"], "演示开始" if self.armed else "演示结束", {"steps": len(self.steps)})
        self.was_pressed = bool(desktop.user.GetAsyncKeyState(1) & 0x8000)

    def add_step(self, step):
        """只有已完成的常规交互或用户示范可以保存为步骤。"""
        self.steps.append(dict(step))
        self.db.record(self.trace, self.target["app"], "演示步骤", {"position": len(self.steps), "step": step})
        self.step_text.set("已学习 " + str(len(self.steps)) + " 步  ·  " + " → ".join(s["op"] for s in self.steps[-10:]))

    def reset_steps(self):
        """清空当前草稿，已写入的历史记录继续保留。"""
        if self.armed or self.busy:
            raise ValueError("请结束演示并等待当前操作完成")
        self.steps = []
        self.step_text.set("演示步骤已清空")

    def save_skill(self):
        """技能在本机明确命名；用户可一次审阅后台控件步骤用于后续调度。"""
        target = self.require_target()
        if self.armed or self.busy or not self.steps:
            raise ValueError("请先完成至少一步演示并点击结束演示")
        name = simpledialog.askstring("保存技能", "用自然语言描述任务，例如“打开订单并核对金额”")
        if not name:
            return
        routine = messagebox.askyesno("常规步骤授权", "是否将本技能的后台控件动作标为常规？\n删除、付款、发送、提交等敏感流程请选择“否”。\n键盘和坐标动作每次均确认。", default="no")
        steps = [{**s, "routine": routine} for s in self.steps]
        self.db.save_skill(self.trace, target["app"], target["title"], name, steps)
        self.reset_steps()
        self.refresh_jobs()
        self.status.set(f"技能“{name}”已保存")

    def refresh_jobs(self):
        """还原技能选择并显示持久化任务状态。"""
        chosen = self.skill.current()
        previous = self.skills[chosen]["id"] if chosen >= 0 else None
        self.skills = self.db.skills()
        self.skill["values"] = [f"{s['name']} · {s['title']} · {str(s['id'])[:8]}" for s in self.skills]
        if self.skills:
            self.skill.current(next((i for i,s in enumerate(self.skills) if s["id"] == previous), 0))
        self.jtree.delete(*self.jtree.get_children())
        names = dict(queued="待执行", running="执行中", done="已完成", failed="失败", cancelled="已取消", interrupted="上次中断")
        for row in self.db.jobs():
            self.jtree.insert("", "end", iid=str(row["id"]), values=(row["name"],names[row["state"]],
                              row["due_at"].astimezone().strftime("%Y-%m-%d %H:%M:%S"), str(row["id"])))

    def find_skill(self):
        """用演示名称、控件和步骤建立的语义记忆匹配自然语言。"""
        query = simpledialog.askstring("按描述找技能", "想完成什么任务？")
        if query:
            if not self.encoder:
                raise ValueError("语义模型尚未就绪")
            rows = self.db.search(vector=self.encoder.query(query), kind="技能学习", limit=1)
            if not rows:
                raise ValueError("尚无已建立向量索引的技能")
            found = self.db.detail(rows[0]["id"])["body"]["skill"]
            self.refresh_jobs()
            self.skill.current(next(i for i,s in enumerate(self.skills) if str(s["id"]) == found))
            self.status.set("已选中语义最接近的技能，请核对后排程。")

    def schedule(self):
        """支持本地 ISO 日期时间与按完成时间计算的重复间隔。"""
        if self.skill.current() < 0:
            raise ValueError("请先学习并选择一个技能")
        value = self.when.get().strip()
        due = datetime.fromisoformat(value).astimezone() if value else datetime.now().astimezone()
        minutes = int(self.repeat.get())
        if not 0 <= minutes <= 525600:
            raise ValueError("重复间隔须在 0 至 525600 分钟内")
        self.db.schedule(self.skills[self.skill.current()]["id"], due, int(timedelta(minutes=minutes).total_seconds()))
        self.refresh_jobs()

    def cancel(self):
        """仅取消尚未开始的任务，运行中任务使用紧急停止。"""
        job = selected(self.jtree)
        if self.jtree.item(job, "values")[1] != "待执行":
            raise ValueError("请选择待执行任务。执行中请使用紧急停止。")
        self.db.cancel_queued(job)
        self.refresh_jobs()

    def search(self, semantic=False, older=False):
        """按时间倒序翻页，语义检索展示最接近的 100 项。"""
        query = self.query.get().strip()
        vector = None
        if semantic:
            if not self.encoder or not query:
                raise ValueError("请等待模型加载完毕并输入搜索描述")
            vector = self.encoder.query(query)
        if older and self.before is None:
            raise ValueError("当前结果没有可按时间翻页的记录")
        rows = self.db.search(query, vector, self.filter_trace, self.before if older else None)
        self.mtree.delete(*self.mtree.get_children())
        for row in rows:
            self.mtree.insert("", "end", iid=row["id"], values=(row["occurred_at"].astimezone().strftime("%m-%d %H:%M:%S"),
                              row["kind"], Path(row["app"]).name, row["preview"].replace("\n"," ")))
        self.before = rows[-1]["id"] if rows and not semantic else None
        self.status.set(f"找到 {len(rows)} 条记忆" + ("（当前页）" if rows else "，可调整查询条件"))

    def clear_search(self):
        """恢复跨应用时间顺序浏览。"""
        self.filter_trace = None
        self.query.delete(0, "end")
        self.search()

    def timeline(self, trace):
        """可从任意事件或任务定位到同一条完整执行时间线。"""
        self.filter_trace = trace
        self.query.delete(0, "end")
        self.tabs.select(2)
        self.search()

    def detail(self):
        """呈现完整原文、时间及任务归属，可将保存的原始附件导出到选定位置。"""
        data = self.db.detail(int(selected(self.mtree)))
        top = tk.Toplevel(self.root)
        top.title(f"记忆 #{data['id']} · {data['kind']}")
        top.geometry("780x540")
        ttk.Label(top, text=f"{data['occurred_at']}  ·  {data['app']}\n时间线 {data['trace']}").pack(anchor="w", padx=8)
        text = tk.Text(top, wrap="word", padx=8, pady=8)
        text.pack(fill="both", expand=True)
        text.insert("1.0", json.dumps(data["body"], ensure_ascii=False, indent=2))
        text.configure(state="disabled")
        if data["image"] is not None:
            def export():
                """手动选取导出位置，避免把历史附件路径作为写入路径。"""
                dest = filedialog.asksaveasfilename(parent=top, initialfile=data["body"].get("name", f"window-{data['id']}.png"))
                if dest:
                    Path(dest).write_bytes(data["image"])
                    self.db.record(data["trace"], data["app"], "导出附件", {"source_event": data["id"], "destination": dest})
            self.button(top, "导出原始附件", export)
            if data["kind"] == "窗口截图":
                from PIL import Image, ImageTk
                from io import BytesIO
                picture = Image.open(BytesIO(data["image"]))
                picture.thumbnail((740, 340))
                top.preview = ImageTk.PhotoImage(picture)
                ttk.Label(top, image=top.preview).pack()

    def toggle_stop(self):
        """恢复必须由用户显式触发；停止状态同紧急事件一起持久化。"""
        paused = not self.rt.stopped.is_set()
        if paused:
            self.rt.stopped.set()
        self.set_pause(paused)

    def set_pause(self, paused):
        """停止后所有待执行任务保留在队列，恢复时重新检查授权。"""
        with self.db.connect() as c:
            c.execute("UPDATE control_state SET paused=%s WHERE singleton", (paused,))
            self.db.write(c, self.trace, "", "紧急停止" if paused else "恢复执行", {})
        if not paused:
            self.rt.stopped.clear()
        if paused and self.armed:
            self.toggle_demo()
        self.stop_button.configure(text="恢复执行" if paused else "紧急停止  F12")
        self.status.set("已停止派发新动作" if paused else "已恢复任务队列")

    def watch_stop(self):
        """独立线程只检查停止快捷键，确认框或 OCR 运行时仍可阻止下一动作。"""
        while not self.closing.wait(0.04):
            if desktop.user.GetAsyncKeyState(0x7B) & 0x8000 and not self.rt.stopped.is_set():
                self.rt.stopped.set()
                self.messages.put(("stop", None))

    def confirm(self, target, step):
        """工作线程经消息队列请求界面确认；停止或退出时拒绝待处理请求。"""
        result = queue.Queue()
        self.messages.put(("confirm", (target, step, result)))
        while not self.closing.is_set() and not self.rt.stopped.is_set():
            try:
                return result.get(timeout=0.1)
            except queue.Empty:
                continue
        return False

    def worker(self):
        """桌面命令唯一消费者。队列空闲时领取到期任务，演示期间暂停领取。"""
        with ui.UIAutomationInitializerInThread():
            while not self.closing.is_set():
                try:
                    try:
                        trace, target, step, demo = self.worker_input.get(timeout=0.35)
                    except queue.Empty:
                        with self.schedule_gate:
                            job = None if self.armed or self.rt.stopped.is_set() else self.db.claim()
                            self.job_running = job is not None
                        if job:
                            try:
                                self.rt.run_job(job, self.confirm)
                                self.messages.put(("jobs", None))
                            finally:
                                with self.schedule_gate:
                                    self.job_running = False
                        continue
                    try:
                        rows = self.rt.perform(trace, target, step, self.confirm)
                        self.messages.put(("result", (trace, rows, step, demo)))
                    except Exception as error:
                        self.messages.put(("error" if "demonstrated" in step else "failed", str(error)))
                except Exception as error:
                    self.messages.put(("error", str(error)))
                    self.closing.wait(2)

    def indexer(self):
        """索引故障只影响语义排序，已提交的原始数据仍可按原文检索。"""
        try:
            install()
            self.encoder = Encoder()
            while not self.closing.is_set():
                if not self.db.index_one(self.encoder):
                    self.closing.wait(2)
        except Exception as error:
            self.messages.put(("error", f"向量索引已暂停：{error}"))

    def import_sessions(self):
        """不依赖模型的独立入库循环，暂时无法连接数据库时保留磁盘事件等待恢复。"""
        while not self.closing.is_set():
            try:
                if journal.ingest(self.db):
                    continue
            except Exception as error:
                self.messages.put(("error", f"Harness 事件尚待入库：{error}"))
            self.closing.wait(2)

    def poll(self):
        """主线程处理消息及用户显式开始的鼠标演示。"""
        try:
            while not self.messages.empty():
                kind, data = self.messages.get_nowait()
                if kind == "confirm":
                    target, step, result = data
                    ok = not self.rt.stopped.is_set() and messagebox.askyesno("确认桌面操作", f"{target['title']}\n{json.dumps(step, ensure_ascii=False)}", default="no")
                    result.put(ok and not self.rt.stopped.is_set())
                elif kind == "result":
                    trace, rows, step, demo = data
                    if "demonstrated" not in step:
                        self.busy = False
                    if trace != self.trace:
                        continue
                    self.ctree.delete(*self.ctree.get_children())
                    self.controls = {str(i): row for i,row in enumerate(rows)}
                    for i,item in self.controls.items():
                        loc = item["locator"]
                        self.ctree.insert("", "end", iid=i, values=(item.get("name","受保护"),loc["type"],loc["id"],item.get("value","")))
                    if demo and not step.get("private"):
                        self.add_step(step)
                    self.status.set("操作完成，结果已写入长期记忆。")
                elif kind == "jobs":
                    self.refresh_jobs()
                elif kind == "stop":
                    self.set_pause(True)
                else:
                    if kind == "failed":
                        self.busy = False
                    self.status.set(data)
            if self.armed:
                self.sample_demo()
        except Exception as error:
            self.status.set(str(error))
        finally:
            if not self.closing.is_set():
                self.root.after(45, self.poll)

    def sample_demo(self):
        """只记录目标窗口内新按下的左键或 F8；用户键入的字符不会被全局监听。"""
        pressed = bool(desktop.user.GetAsyncKeyState(1) & 0x8000)
        f8 = bool(desktop.user.GetAsyncKeyState(0x77) & 0x8000)
        edge = (pressed and not self.was_pressed) or (f8 and not self.was_f8)
        self.was_pressed, self.was_f8 = pressed, f8
        if edge and not self.private.get():
            self.rt.check(self.target)
            step = desktop.demonstration(self.target)
            if step:
                self.add_step(step)
                # 示范者自己触发了动作，后台仅采集结果，不重发刚记录的鼠标动作。
                self.worker_input.put((self.trace, self.target, {"op":"observe","demonstrated":len(self.steps)}, False))

    def close(self):
        """先停止派发并等待后台任务落库，再释放独占桌面锁。"""
        self.closing.set()
        self.rt.stopped.set()
        self.status.set("正在结束后台任务并保存状态…")
        def finish():
            if any(t.is_alive() for t in self.threads):
                self.root.after(100, finish)
                return
            self.desktop_lock.close()
            self.root.destroy()
        finish()


def main():
    """启动时验证本机数据库，首次认证成功后可为当前 Windows 用户保存密码。"""
    root = tk.Tk()
    root.withdraw()
    try:
        db = Memory(password=credentials.load())
        try:
            db.initialize()
        except psycopg.OperationalError:
            password = simpledialog.askstring("本机 PostgreSQL", "数据库密码（127.0.0.1）", show="*", parent=root)
            if password is None:
                root.destroy()
                return
            db = Memory(password=password)
            db.initialize()
            credentials.save(password)
        Studio(root, db)
        root.deiconify()
        root.mainloop()
    except Exception as error:
        messagebox.showerror("ZBrain 启动失败", str(error), parent=root)
        root.destroy()


if __name__ == "__main__":
    main()
