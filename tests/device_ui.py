"""Exercise actual LCD rendering and keyboard routing with no controller or USB writes."""

import os
import struct
import sys
import zlib
from pathlib import Path
from unittest.mock import patch

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
import applaunch as ui
from display import pack
from hardware import Pad, identify

assert identify({"Name": "DualSense Edge Wireless Controller"}) == "edge"
assert identify({"Name": "DualSense Wireless Controller"}) == "ds5"
assert identify({"Alias": "Renamed", "Modalias": "usb:v054Cp0DF2d0100"}) == "edge"
assert identify({"Name": "Wireless Controller", "Modalias": "usb:v054Cp09CCd0100"}) is None
assert identify({"Name": "Headphones"}) is None

# The first successful status may auto-start once, even across later refreshes.
for linked, usb, active, enabled, expected in (
    (True, "接口可用", False, True, True),
    (False, "接口可用", False, True, False),
    (True, "ADB 正在使用", False, True, False),
    (True, "接口可用", True, True, False),
    (True, "接口可用", False, False, False),
):
    app = ui.App(auto_start=enabled)
    app.next_probe = float("inf")
    app.deferred = None
    with patch.object(app, "schedule") as schedule:
        state = dict(app.state, linked=["test"] if linked else [], usb=usb, running=active)
        app.queue.put(("status", state, "home"))
        app.update(1)
        if expected:
            schedule.assert_called_once_with("start")
        else:
            schedule.assert_not_called()
        schedule.reset_mock()
        app.queue.put(("status", dict(state, usb="接口可用", running=False), "home"))
        app.update(2)
        schedule.assert_not_called()

with patch("hardware.run") as cmd, patch("hardware.status"):
    ui.hardware.command("start")
    assert cmd.call_args.args[-2:] == ("start-app", str(os.getpid()))

# Check actual feedback bytes without touching a device.
pad = Pad()
pad.bt, pad.fd, pad.path = True, 99, "/dev/hidraw-test"
with patch("hardware.os.write", return_value=78) as write:
    for which, expected in (("L2", (5, 33)), ("R2", (33, 5)), (None, (5, 5))):
        pad.output(which)
        packet = write.call_args.args[1]
        assert packet[3] == 12 and (packet[13], packet[24]) == expected
        assert packet[-4:] == struct.pack("<I", zlib.crc32(b"\xa2" + packet[:-4]))
with patch("hardware.subprocess.Popen") as launch:
    launch.return_value.poll.return_value = None
    for side in ("left", "right", "both"):
        pad.output(side)
        assert launch.call_args.kwargs["env"]["DS5B_OWNER_PID"] == str(os.getpid())
        assert launch.call_args.args[0][1:] == ["--melody", side, "--hidraw", pad.path]
        pad.output(None)
        assert pad.effect is None and pad.melody is None
    assert launch.return_value.terminate.call_count == 3

# Exercise the 3/2/1 grid through the actual key handler.
app = ui.App()
app.pad = pad
app.goto("feedback")
with patch("hardware.subprocess.Popen") as launch, patch("hardware.os.write", return_value=78):
    launch.return_value.poll.return_value = None
    for key, expected in (("left", "both"), ("right", "left"), ("right", "right"), ("right", "both")):
        app.key(key)
        app.key("enter")
        assert app.pad.effect == expected and launch.call_args.args[0][2] == expected
        assert len(pack(app.draw())) == 108800
    app.key("down")
    app.key("enter")
    assert app.pad.effect == "R2" and app.pad.melody is None
    app.key("left")
    app.key("enter")
    assert app.pad.effect == "L2"
    app.key("down")
    app.key("enter")
    assert app.pad.effect is None
    for keys in (("enter",), ("down", "down", "enter"), ("tab",), ("esc",)):
        app.goto("feedback")
        app.key("left")
        app.key("enter")
        assert app.pad.effect == "both"
        for key in keys:
            app.key(key)
        assert app.pad.effect is None and app.pad.melody is None
assert app.drawer

pad = Pad()
pad.bt = True
sample = bytearray(78)
sample[:2] = bytes([49, 0])
sample[2:9] = bytes.fromhex("d3 82 81 80 08 04 73")
sample[9:12] = bytes.fromhex("28 41 02")
sample[-4:] = struct.pack("<I", zlib.crc32(b"\xa1" + sample[:-4]))
pad.input(sample)
assert pad.held == {"touch", "L1", "L2", "R2", "cross", "L3"}
sample[10] = 0
pad.input(sample)
assert "L1" in pad.held  # bad CRC

pad.model = "edge"
sample[9:12] = bytes([8, 0, 0xF0])
sample[6:8] = bytes(2)
sample[-4:] = struct.pack("<I", zlib.crc32(b"\xa1" + sample[:-4]))
pad.input(sample)
assert pad.held == {"fnL", "fnR", "backL", "backR"} and pad.rear
app = ui.App()
app.state.update(model="edge", linked=["test"], known=["test"], usb="接口可用")
assert app.content()[2][0][1] == "DualSense Edge"
app.goto("results")
app.found = [("test", "edge")]
assert app.content()[2][0][1] == "DualSense Edge"
app.goto("test")
app.pad = pad
rear = pack(app.draw())
app.key("enter")
assert not pad.rear and pack(app.draw()) != rear
app = ui.App()
app.state["usb"] = "接口可用"
assert app.content()[-1][0][1] == "guide"
app.key("enter")
assert app.page == "guide"
app.key("esc")
for i in range(3):
    app.key("esc")
    app.key("down")
    assert app.page == ui.TABS[(2 + i) % 4]
    app.key("esc")
assert app.page == "home"
for key in ("esc", "down", "down", "esc"):
    app.key(key)
assert app.page == "test"
for i in range(17):
    app.key("tab")
    assert app.page == ("test" if i % 2 else "feedback")
app.key("tab")
app.key("m")
for name in ("ds5", "edge", "joycon", "pro"):
    app.pad.model = name
    app.pad.q = (1.0, 0.0, 0.0, 0.0)
    img = pack(app.draw())
    assert len(img) == 108800 and len(set(img)) > 20
    app.pad.q = (0.8, 0, 0.6, 0)
    assert pack(app.draw()) != img
    app.key("enter")
    assert pack(app.draw()) == img
app.key("esc")
assert app.page == "test"
print("PASS: feedback grid, left/right/both, stop, report checksum, Home, tabs, NEXT, models, recenter, exit")
