"""统一的桌面操作与任务执行入口。先记意图，再派发，最后记结果和目标窗口实际状态。"""
from threading import Event
import re

import desktop


class Stopped(RuntimeError):
    """表示授权拒绝或用户停止，调度器不再执行后续步骤。"""


class Runtime:
    """窗口授权和每步检查用于交互操作、演示与定时回放三个入口。"""

    def __init__(self, memory):
        self.memory = memory
        self.stopped = Event()

    def check(self, target):
        """授权撤销、紧急停止或窗口变化时停止派发。"""
        if self.stopped.is_set():
            raise Stopped("紧急停止已启用")
        if not self.memory.allowed(target["app"]):
            raise Stopped("目标应用尚未授权或已撤销")
        desktop.current(target)

    def observe(self, trace, target, private=False, require_visual=True):
        """完整保存读取的控件和图片；识别错误也保留已采集数据并报告具体失败。"""
        app = target["app"]
        self.check(target)
        if private:
            self.memory.record(trace, app, "隐私观察", {"content": "已省略"})
            return []
        try:
            rows = desktop.read_controls(desktop.current(target))
        except Exception as error:
            # 控件识别失败时无法排除密码框，跳过整张图片。恢复窗口仍可继续。
            self.memory.record(trace, app, "控件不可用", {"reason":str(error)})
            if require_visual:
                raise
            return []
        self.memory.record(trace, app, "控件树", dict(window=target, controls=rows))
        if any(row["protected"] for row in rows):
            self.memory.record(trace, app, "受保护窗口", {"visual": "窗口含密码控件，未保存图片及 OCR"})
            return rows
        try:
            image = desktop.capture(target)
        except (OSError, RuntimeError) as error:
            self.memory.record(trace, app, "截图不可用", {"reason":str(error)})
            if require_visual:
                raise
            return rows
        image_id = self.memory.record(trace, app, "窗口截图", {"window": target}, image)
        try:
            ocr = desktop.recognize(image)
        except Exception as error:
            self.memory.record(trace, app, "OCR 不可用", {"screenshot_event":image_id, "reason":str(error)})
            if require_visual:
                raise
            return rows
        self.memory.record(trace, app, "OCR", {"screenshot_event": image_id, **ocr})
        return rows

    def perform(self, trace, target, step, confirm):
        """写操作默认逐次确认；用户明确标记为常规的已审阅步骤可复用。坐标与键盘始终确认。"""
        op = step["op"]
        app = target["app"]
        private = step.get("private", False)
        recorded = {"op": op, "private": True} if private else step
        intent = self.memory.record(trace, app, "操作请求", {"window": target, "step": recorded})
        try:
            self.check(target)
            if op == "observe":
                rows = self.observe(trace, target, private)
                result = {"count": len(rows)}
            else:
                if op not in ("show", "key", "click", "invoke", "value"):
                    raise ValueError("未知操作")
                # 同时保留变更前后的可观察状态，便于事后还原本次修改的输入及结果。
                self.observe(trace, target, private, require_visual=False)
                # 鼠标与键盘可能作用于动态内容，必须现场复核；其余写操作仅在用户审阅后免重复确认。
                sensitive = False
                if op in ("invoke", "value"):
                    control = desktop.find_control(desktop.current(target), step["selector"])
                    label = f"{control.Name} {control.AutomationId}".strip()
                    sensitive = not label or bool(re.search(
                        r"删除|清空|覆盖|付款|支付|转账|提交|发送|卸载|格式化|确认|授权|"
                        r"delete|erase|remove|overwrite|pay|transfer|submit|send|purchase|confirm|grant|uninstall",
                        label, re.I))
                if op in ("click", "key") or sensitive or (op != "show" and not step.get("routine")):
                    approved = confirm(target, recorded)
                    self.memory.record(trace, app, "操作确认", {"request": intent, "approved": approved})
                    if not approved:
                        raise Stopped("用户拒绝本次操作")
                self.check(target)
                result = desktop.apply_step(target, step, lambda: self.check(target), trace)
                if private:
                    result = {"dispatched": True, "private": True}
                self.memory.record(trace, app, "操作已派发", {"request": intent, "result": result})
                rows = self.observe(trace, target, private, require_visual=False)
            self.memory.record(trace, app, "操作完成", {"request": intent, "result": result})
            return rows
        except Exception as error:
            # 敏感步骤的底层错误可能回显参数，保留类型即可避免写入输入值。
            reason = type(error).__name__ if private else str(error)
            self.memory.record(trace, app, "操作中止", {"request": intent, "error": reason})
            if private and not isinstance(error, Stopped):
                raise RuntimeError(f"隐私步骤失败（{reason}）") from None
            raise

    def recover(self):
        """调用者持有唯一桌面调度锁；进程崩溃后保留已派发记录，不自动重放未确认结果。"""
        with self.memory.connect() as c:
            rows = c.execute("""UPDATE jobs j SET state='interrupted' FROM skills s
                                WHERE j.skill=s.id AND j.state='running' RETURNING j.id,s.app""").fetchall()
            for row in rows:
                self.memory.write(c, row["id"], row["app"], "任务中断", {"reason": "上次执行进程已退出"})

    def run_job(self, row, confirm):
        """同名多窗口要求重新绑定；任务之间串行发送输入，避免互相争夺焦点。"""
        job = row["id"]
        try:
            targets = [w for w in desktop.windows() if (w["app"], w["title"]) == (row["app"], row["title"])]
            if len(targets) != 1:
                raise ValueError(f"目标窗口匹配数为 {len(targets)}，请打开唯一的目标窗口")
            for step in row["steps"]:
                self.perform(job, targets[0], step, confirm)
        except Stopped as error:
            self.memory.finish(job, "cancelled", str(error))
        except Exception as error:
            self.memory.finish(job, "failed", str(error))
        else:
            self.memory.finish(job, "done")
