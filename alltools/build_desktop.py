"""在 Windows 上检查环境并构建 DeepSeek Harness 的 x64 未签名安装包。"""

import ctypes
import json
import os
from pathlib import Path
import queue
import re
import tarfile
import zipfile
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from build_environment import node_runtime, prepare_system, select_mirrors


TOOL = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()
OUTPUT = Path("apps/desktop/.desktop-build/targets/win-x64/tk-builds")
SCRIPT = "package:desktop:win:x64:unsigned"


class Build:
    """每次运行独立持有进程和取消信号，后台线程只通过消息队列更新界面。"""

    def __init__(self, root, check, install):
        """固定启动时选择的项目和选项，避免打包途中切换目标。"""
        self.root = root
        self.check = check
        self.install = install
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.process = None
        self.env = os.environ.copy()
        # Python 会将 Windows 环境变量名转成大写。项目复制环境后按原大小写查找 VS 和系统工具。
        for key in ("ProgramFiles(x86)", "ProgramFiles", "SystemRoot", "ComSpec", "ProgramData"):
            if key.upper() in self.env:
                self.env[key] = self.env.pop(key.upper())
        self.env["NODE_OPTIONS"] = "--max-old-space-size=8192"
        self.env["NO_COLOR"] = "1"

    def command(self, title, args, cwd):
        """逐行传递输出，过滤运行时测试网址中的令牌，非零退出码终止后续步骤。"""
        if self.cancel.is_set():
            raise InterruptedError
        self.events.put(("stage", title))
        with subprocess.Popen(args, cwd=cwd, env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            self.process = proc
            if self.cancel.is_set():
                self.stop()
            for raw in proc.stdout:
                # Node 输出 UTF-8，中文 Windows 的 MSVC 也可能按系统代码页输出。
                try:
                    line = raw.decode("utf-8")
                except UnicodeDecodeError:
                    line = raw.decode("mbcs", errors="replace")
                line = line.replace("\r\n", "\n")
                line = re.sub(r"(?i)([?&]token=)[^&\s]+", r"\1***", line)
                self.events.put(("log", line))
            code = proc.wait()
            self.process = None
        if self.cancel.is_set():
            raise InterruptedError
        if code == 3010:
            raise RuntimeError("系统组件安装完成，请重启 Windows 后重新打包。")
        if code:
            raise RuntimeError(f"{title}失败，退出码 {code}。请查看上方日志。")

    def stop(self):
        """只结束本次启动的命令树，避免遗留 pnpm 派生的编译进程。"""
        self.cancel.set()
        proc = self.process
        if proc and proc.poll() is None:
            result = subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                                    capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode and proc.poll() is None:
                self.events.put(("log", "无法停止编译进程，请检查当前用户权限。\n"))

    def run(self):
        """检查项目和工具版本，按项目的锁文件安装依赖，再执行官方打包脚本。"""
        try:
            manifest = self.root / "package.json"
            if not manifest.is_file():
                raise ValueError("请选择含 package.json 的 deepseek-harness 根目录。")
            project = json.loads(manifest.read_text(encoding="utf-8"))
            if SCRIPT not in project["scripts"] or project["name"] != "@deepseek-ai/dsh-root":
                raise ValueError("所选目录不含 DeepSeek Harness 的 Windows 打包脚本。")
            if project["packageManager"] != "pnpm@11.28.5":
                raise ValueError("项目的 pnpm 版本已变化，请同步调整工具中的版本。")
            # 官方安装包需要写入构建提交号。提前说明缺少 Git 元数据的恢复方式。
            if not (self.root / ".git").exists():
                raise ValueError("项目缺少 .git，请完整解压便携包或选择已克隆的项目根目录。")

            select_mirrors(self)
            cli = node_runtime(self)
            prepare_system(self)
            self.command("检查 Node.js", [cli[0], "--version"], self.root)
            self.command("检查 pnpm", cli + ["--version"], self.root)
            if self.install or not (self.root / "node_modules/.bin/tsx.cmd").exists():
                self.command("安装锁定依赖", cli + ["install", "--frozen-lockfile",
                             "--reporter=append-only"], self.root)

            # 此分支的未签名版只需应用标识，已有的个人配置不能覆盖。
            config = self.root / "apps/desktop/.env.windows"
            if not config.exists():
                with config.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write("DSH_DESKTOP_APP_ID=com.deepseek.dsh\n")
                self.events.put(("log", "已创建本地 .env.windows，仅包含应用标识。\n"))
            if self.check:
                self.command("检查打包环境", cli + ["run", SCRIPT, "--check"], self.root)
                self.events.put(("done", "环境检查通过，可以开始打包。"))
            else:
                # 用独立输出目录保留用户正在运行的旧版，避免 Windows 拒绝覆盖已打开的 EXE。
                build_id = time.strftime("%Y%m%d-%H%M%S")
                self.env["DSH_TK_BUILD_ID"] = build_id
                output = self.root / OUTPUT / build_id
                output.mkdir(parents=True)
                self.command("编译并打包", cli + ["run", SCRIPT], self.root)
                # 不能把上一次遗留的安装包误报为本次成功产物。
                files = list(output.glob("*.exe"))
                if not files:
                    raise RuntimeError("打包命令已结束，但没有找到新生成的 EXE。")
                self.events.put(("log", "\n安装包位置\n" + str(files[0]) + "\n"))
                self.events.put(("done", f"已生成 {files[0].name}"))
        except InterruptedError:
            self.events.put(("stopped", "已停止，本次未确认生成安装包。"))
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError,
                tarfile.TarError, zipfile.BadZipFile) as error:
            self.events.put(("error", str(error)))


class Window:
    """主线程负责 Tk 控件、进度显示和用户操作。"""

    def __init__(self, root):
        """按项目路径、构建操作、运行日志的顺序组织窗口。"""
        self.root = root
        self.job = None
        root.title("DeepSeek Harness · Windows 打包工具")
        # 随系统字体缩放窗口，避免高 DPI 下工具栏右侧按钮被挤出可见范围。
        scale = root.winfo_fpixels("1i") / 96
        width = min(round(920 * scale), root.winfo_screenwidth() - 48)
        height = min(round(640 * scale), root.winfo_screenheight() - 100)
        root.geometry(f"{width}x{height}")
        root.minsize(min(width, round(800 * scale)), min(height, round(510 * scale)))
        root.configure(bg="#f4f6fa")
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Microsoft YaHei UI", 10), background="#f4f6fa", foreground="#172942")
        style.configure("TButton", padding=(14, 8), background="#e3eaf3", borderwidth=0)
        style.map("TButton", background=[("active", "#d6e2f2")])
        style.configure("Go.TButton", background="#195ec6", foreground="white")
        style.map("Go.TButton", background=[("disabled", "#8ba5c7"), ("active", "#104ca7")])
        frame = ttk.Frame(root, padding=24)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(6, weight=1)
        ttk.Label(frame, text="DeepSeek Harness", font=("Segoe UI", 20, "bold")).grid(row=0, sticky="w")
        ttk.Label(frame, text="Windows x64  /  未签名安装包", foreground="#466386").grid(row=0, column=1)
        ttk.Label(frame, text="项目根目录").grid(row=1, sticky="w", pady=(16, 5))
        self.path = tk.StringVar(value=str(TOOL.parent.parent))
        style.configure("TEntry", padding=8)
        self.entry = ttk.Entry(frame, textvariable=self.path, font=("Segoe UI", 10))
        self.entry.grid(row=2, sticky="ew", padx=(0, 10))
        self.browse = ttk.Button(frame, text="选择目录…", command=self.choose)
        self.browse.grid(row=2, column=1, sticky="ew")
        bar = ttk.Frame(frame)
        bar.grid(row=3, columnspan=2, sticky="ew", pady=16)
        self.go = ttk.Button(bar, text="开始打包", style="Go.TButton", command=lambda: self.start(False))
        self.check = ttk.Button(bar, text="安装并检查环境", command=lambda: self.start(True))
        self.stop = ttk.Button(bar, text="停止", command=self.request_stop, state="disabled")
        for button in (self.go, self.check, self.stop):
            button.pack(side="left", padx=(0, 8))
        self.install = tk.BooleanVar(value=True)
        self.option = ttk.Checkbutton(bar, text="按锁文件安装依赖", variable=self.install)
        self.option.pack(side="left")
        ttk.Button(bar, text="打开输出目录", command=self.open_output).pack(side="right")
        self.status = ttk.Label(frame, text="国内源优先  ·  自动安装缺失组件", wraplength=round(590 * scale))
        self.status.grid(row=4, column=0, sticky="w")
        self.timer = ttk.Label(frame, text="00:00")
        self.timer.grid(row=4, column=1, sticky="e")
        self.progress = ttk.Progressbar(frame, mode="indeterminate", length=300)
        self.progress.grid(row=5, columnspan=2, sticky="ew", pady=(8, 12))
        self.log = ScrolledText(frame, font=("Consolas", 10), bg="#132035", fg="#e3ebfa",
                                wrap="word", relief="flat", padx=14, pady=12, state="disabled")
        self.log.grid(row=6, columnspan=2, sticky="nsew")
        self.append("已集成 Node 24 和 pnpm。首次使用请联网，点击「安装并检查环境」。\n"
                    "国内源优先使用 npmmirror、华为云和清华镜像。微软构建工具可能请求管理员权限。\n"
                    "打包完成后，点击「打开输出目录」查看安装包和 win-unpacked 文件夹。\n")

    def append(self, text):
        """批量写入日志，限制保留行数，避免大型编译输出拖慢界面。"""
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.delete("1.0", "end-5000lines")
        self.log.see("end")
        self.log.configure(state="disabled")

    def choose(self):
        """只在选中目录时更新路径。"""
        folder = filedialog.askdirectory(title="选择 DeepSeek Harness 根目录")
        if folder:
            self.path.set(str(Path(folder)))

    def open_output(self):
        """打开实际产物目录，未生成时给出提示。"""
        folders = sorted((Path(self.path.get()) / OUTPUT).glob("*/*.exe"))
        if not folders:
            messagebox.showinfo("暂无输出", "请先选择正确的项目并完成打包。")
            return
        os.startfile(folders[-1].parent)

    def busy(self, running):
        """同一窗口仅允许一个打包任务，防止两个进程写入相同目录。"""
        for widget in (self.entry, self.browse, self.go, self.check, self.option):
            widget.configure(state="disabled" if running else "normal")
        self.stop.configure(state="normal" if running else "disabled")
        if running:
            self.progress.start(15)
        else:
            self.progress.stop()

    def start(self, check):
        """将命令交给后台执行，主线程持续处理窗口消息。"""
        self.job = Build(Path(self.path.get().strip()).resolve(), check, self.install.get())
        self.busy(True)
        self.started = time.monotonic()
        self.append("\n" + time.strftime("%H:%M:%S") + "  " + str(self.job.root) + "\n")
        threading.Thread(target=self.job.run, daemon=True).start()
        self.poll()

    def poll(self):
        """分批消费命令输出，每次最多处理 500 条以保留界面响应时间。"""
        seconds = int(time.monotonic() - self.started)
        self.timer.configure(text=f"{seconds // 60:02d}:{seconds % 60:02d}")
        lines = []
        for _ in range(500):
            try:
                kind, text = self.job.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                lines.append(text)
                continue
            color = {"done": "#087549", "error": "#b42525"}.get(kind, "#164b94")
            self.status.configure(text=text, foreground=color)
            lines.append("\n" + text + "\n")
            if kind != "stage":
                self.busy(False)
                self.job = None
                break
        if lines:
            self.append("".join(lines))
        if self.job:
            self.root.after(80, self.poll)

    def request_stop(self):
        """停止前提示可能留下未完成的文件。"""
        if messagebox.askyesno("停止当前任务", "停止后可能留下未完成的构建文件，已提权的系统安装器需单独关闭。确定停止吗？"):
            self.job.stop()

    def close(self):
        """运行中不直接关闭窗口，以免留下无人管理的后台进程。"""
        if self.job:
            self.request_stop()
        else:
            self.root.destroy()


if __name__ == "__main__":
    # 打包为单文件后，避免外部编译工具误加载 PyInstaller 的临时 DLL。
    if getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    window = tk.Tk()
    Window(window)
    window.mainloop()
