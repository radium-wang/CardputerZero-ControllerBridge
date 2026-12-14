#!/usr/bin/python3
"""APPLaunch application for the 320x170 Cardputer Zero LCD."""

import argparse
import os
import select
import signal
import struct
import subprocess
import threading
import time
from pathlib import Path
from queue import SimpleQueue

import hardware
from display import FEEDBACK_ROWS, INK, Screen, pack

EVENT = struct.Struct("@llHHi")
KEYS = {
    1: "esc",
    102: "esc",
    15: "tab",
    109: "tab",
    28: "enter",
    57: "enter",
    50: "m",
    103: "up",
    108: "down",
    105: "left",
    106: "right",
    17: "up",
    31: "down",
    30: "left",
    32: "right",
    45: "down",
    33: "up",
    44: "left",
    46: "right",
    16: "quit",
}
TABS = ["home", "manage", "test", "diag"]
BACK = {"guide": "manage", "results": "guide", "confirm": "home", "gyro": "test"}


class App:
    def __init__(self, auto_start=True):
        self.auto_start = auto_start
        self.pad = hardware.Pad()
        self.tab = self.focus = self.feedback_row = self.width = 0
        self.drawer = False
        self.page = "home"
        self.state = {"known": [], "linked": [], "running": False, "usb": "检查中"}
        self.note = ""
        self.pending = None
        self.queue = SimpleQueue()
        self.found = []
        self.next_status = self.stop_at = self.next_probe = 0
        self.dirty = True

    def goto(self, page):
        if self.pad.effect is not None:
            self.effect(None)
        self.page = page
        if page in TABS:
            self.tab = TABS.index(page)
        elif page in ("feedback", "gyro"):
            self.tab = 2
        elif page in ("guide", "results"):
            self.tab = 1
        elif page == "confirm":
            self.tab = 0
        self.note = ""
        self.focus = self.feedback_row = 0
        self.dirty = True
        if page == "gyro":
            self.pad.q = (1.0, 0.0, 0.0, 0.0)

    def schedule(self, action, address=None):
        if self.pending:
            if self.pending == "status" and action != "status":
                self.deferred = (action, address, self.page)
            return
        self.deferred = None
        self.pending = action
        page = self.page

        def work():
            try:
                self.queue.put((action, hardware.command(action, address), page))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                print("Controller Bridge:", action, type(exc).__name__, flush=True)
                self.queue.put((action, None, page))

        threading.Thread(target=work, daemon=True).start()

    def update(self, now):
        if not self.queue.empty():
            action, result, page = self.queue.get()
            self.pending = None
            self.next_status = now + 3
            if result is None:
                if self.page == page:
                    self.note = {
                        "status": "状态读取失败",
                        "scan": "搜索失败，请检查蓝牙",
                        "pair": "配对失败，请重新搜索",
                        "connect": "连接失败，请按 PS 键",
                        "start": "启动失败，请检查 USB 和手柄",
                        "stop": "停止失败",
                    }.get(action, "操作失败")
            elif action == "scan":
                self.found = result
                if self.page == page:
                    self.goto("results")
            else:
                if result != self.state and self.page != "feedback":
                    self.focus = 0
                self.state = result
                if self.note == "状态读取失败":
                    self.note = ""
                if action != "status" and self.page == page:
                    self.goto("home")
            self.dirty = True
            # Consume the launch attempt once. Never undo a manual stop or
            # take over USB while the user is navigating or testing feedback.
            launch = self.auto_start and action == "status" and result is not None
            if launch:
                self.auto_start = False
            if self.deferred and self.deferred[2] == self.page:
                self.schedule(*self.deferred[:2])
            elif (
                launch and self.page == "home" and not self.drawer
                and result["linked"] and result["usb"] == "接口可用" and not result["running"]
            ):
                self.schedule("start")
        if now >= self.next_status and not self.pending:
            self.schedule("status")
        if now >= self.next_probe:
            before = self.pad.path
            self.pad.probe()
            self.next_probe = now + 1
            if self.pad.path != before:
                self.dirty = True
        if self.pad.melody is not None and (code := self.pad.melody.poll()) is not None:
            self.effect(None)
            self.note = "播放完毕" if not code else "播放失败，请检查蓝牙"
        elif self.pad.effect is not None and now >= self.stop_at:
            self.effect(None)

    def content(self):
        s = self.state
        known = s["known"]
        linked = s["linked"]
        paired = bool(known or linked)
        name = hardware.NAMES.get(s.get("model"), "DualSense")
        usb = s["usb"]
        bt = "已连接" if linked else "已配对 · 已断开" if known else "尚未配对"
        start = ("连接", "connect") if known and not linked else ("配对手柄", "guide")
        if self.page == "home":
            lines = [("手柄 · 蓝牙", name if linked else bt), ("电脑 · USB-C2", usb)]
            if s["running"]:
                title = "正在接收" if usb == "电脑已识别" else "左侧开关向上拨至 Slave"
                buttons = [("停止接收", "confirm")]
            elif not linked:
                title = "手柄已断开" if known else "等待手柄"
                buttons = [start]
            elif usb != "接口可用":
                title = "检查 USB-C2"
                buttons = [("连接诊断", "diag")]
            else:
                title = "可以启动接收"
                buttons = [("启动接收", "start")]
            return "手柄接收器", title, lines, buttons
        if self.page == "manage":
            return (
                "手柄管理",
                name if paired else "尚无已配对手柄",
                [("连接", bt)] if paired else [("可添加 DualSense 或 DualSense Edge。",)],
                []
                if s["running"]
                else ([start] if not linked else []) + ([("配对其他手柄", "guide")] if paired else []),
            )
        if self.page == "guide":
            return (
                "配对手柄",
                "让灯条闪起来",
                [("手柄关机后，长按 PS + Create。",), ("看到灯条快速闪烁后开始搜索。",)],
                [("搜索附近手柄", "scan")],
            )
        if self.page == "results":
            index = getattr(self, "index", 0) % max(1, len(self.found))
            if self.found:
                return (
                    "搜索结果",
                    f"发现 {len(self.found)} 支手柄",
                    [
                        ("手柄型号", hardware.NAMES[self.found[index][1]]),
                        ("蓝牙地址尾号", self.found[index][0][-5:]),
                    ],
                    [("配对并连接", "pair")]
                    + ([("下一支", "next")] if len(self.found) > 1 else [])
                    + [("重新搜索", "scan")],
                )
            return "搜索结果", "未找到手柄", [("确认灯条快速闪烁，重新搜索。",)], [("重新搜索", "scan")]
        if self.page == "confirm":
            return (
                "停止接收",
                "结束本次接收？",
                [("电脑上的手柄连接将断开。",)],
                [("取消", "home"), ("停止接收", "stop")],
            )
        message = {
            "ADB 正在使用": "在设置中关闭 ADB 调试。",
            "接口被占用": "请先释放 USB-C2。",
            "电脑已识别": "USB 已连接，电脑端显示 DualSense。",
        }.get(usb, "左侧开关上拨至 Slave，接右侧 USB-C2。")
        return "连接诊断", usb, [("手柄", bt), (message,)], [("刷新", "status")]

    def effect(self, value):
        if value is not None and (self.state["running"] or self.pending == "start"):
            self.note = "请先停止接收"
            return
        if value in hardware.GRIPS and not self.pad.bt:
            self.note = "请用蓝牙连接 DualSense 或 Edge"
            return
        try:
            self.pad.output(value)
            self.stop_at = time.monotonic() + (18 if value in hardware.GRIPS else 4)
            self.note = {
                None: "已停止",
                "left": "左握把 · 小星星",
                "right": "右握把 · 小星星",
                "both": "双握把 · 小星星",
                "L2": "请按 L2 · 4 秒",
                "R2": "请按 R2 · 4 秒",
            }[value]
        except OSError:
            self.note = "请连接 DualSense 或 Edge"
            self.pad.effect = None
        self.dirty = True

    def key(self, key):
        self.dirty = True
        if key == "esc":
            if self.drawer:
                self.drawer = False
            elif self.page in BACK:
                self.goto(BACK[self.page])
            else:
                if self.pad.effect is not None:
                    self.effect(None)
                self.drawer = True
            return
        if self.drawer:
            if key in ("up", "down"):
                self.goto(TABS[(self.tab + (1 if key == "down" else -1)) % 4])
            elif key in ("left", "enter"):
                self.drawer = False
            return
        if self.page == "gyro":
            if key == "m":
                self.goto("test")
            elif key == "enter":
                self.pad.q = (1.0, 0.0, 0.0, 0.0)
            return
        if self.page in ("test", "feedback"):
            if key == "tab":
                self.goto("feedback" if self.page == "test" else "test")
            elif key == "m" and self.page == "test":
                self.goto("gyro")
            elif self.page == "test" and key == "enter" and self.pad.model == "edge":
                self.pad.rear = not self.pad.rear
            elif self.page == "feedback":
                row = FEEDBACK_ROWS[self.feedback_row]
                if key == "enter":
                    value = row[self.focus][0]
                    self.effect(None if value == self.pad.effect else value)
                elif key in ("left", "right"):
                    self.focus = (self.focus + (1 if key == "right" else -1)) % len(row)
                elif key in ("up", "down"):
                    step = 1 if key == "down" else -1
                    self.feedback_row = (self.feedback_row + step) % len(FEEDBACK_ROWS)
                    self.focus = min(self.focus, len(FEEDBACK_ROWS[self.feedback_row]) - 1)
            return
        buttons = self.content()[3]
        if not buttons or self.pending not in (None, "status"):
            return
        self.focus %= len(buttons)
        if key in ("left", "right", "up", "down"):
            self.focus = (self.focus + (1 if key in ("right", "down") else -1)) % len(buttons)
        elif key == "enter":
            action = buttons[self.focus][1]
            if action in ("guide", "home", "diag", "confirm"):
                self.goto(action)
            elif action == "next":
                self.index = (getattr(self, "index", 0) + 1) % len(self.found)
            else:
                self.note = ""
                address = None
                if action == "connect":
                    address = self.state["known"][0]
                if action == "pair":
                    address = self.found[getattr(self, "index", 0) % len(self.found)][0]
                if action == "scan":
                    self.index = 0
                self.schedule(action, address)

    def draw(self):
        ui = Screen(self.tab)
        if self.tab == 2:
            title = (
                hardware.NAMES[self.pad.model]
                if self.pad.path
                else hardware.NAMES.get(self.state.get("model"), "等待手柄")
                if self.state["linked"]
                else "等待手柄"
            )
            ui.text(10, 15, title, INK, 16)
            if self.page == "gyro":
                ui.gyro(self.pad)
            elif self.page == "test":
                ui.pad(self.pad)
            else:
                ui.feedback(self.feedback_row, self.focus, self.note)
        else:
            label, head, lines, buttons = self.content()
            ui.text(10, 15, label, ui.key)
            ui.text(10, 45, head, INK, 18)
            if self.pending not in (None, "status"):
                lines = [("正在搜索…" if self.pending == "scan" else "正在处理…",)]
            elif self.note:
                lines = [(self.note,)]
            for j, line in enumerate(lines):
                ui.text(10, 74 + j * 18, line[0], ui.sub if len(line) > 1 else INK)
                if len(line) > 1:
                    ui.text(118, 74 + j * 18, line[1])
            x = 10
            for j, (label, _) in enumerate(buttons):
                x = ui.button(x, 122, label, self.focus == j and not self.drawer)
            ui.hints([("Esc", "返回" if self.page in BACK else "页签")], 10)
        if self.page != "gyro":
            ui.rail(self.width)
        return ui.image


def check():
    app = App()
    app.state = hardware.status()

    def report(name):
        frame = pack(app.draw())
        assert len(frame) == 108800 and len(set(frame)) > 10
        print(
            name,
            *(
                l
                for l in Path("/proc/self/status").read_text().splitlines()
                if l.startswith(("VmRSS", "VmHWM"))
            ),
        )

    report("home")
    for key in ["esc", "down", "down", "esc"]:
        app.key(key)
    assert app.page == "test" and not app.drawer
    for i in range(12):
        app.key("tab")
        assert app.page == ("test" if i % 2 else "feedback")
    report("test")
    app.key("m")
    assert app.page == "gyro"
    report("gyro")
    app.key("esc")
    assert app.page == "test"
    print(
        "USB:",
        app.state["usb"],
        "paired:",
        len(app.state["known"]),
        "connected:",
        len(app.state["linked"]),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-auto-start", action="store_true", help="Open the UI without starting USB")
    args = parser.parse_args()
    if args.check:
        check()
        return
    app = App(auto_start=not args.no_auto_start)
    keyboard = os.getenv("APPLAUNCH_LINUX_KEYBOARD_DEVICE") or "/dev/input/cardputer-zero-internal"
    lcd = os.getenv("APPLAUNCH_LINUX_FBDEV_DEVICE") or "/dev/fb0"
    pressed = None
    next_frame = 0

    def stop(*args):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    try:
        with open(lcd, "r+b", buffering=0) as fb, open(keyboard, "rb", buffering=0) as keys:
            while True:
                now = time.monotonic()
                if pressed and now - pressed >= 0.75:
                    break
                app.update(now)
                target = 72 if app.drawer else 0
                if (
                    app.pending not in ("start", "stop")
                    and now >= next_frame
                    and (app.dirty or app.width != target)
                ):
                    step = max(3, round(abs(target - app.width) * 0.32))
                    app.width += min(step, max(-step, target - app.width))
                    fb.seek(0)
                    if fb.write(pack(app.draw())) != 108800:
                        raise OSError("Short LCD frame")
                    app.dirty = False
                    next_frame = now + 1 / 45
                fds = [keys]
                if app.pad.fd is not None:
                    fds.append(app.pad.fd)
                ready = select.select(fds, [], [], 0.014 if app.dirty or app.width != target else 0.06)[
                    0
                ]
                if keys in ready:
                    data = os.read(keys.fileno(), EVENT.size * 32)
                    if not data:
                        break
                    for _, _, kind, code, value in EVENT.iter_unpack(data):
                        key = KEYS.get(code)
                        if kind != 1 or not key or app.pending in ("start", "stop"):
                            continue
                        if key == "esc":
                            if value == 1:
                                pressed = time.monotonic()
                            elif value == 0 and pressed:
                                pressed = None
                                app.key("esc")
                        elif value == 1 or value == 2 and key in ("left", "right", "up", "down"):
                            if key == "quit":
                                return
                            app.key(key)
                if app.pad.fd in ready:
                    try:
                        for _ in range(32):
                            packet = os.read(app.pad.fd, 128)
                            if not packet:
                                raise OSError()
                            app.pad.input(packet)
                            if app.page in ("test", "gyro"):
                                app.dirty = True
                    except BlockingIOError:
                        pass
                    except OSError:
                        app.pad.close()
    except KeyboardInterrupt:
        pass
    finally:
        hardware.cancel_commands()
        app.pad.close()


if __name__ == "__main__":
    main()
