"""由 Electron 管理按需打开的桌面技能窗口，父进程管道关闭时释放执行锁。"""
import os
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog

import psycopg

import credentials
import control_pipe
from memory import Memory
from studio import Studio


def run():
    """后台启动不弹窗。数据库需要首次配置时，只在用户打开应用菜单后请求密码。"""
    root = tk.Tk()
    root.withdraw()
    studio = None

    def activate():
        """面板打开期间独占桌面执行权并承载演示，关闭时后台插件可继续领取任务。"""
        nonlocal studio
        if studio is None:
            db = Memory(password=credentials.load())
            try:
                db.initialize()
            except psycopg.OperationalError:
                password = simpledialog.askstring("DeepSeek Harness · 桌面技能", "本机 PostgreSQL 密码", show="*", parent=root)
                if password is None:
                    return
                db = Memory(password=password)
                db.initialize()
                credentials.save(password)
            studio = Studio(root, db)
            root.protocol("WM_DELETE_WINDOW", studio.close)
        root.deiconify()
        root.lift()
        root.focus_force()

    def poll():
        """仅在控制管道可读时消费“显示”请求，避免阻塞 Tk 或原生模块。EOF 表示 Harness 已退出。"""
        count = control_pipe.available()
        if count is None:
            if studio:
                studio.close()
            else:
                root.destroy()
            return
        if count:
            os.read(sys.stdin.fileno(), count)
            try:
                activate()
            except Exception as error:
                messagebox.showerror("DeepSeek Harness · 桌面技能", str(error), parent=root)
        root.after(100, poll)

    root.after(0, poll)
    root.mainloop()
