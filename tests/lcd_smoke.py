"""Run the installed application through its normal keyboard and framebuffer paths."""

import os
import struct
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

app = Path(sys.argv[1]).resolve()
with TemporaryDirectory() as directory:
    root = Path(directory)
    lcd = root / "fb"
    keys = root / "keyboard"
    lcd.touch()
    os.mkfifo(keys)
    fd = os.open(keys, os.O_RDWR)
    p = subprocess.Popen(
        [sys.executable, app, "--no-auto-start"],
        env={
            **os.environ,
            "APPLAUNCH_LINUX_FBDEV_DEVICE": str(lcd),
            "APPLAUNCH_LINUX_KEYBOARD_DEVICE": str(keys),
        },
    )

    def controls(data):
        # Connected controllers continuously redraw the sticks and orientation.
        # Compare the fixed hints and the rail, independent of live input.
        return b"".join(data[640*y+220:640*y+600] for y in range(155, 167)) + data[496:640]

    def sample(key=None, color=None):
        before = lcd.stat().st_mtime_ns
        if key:
            for v in (1, 0):
                os.write(fd, struct.pack("@llHHi", 0, 0, 1, key, v))
        end = time.monotonic() + 10
        while time.monotonic() < end:
            assert p.poll() is None, "app stopped"
            data = lcd.read_bytes()
            if len(data) == 108800 and (color is None or int.from_bytes(data[:2], "little") == color):
                stamp = lcd.stat().st_mtime_ns
                if key and stamp == before:
                    time.sleep(0.02)
                    continue
                time.sleep(0.18)
                current = lcd.read_bytes()
                if controls(data) == controls(current):
                    return current
            time.sleep(0.03)
        raise AssertionError("frame timeout")

    try:
        sample(color=0x4983)
        opened = sample(1)
        assert opened[2 * (20 * 320 + 250) : 2 * (20 * 320 + 251)] != opened[:2]
        sample(108, 0x11EB)
        sample(108, 0x11C6)
        test = sample(102)
        feedback = sample(15)
        assert controls(test) != controls(feedback)
        right = sample(106)
        both = sample(106)
        assert feedback != right and right != both and feedback != both
        assert sample(106) == feedback
        sample(108)
        stop = sample(108)
        assert stop != feedback and sample(108) == feedback
        for i in range(10):
            sample(15)
        assert controls(sample(15)) == controls(test)
        assert controls(sample(50)) != controls(test)
        assert controls(sample(1)) == controls(test)
        os.write(fd, struct.pack("@llHHi", 0, 0, 1, 1, 1))
        assert p.wait(timeout=4) == 0
        print("PASS: 320x170 RGB565, Esc/Home, three grip choices, stop, repeated NEXT, gyro and long press exit")
    finally:
        os.close(fd)
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=4)
