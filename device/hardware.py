"""Read BlueZ and the USB gadget state, and handle local DualSense self-tests."""

import math
import os
import re
import struct
import subprocess
import threading
import zlib
from pathlib import Path

CLI = "/usr/bin/ds5b"
BT = "/usr/bin/bluetoothctl"
UNIT = "ds5b.service"
NAMES = {"ds5": "DualSense", "edge": "DualSense Edge", "joycon": "Joy-Con", "pro": "Switch Pro"}
GRIPS = ("left", "right", "both")
IDS = {
    ("054C", "0CE6"): "ds5",
    ("054C", "0DF2"): "edge",
    ("057E", "2006"): "joycon",
    ("057E", "2007"): "joycon",
    ("057E", "2009"): "pro",
}


# Only one worker is scheduled at a time. Cancel any live Bluetooth scan or
# connection attempt before the UI returns to APPLaunch.
_lock = threading.Lock()
_closing = False
_command = None


def cancel_commands():
    global _closing
    with _lock:
        _closing = True
        if _command is not None:
            _command.terminate()


def run(*cmd, timeout=6, **env):
    global _command
    with _lock:
        if _closing:
            raise OSError("Application closing")
        _command = child = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "LC_ALL": "C", **env},
        )
    try:
        with child:
            try:
                output, _ = child.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                child.kill()
                raise
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode, cmd)
            return output.strip()
    finally:
        with _lock:
            _command = None


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def identify(props):
    # Device1.Name is the remote name. Alias can be edited by the user.
    product = re.fullmatch(
        r"(?:usb|bluetooth):v([0-9a-f]{4})p([0-9a-f]{4})d[0-9a-f]{4}",
        str(props.get("Modalias", "")),
        re.IGNORECASE,
    )
    if product:
        return {("054C", "0DF2"): "edge", ("054C", "0CE6"): "ds5"}.get(
            (product[1].upper(), product[2].upper())
        )
    name = " ".join(str(props.get("Name") or props.get("Alias", "")).casefold().split())
    if name in ("dualsense edge wireless controller", "dualsense edge"):
        return "edge"
    if name in ("dualsense wireless controller", "dualsense", "wireless controller"):
        return "ds5"
    return None


def devices():
    # A single D-Bus snapshot avoids transient conflicts between bluetoothctl processes.
    try:
        import dbus
    except ImportError as exc:
        raise OSError("python3-dbus required") from exc
    try:
        bus = dbus.SystemBus(private=True)
        try:
            obj = bus.get_object("org.bluez", "/", introspect=False)
            objects = dbus.Interface(obj, "org.freedesktop.DBus.ObjectManager").GetManagedObjects(
                timeout=6
            )
        finally:
            bus.close()
    except dbus.DBusException as exc:
        raise OSError("BlueZ unavailable") from exc
    pads = {}
    for item in objects.values():
        props = item.get("org.bluez.Device1", {})
        address = str(props.get("Address", ""))
        model = identify(props)
        if model and re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", address, re.IGNORECASE):
            pads[address] = (model, bool(props.get("Paired")), bool(props.get("Connected")))
    return pads


def status():
    controllers = list(Path("/sys/class/udc").glob("*"))
    state = "切换至 Slave"
    for path in controllers:
        owner = read(path / "function")
        if not owner:
            state = "接口可用"
            break
        if "cardputerzero_ds5" in owner:
            state = "电脑已识别" if read(path / "state") == "configured" else "等待电脑识别"
            break
        state = (
            "ADB 正在使用"
            if owner == "g1"
            and run("systemctl", "show", "adbd.service", "-p", "ActiveState", "--value") == "active"
            else "接口被占用"
        )
    active = run("systemctl", "show", UNIT, "-p", "ActiveState", "--value") in ("active", "activating")
    pads = devices()
    known = [a for a, (_, paired, _) in pads.items() if paired]
    linked = [a for a, (_, _, connected) in pads.items() if connected]
    model = pads[(linked or known)[0]][0] if linked or known else None
    return {"model": model, "usb": state, "running": active, "known": known, "linked": linked}


def command(action, addr=None):
    if action == "scan":
        run(BT, "power", "on")
        run(BT, "--timeout", "12", "scan", "bredr", timeout=20)
        return [(a, model) for a, (model, paired, _) in devices().items() if not paired]
    if action in ("connect", "pair"):
        pads = devices()
        if addr not in pads or not re.fullmatch(r"(?:[\dA-F]{2}:){5}[\dA-F]{2}", addr, re.IGNORECASE):
            raise ValueError("No controller")
        if action == "pair" and not pads[addr][1]:
            run(BT, "--timeout", "20", "pair", addr, timeout=24)
            run(BT, "trust", addr)
        if not devices().get(addr, (None, False, False))[2]:
            run(BT, "connect", addr, timeout=15)
    elif action in ("start", "stop"):
        args = ("start-app", str(os.getpid())) if action == "start" else ("stop",)
        run(
            "/usr/bin/sudo", "-A", "--", CLI, *args,
            timeout=100,
            SUDO_ASKPASS=str(Path(__file__).resolve().with_name("askpass.py")),
            DS5B_OWNER_PID=str(os.getpid()),
        )
    elif action != "status":
        raise ValueError(action)
    return status()


def detected():
    for p in sorted(Path("/sys/class/hidraw").glob("hidraw*")):
        info = read(p / "device/uevent")
        match = re.search("HID_ID=(000[35]):0000(....):0000(....)", info.upper())
        if match and (model := IDS.get((match[2], match[3]))):
            yield model, "/dev/" + p.name, match[1] == "0005"


def crc(header, data):
    return struct.pack("<I", zlib.crc32(bytes([header]) + data))


class Pad:
    def __init__(self):
        self.model = "ds5"
        self.path = self.fd = None
        self.bt = False
        self.seq = 0
        self.effect = None
        self.melody = None
        self.reset()

    def reset(self):
        self.q = (1.0, 0.0, 0.0, 0.0)
        self.stamp = None
        self.held = set()
        self.seen = set()
        self.axes = (0, 0, 0, 0, 0, 0)
        self.last = "等待输入"
        self.rear = False

    def close(self):
        if self.fd is not None:
            try:
                if self.effect is not None:
                    self.output(None)
            except OSError:
                pass
            os.close(self.fd)
        self.fd = self.path = None
        self.effect = None
        self.reset()

    def probe(self):
        found = list(detected())
        found.sort(key=lambda t: (t[0] != "ds5", not t[2]))
        model, path, bt = found[0] if found else ("ds5", None, False)
        if self.path == path and (path is None or self.fd is not None):
            return
        self.close()
        self.model, self.path, self.bt = model, path, bt
        if path and model in ("ds5", "edge"):
            try:
                self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
            except OSError:
                pass

    def input(self, packet):
        if self.bt:
            if len(packet) != 78 or packet[0] != 49 or packet[-4:] != crc(161, packet[:-4]):
                return
            data = packet[2:]
        else:
            if len(packet) != 64 or packet[0] != 1:
                return
            data = packet[1:]
        self.axes = tuple(max(-1, (x - 128) / 127) for x in data[:4]) + (data[4] / 255, data[5] / 255)
        dirs = ("up", "up right", "right", "down right", "down", "down left", "left", "up left")
        hat = data[7] & 15
        keys = set(dirs[hat].split()) if hat < 8 else set()
        for b, names in zip(
            data[7:10],
            (
                "x x x x square cross circle triangle",
                "L1 R1 L2 R2 create options L3 R3",
                "ps touch mute",
            ),
        ):
            keys.update(k for i, k in enumerate(names.split()) if k != "x" and b & (1 << i))
        if self.model == "edge":
            for bit, name in enumerate(("fnL", "fnR", "backL", "backR"), 4):
                if data[9] & (1 << bit):
                    keys.add(name)
            if keys - self.held:
                self.rear = bool((keys - self.held) & {"backL", "backR"})
        if data[4]:
            keys.add("L2")
        if data[5]:
            keys.add("R2")
        if keys - self.held:
            k = min(keys - self.held)
            self.last = "按下 " + {
                "cross": "×",
                "circle": "○",
                "triangle": "△",
                "square": "□",
                "up": "↑",
                "down": "↓",
                "left": "←",
                "right": "→",
                "fnL": "Fn L",
                "fnR": "Fn R",
                "backL": "左背键",
                "backR": "右背键",
                "touch": "触摸板",
                "mute": "静音",
            }.get(k, k)
        self.held = keys
        self.seen.update(keys)
        a, b, c = struct.unpack_from("<hhh", data, 15)
        now = struct.unpack_from("<I", data, 27)[0]
        dt = ((now - self.stamp) & 0xFFFFFFFF) / 3000000 if self.stamp is not None else 0
        self.stamp = now
        if 0 < dt < 0.1:
            i, j, k = (math.radians(t / 16) * dt * 0.5 if abs(t) > 14 else 0 for t in (a, -c, b))
            w, x, y, z = self.q
            q = (
                w - x * i - y * j - z * k,
                x + w * i + y * k - z * j,
                y + w * j + z * i - x * k,
                z + w * k + x * j - y * i,
            )
            length = math.hypot(*q)
            self.q = tuple(v / length for v in q)

    def output(self, which):
        if self.melody is not None:
            if self.melody.poll() is None:
                self.melody.terminate()
                try:
                    self.melody.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.melody.kill()
                    self.melody.wait()
            self.melody = None
            self.effect = None
            if which is None:
                return
        if self.fd is None or self.model not in ("ds5", "edge"):
            raise OSError("No DualSense")
        if which in GRIPS:
            if not self.bt:
                raise OSError("Bluetooth required for haptics")
            if self.effect is not None:
                self.output(None)
            self.melody = subprocess.Popen(
                [
                    str(Path(__file__).resolve().with_name("controllerbridge")),
                    "--melody",
                    which,
                    "--hidraw",
                    self.path,
                ],
                stdin=subprocess.DEVNULL,
                env={**os.environ, "DS5B_OWNER_PID": str(os.getpid())},
            )
            self.effect = which
            return
        p = bytearray(47)
        p[0] = 12  # Only update the two adaptive triggers.
        # Feedback on zones 2..9 at strength 5/8. Each zone uses three bits.
        force = sum(4 << (3 * zone) for zone in range(2, 10))
        for index, offset in (("L2", 21), ("R2", 10)):
            p[offset : offset + 7] = (
                struct.pack("<BHI", 0x21, 0x3FC, force) if which == index else bytes([5]) + bytes(6)
            )
        if self.bt:
            report = bytes([49, self.seq << 4, 16]) + p + bytes(24)
            report += crc(162, report)
            self.seq = (self.seq + 1) % 16
        else:
            report = b"\x02" + p
        if os.write(self.fd, report) != len(report):
            raise OSError("Short report")
        self.effect = which
