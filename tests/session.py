"""Opt-in hardware test. Requires an idle Zero, a paired and connected
DualSense, a free USB-C2 port and noninteractive approval for ds5b.
Only the keyboard and LCD are substituted. The USB relay is real.
"""

import os
import struct
import subprocess
import sys
import time
from pathlib import Path

app = Path("/usr/lib/ds5b/applaunch.py")
sys.path.insert(0, str(app.parent))
import hardware


def active():
    return hardware.run("systemctl", "show", "ds5b.service", "-p", "ActiveState", "--value")


def released():
    return active() == "inactive" and all(
        not hardware.read(p) for p in Path("/sys/class/udc").glob("*/function")
    ) and not Path("/sys/kernel/config/usb_gadget/cardputerzero_ds5").exists()


def wait_for(predicate, timeout=15):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f"{predicate.__name__} timed out with service {active()}")
        time.sleep(0.08)


def exercise(mode):
    assert released()
    state = hardware.status()
    assert state["linked"] and state["usb"] == "接口可用"
    lcd = os.memfd_create("ds5b-test")
    keys, send = os.pipe()
    ui = subprocess.Popen(
        [sys.executable, "-B", app],
        env={
            **os.environ,
            "APPLAUNCH_LINUX_FBDEV_DEVICE": f"/proc/self/fd/{lcd}",
            "APPLAUNCH_LINUX_KEYBOARD_DEVICE": f"/proc/self/fd/{keys}",
        },
        pass_fds=(keys, lcd),
    )

    def key(code, long=False):
        for value in (1, 0):
            os.write(send, struct.pack("@llHHi", 0, 0, 1, code, value))
            if long:
                break
        time.sleep(0.2)

    try:
        wait_for(lambda: active() == "active")
        time.sleep(0.8)
        assert ui.poll() is None and os.fstat(lcd).st_size == 108800
        assert any("cardputerzero_ds5" in hardware.read(p) for p in Path("/sys/class/udc").glob("*/function"))
        print(mode, "auto-started, USB bound", flush=True)
        if mode == "manual":
            key(28)
            key(106)
            key(28)
            wait_for(released)
            time.sleep(4)
            assert released() and ui.poll() is None
            print("Manual stop persisted across refresh", flush=True)
            key(28)
            wait_for(lambda: active() == "active")
            time.sleep(0.8)
            key(1, long=True)
        elif mode == "kill":
            ui.kill()
        else:
            key(16)
        result = ui.wait(timeout=5)
        assert result == (-9 if mode == "kill" else 0)
        wait_for(released)
        print("PASS", mode, "relay inactive and USB released", flush=True)
    finally:
        if ui.poll() is None:
            ui.terminate()
            ui.wait(timeout=5)
        for fd in (keys, send, lcd):
            os.close(fd)


if __name__ == "__main__":
    if sys.argv[1:] != ["--live-usb"]:
        raise SystemExit("Pass --live-usb to exercise a real connected controller and USB port")
    for scenario in ("quit", "manual", "kill"):
        exercise(scenario)
