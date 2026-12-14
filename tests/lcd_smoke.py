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
        [sys.executable, app],
        env={
            **os.environ,
            "APPLAUNCH_LINUX_FBDEV_DEVICE": str(lcd),
            "APPLAUNCH_LINUX_KEYBOARD_DEVICE": str(keys),
        },
    )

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
                if stamp == lcd.stat().st_mtime_ns:
                    return lcd.read_bytes()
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
        assert test != feedback
        for i in range(10):
            sample(15)
        assert sample(15) == test
        assert sample(50) != test
        assert sample(1) == test
        os.write(fd, struct.pack("@llHHi", 0, 0, 1, 1, 1))
        assert p.wait(timeout=4) == 0
        print("PASS: 320x170 RGB565, Esc/Home, arrows, repeated NEXT, gyro and long press exit")
    finally:
        os.close(fd)
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=4)
