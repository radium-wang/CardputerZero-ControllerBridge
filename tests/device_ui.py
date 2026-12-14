"""Exercise actual LCD rendering and keyboard routing with no controller or USB writes."""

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

# Check actual feedback bytes without touching a device.
pad = Pad()
pad.bt, pad.fd, pad.path = True, 99, "/dev/hidraw-test"
with patch("hardware.os.write", return_value=78) as write:
    for which, expected in ((2, (5, 33)), (3, (33, 5)), (None, (5, 5))):
        pad.output(which)
        packet = write.call_args.args[1]
        assert packet[3] == 12 and (packet[13], packet[24]) == expected
        assert packet[-4:] == struct.pack("<I", zlib.crc32(b"\xa2" + packet[:-4]))
with patch("hardware.subprocess.Popen") as launch:
    launch.return_value.poll.return_value = None
    for which, side in enumerate(("left", "right")):
        pad.output(which)
        assert launch.call_args.args[0][1:] == ["--melody", side, "--hidraw", pad.path]
        pad.output(None)
        assert pad.effect is None and pad.melody is None
    assert launch.return_value.terminate.call_count == 2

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
print("PASS: report checksum, Home, tabs, NEXT, models, recenter, exit")
