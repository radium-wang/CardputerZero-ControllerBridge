#!/usr/bin/python3 -I
"""Local sudo askpass helper for the built-in keyboard and LCD only."""

import fcntl
import os
import select
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from display import Screen, pack

event = struct.Struct("@llHHi")
chars = {}
for start, row in [
    (2, "1234567890-="),
    (16, "qwertyuiop[]"),
    (30, "asdfghjkl;'\x60"),
    (43, "\\zxcvbnm,./"),
    (57, " "),
]:
    chars.update(enumerate(row, start))
shiftmap = dict(zip("1234567890-=[];',./", '!@#$%^&*()_+{}:"<>?', strict=True))
shiftmap.update({chr(92): "|", chr(96): "~"})


def prompt():
    if os.isatty(1):
        return 1
    owner = os.getenv("DS5B_OWNER_PID")
    try:
        owner_fd = os.pidfd_open(int(owner)) if owner else None
    except (OSError, ValueError):
        return 1
    secret = bytearray()
    deadline = time.monotonic() + 60
    shift = caps = False
    try:
        with (
            open("/dev/input/cardputer-zero-internal", "rb", buffering=0) as keyboard,
            open("/dev/fb0", "r+b", buffering=0) as lcd,
        ):
            # EVIOCGRAB prevents simultaneous input in the launcher or desktop.
            fcntl.ioctl(keyboard, 0x40044590, 1)
            while time.monotonic() < deadline:
                ui = Screen(0)
                ui.text(10, 15, "Controller Bridge · sudo", ui.key)
                ui.text(10, 48, "输入本机密码", size=18)
                ui.text(10, 84, "*" * min(len(secret), 40) or "...", ui.key)
                ui.hints([("Enter", "确认"), ("Esc", "取消")], 10)
                lcd.seek(0)
                lcd.write(pack(ui.image))
                inputs = [keyboard] if owner_fd is None else [keyboard, owner_fd]
                ready = select.select(inputs, [], [], max(0, deadline - time.monotonic()))[0]
                if not ready or owner_fd in ready:
                    break
                for _, _, kind, key, value in event.iter_unpack(
                    os.read(keyboard.fileno(), event.size * 16)
                ):
                    if kind != 1:
                        continue
                    if key in (42, 54):
                        shift = value != 0
                    if value != 1:
                        continue
                    if key in (1, 102):
                        return 1
                    if key == 58:
                        caps = not caps
                    if key == 14 and secret:
                        secret.pop()
                    if key == 28:
                        secret.append(10)
                        os.write(1, secret)
                        return 0
                    if key in chars and len(secret) < 128:
                        ch = chars[key]
                        if ch.isalpha() and shift != caps:
                            ch = ch.upper()
                        elif shift:
                            ch = shiftmap.get(ch, ch)
                        secret.append(ord(ch))
        return 1
    finally:
        if owner_fd is not None:
            os.close(owner_fd)
        secret[:] = bytes(len(secret))


if __name__ == "__main__":
    sys.exit(prompt())
