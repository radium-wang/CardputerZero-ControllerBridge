"""Exercise the installed bridge in a disposable Linux VM with UHID and USB/IP.

Load uhid, libcomposite, usbip-vudc, vhci-hcd and snd-aloop, install alsa-utils
and run as root. USB/IP uses loopback TCP. Linux 6.12 vudc rejects isochronous
URBs with -EXDEV, so the default audio stimulus goes through snd-aloop. Pass
--usb-audio to require real sample delivery through a capable virtual USB UDC.
"""
import argparse
import contextlib
import ctypes
import fcntl
import math
import os
from pathlib import Path
import queue
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import zlib

UDC = Path("/sys/class/udc/usbip-vudc.0")
VHCI = Path("/sys/devices/platform/vhci_hcd.0")
SYNTH_NAME = "Controller Bridge virtual fixture"
FEATURE_SIZES = {5: 41, 9: 20, 0x20: 64, 0x22: 64, 0x81: 64}


def crc(prefix, data):
    return struct.pack("<I", zlib.crc32(bytes([prefix]) + data))


def eventually(operation, message, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = operation()
        if value:
            return value
        time.sleep(0.02)
    raise RuntimeError(message)


def hidraw(predicate):
    for node in Path("/sys/class/hidraw").glob("hidraw*"):
        try:
            info = (node / "device/uevent").read_text()
        except FileNotFoundError:
            continue
        if predicate(node.resolve(), info):
            return Path("/dev") / node.name


def descriptor():
    # Vendor reports reproduce the wire sizes used by a standard Bluetooth pad.
    desc = bytearray.fromhex("06 00 ff 09 01 a1 01 15 00 26 ff 00 75 08")
    for kind, reports in [(0x81, {0x31: 78}), (0x91, {0x31: 78, 0x36: 398}),
                          (0xb1, FEATURE_SIZES)]:
        for report, size in reports.items():
            desc.extend([0x85, report, 0x09, 1, 0x96])
            desc.extend(struct.pack("<H", size - 1))
            desc.extend([kind, 2])
    desc.append(0xc0)
    return desc


def feature(report, bridge_started):
    data = bytearray(FEATURE_SIZES.get(report, 64))
    data[0] = report
    if report == 9:
        # Both ends run in the same kernel. Give its two hid-playstation
        # instances distinct fixture addresses to simulate two machines.
        data[1:7] = bytes.fromhex("11 22 33 44 55 66" if bridge_started else "77 66 55 44 33 22")
    elif report == 5:
        # Nonzero ranges for the host driver's calibration math.
        for offset in (7, 11, 15, 23, 27, 31):
            struct.pack_into("<hh", data, offset, 1000, -1000)
        struct.pack_into("<hh", data, 19, 100, 100)
    data[-4:] = crc(0xa3, data[:-4])
    return data


def emulate(fd, stop, bridge_started, outputs, errors):
    try:
        while not stop.is_set():
            if not select.select([fd], [], [], 0.05)[0]:
                continue
            event = os.read(fd, 4400)
            kind, = struct.unpack_from("<I", event)
            if kind == 9:  # UHID_GET_REPORT
                request, report = struct.unpack_from("<IB", event, 4)
                answer = feature(report, bridge_started.is_set())
                os.write(fd, struct.pack("<IIHH", 10, request, 0, len(answer)) + answer)
            elif kind == 6:  # UHID_OUTPUT
                size, = struct.unpack_from("<H", event, 4100)
                outputs.put(event[4:4 + size])
            elif kind == 13:  # UHID_SET_REPORT
                request, = struct.unpack_from("<I", event, 4)
                os.write(fd, struct.pack("<IIH", 14, request, 0))
    except Exception as error:
        errors.put(error)


@contextlib.contextmanager
def controller():
    desc = descriptor()
    with open("/dev/uhid", "r+b", buffering=0) as device:
        params = struct.pack("<I128s64s64sHHIIII", 11, SYNTH_NAME.encode(), b"ds5-test",
                             b"22:33:44:55:66:77", len(desc), 5, 0x054c, 0x0ce6, 0x100, 0)
        device.write(params + desc)
        outputs, errors = queue.Queue(), queue.Queue()
        stop = threading.Event()
        bridge_started = threading.Event()
        worker = threading.Thread(target=emulate, args=(device.fileno(), stop, bridge_started, outputs, errors))
        worker.start()
        try:
            node = eventually(lambda: hidraw(lambda p, info: SYNTH_NAME in info and "virtual" in p.parts
                              and any((p.parent.parent / "input").glob("input*"))),
                              "Bluetooth test hidraw did not appear")
            bridge_started.set()
            yield device, node, outputs
        finally:
            stop.set()
            worker.join()
            device.write(struct.pack("<I", 1))
            if not errors.empty():
                raise errors.get()


@contextlib.contextmanager
def usb_loopback():
    def slots():
        return [line.split() for line in (VHCI / "status").read_text().splitlines()[1:]]

    port = next(int(row[1]) for row in slots() if row[0] == "hs" and row[2] == "004")

    def idle():
        return any(int(row[1]) == port and row[2] == "004" for row in slots())

    def discover():
        if idle():
            raise ConnectionAbortedError("virtual USB/IP transport closed during enumeration")
        return hidraw(lambda p, info: "vhci_hcd.0" in p.parts and "HID_ID=0003:0000054C:00000CE6" in info)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        for attempt in range(2):
            with socket.create_connection(listener.getsockname()) as host, listener.accept()[0] as peripheral:
                (UDC / "device/usbip_sockfd").write_text(str(peripheral.fileno()) + "\n")
                (VHCI / "attach").write_text(f"{port} {host.fileno()} 65537 3\n")
                try:
                    try:
                        node = eventually(discover, "Emulated Linux host did not enumerate the USB DualSense")
                    except ConnectionAbortedError:
                        # vudc can return one stale URB from the last session on
                        # reconnect. Reopen only if the kernel dropped this port.
                        if attempt == 0:
                            continue
                        raise
                    yield node
                    return
                finally:
                    if not idle():
                        (VHCI / "detach").write_text(f"{port}\n")
                        eventually(idle, "USB/IP port did not detach")


def verify_wire(device, usb, outputs):
    # Reproduce macOS querying the wired pairing features before sending
    # output. A missed f_hid request otherwise holds EP0 for 2.5 seconds.
    for report_id, length in ((0x0b, 42), (0x0c, 42), (0x21, 5)):
        data = bytearray(length)
        data[0] = report_id
        began = time.monotonic()
        hid_get_feature = 0xc0004807 | (length << 16)  # HIDIOCGFEATURE on arm64
        assert fcntl.ioctl(usb, hid_get_feature, data) == length
        assert time.monotonic() - began < 1, f"GET_REPORT {report_id:#x} held EP0"
        assert data == bytes([report_id]) + bytes(length - 1)

    sample = bytearray(78)
    sample[0:2] = b"\x31\x00"
    sample[2:9] = bytes.fromhex("d3 82 81 80 08 04 73")
    sample[9:12] = bytes.fromhex("28 41 02")  # Cross, L1, L3 and touchpad click.
    # First finger at x=0x345, y=0x211 (packed 12-bit coordinates). Second is up.
    sample[34:39] = bytes.fromhex("01 45 13 21 80")
    sample[-4:] = crc(0xa1, sample[:-4])

    def input_matches():
        device.write(struct.pack("<IH", 12, len(sample)) + sample)
        if select.select([usb], [], [], 0.03)[0]:
            report = os.read(usb, 128)
            return report == bytes([1]) + sample[2:65]

    eventually(input_matches, "USB input did not preserve axes, triggers, buttons and touch coordinates")
    report = bytearray(48)
    report[:2] = bytes([2, 4])  # Right adaptive trigger effect update.
    report[11:15] = bytes([1, 0x40, 0x32, 0x13])
    os.write(usb, report)

    def output_matches():
        while not outputs.empty():
            data = outputs.get_nowait()
            if (len(data) == 78 and data[0] == 0x31 and data[3:50] == report[1:]
                    and data[-4:] == crc(0xa2, data[:-4])):
                return True

    eventually(output_matches, "Bluetooth trigger report or checksum did not match USB output")


def host_pcm():
    for node in Path("/sys/class/sound").glob("pcmC*D*p"):
        if "vhci_hcd.0" not in node.resolve().parts:
            continue
        for parent in node.resolve().parents:
            if (parent / "idVendor").is_file() and (parent / "idProduct").is_file():
                if ((parent / "idVendor").read_text().strip().lower(),
                    (parent / "idProduct").read_text().strip().lower()) == ("054c", "0ce6"):
                    card, device = re.fullmatch(r"pcmC(\d+)D(\d+)p", node.name).groups()
                    return f"hw:{card},{device}"
                break


def loopback_card():
    for card in Path("/sys/class/sound").glob("card*"):
        if "snd_aloop.0" in card.resolve().parts:
            return card.name.removeprefix("card")
    sys.exit("Load snd-aloop in the test VM to supply the four-channel test audio")


@contextlib.contextmanager
def speaker_decoder():
    opus = ctypes.CDLL("libopus.so.0")
    opus.opus_decoder_create.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    opus.opus_decoder_create.restype = ctypes.c_void_p
    opus.opus_decoder_destroy.argtypes = [ctypes.c_void_p]
    opus.opus_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int,
                                 ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_int]
    error = ctypes.c_int()
    decoder = opus.opus_decoder_create(48000, 2, ctypes.byref(error))
    assert decoder and error.value == 0, "could not create stereo Opus decoder"
    try:
        def has_tone(encoded):
            samples = (ctypes.c_short * 960)()
            frames = opus.opus_decode(decoder, encoded, len(encoded), samples, 480, 0)
            assert frames == 480, "expected a 10 ms stereo Opus frame"
            # Each 512-frame input block contains eight full cycles. After the
            # bridge resamples it, each decoded 480-frame block still has eight.
            for channel in (0, 1):
                pcm = samples[channel::2]
                energy = sum(value * value for value in pcm)
                angle = 2 * math.pi * 8 / frames
                x = sum(value * math.cos(angle * n) for n, value in enumerate(pcm))
                y = sum(value * math.sin(angle * n) for n, value in enumerate(pcm))
                if energy < frames * 500 ** 2 or 2 * (x * x + y * y) < 0.65 * frames * energy:
                    return False
            return True

        yield has_tone
    finally:
        opus.opus_decoder_destroy(decoder)


def verify_audio(outputs, pcm):
    # A known stereo tone on the two speaker channels and two different constant
    # levels on the haptic channels. The plateau spans many USB packet boundaries.
    cycle = b"".join(struct.pack("<hhhh", round(9000 * math.sin(2 * math.pi * n / 64)),
                                  round(4000 * math.cos(2 * math.pi * n / 64)),
                                  8192, -4096) for n in range(64))
    subprocess.run(["aplay", "-q", "-D", pcm, "-t", "raw", "-f", "S16_LE", "-c", "4", "-r", "48000"],
                   input=cycle * 375, timeout=12, check=True)
    haptics = bytes([64, 224]) * 32  # 8192 / 128 and -4096 / 128 in signed 8-bit form.

    with speaker_decoder() as has_tone:
        def audio_matches():
            while not outputs.empty():
                data = outputs.get_nowait()
                if len(data) == 398 and data[0] == 0x36 and data[13:77] == haptics:
                    assert data[11:13] == bytes([0x92, 64]), "invalid haptics header"
                    assert data[77:79] == bytes([0x93, 200]), "invalid speaker header"
                    assert data[-4:] == crc(0xa2, data[:-4]), "invalid Bluetooth audio checksum"
                    if has_tone(data[79:279]):
                        return True

        eventually(audio_matches, f"no matching Bluetooth haptics and stereo Opus from {pcm}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", default="/usr/lib/cardputerzero-controllerbridge/controllerbridge")
    parser.add_argument("--usb-audio", action="store_true", help="require USB/IP isochronous sample delivery")
    args = parser.parse_args()
    if (UDC / "device/driver").resolve().name != "usbip-vudc" or not VHCI.is_dir():
        sys.exit("Needs an idle virtual USB/IP controller and vhci-hcd in a disposable VM")
    if (UDC / "function").read_text().strip() or Path("/sys/kernel/config/usb_gadget/cardputerzero_ds5").exists():
        sys.exit("The virtual controller or reserved gadget is in use")
    capture_args = []
    if not args.usb_audio:
        card = loopback_card()
        capture_args = ["--alsa", f"hw:{card},1,0"]
    with controller() as (device, bt_node, outputs):
        bridge = subprocess.Popen([args.binary, "--hidraw", str(bt_node), "--udc", UDC.name, *capture_args])
        try:
            eventually(lambda: (UDC / "function").read_text().strip(), "Bridge did not bind the UDC")
            with usb_loopback() as node:
                with open(node, "r+b", buffering=0) as usb:
                    verify_wire(device, usb.fileno(), outputs)
                    playback = eventually(host_pcm, "USB host did not enumerate a DualSense playback PCM")
                    verify_audio(outputs, playback if args.usb_audio else f"hw:{card},0,0")
        finally:
            bridge.send_signal(signal.SIGTERM)
            bridge.wait(timeout=8)
        assert bridge.returncode == 0, f"Unexpected bridge exit {bridge.returncode}"
        assert not (UDC / "function").read_text().strip(), "UDC was not released"
    print("PASS: Bluetooth axes/buttons/touch → USB host; USB trigger → Bluetooth; USB UAC2 enumeration")
    path = "USB/IP isochronous playback" if args.usb_audio else "ALSA snd-aloop"
    print(f"PASS: {path} → Bluetooth 0x36 stereo Opus, left/right haptics and CRC; cleanup")


if __name__ == "__main__":
    main()
