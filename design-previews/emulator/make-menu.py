"""Pack the real, variable-rate SDL LCD recording as a 2× nearest-neighbor APNG."""
import struct
import sys
import zlib
from pathlib import Path


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def doubled_scanlines(frame):
    rows = bytearray()
    for offset in range(0, len(frame), 320 * 4):
        row = bytearray(b"\0")
        for pixel in range(offset, offset + 320 * 4, 4):
            row.extend(frame[pixel:pixel + 3] * 2)
        rows.extend(row * 2)
    return zlib.compress(rows, 8)


def make_menu(directory):
    tape = (directory / ".menu.rgba").read_bytes()
    frames, pos = [], 0
    while pos < len(tape) - 4:
        timestamp, size = struct.unpack_from("<II", tape, pos)
        pos += 8
        if size != 320 * 170 * 4 or pos + size > len(tape) - 4:
            raise ValueError("incomplete SDL frame")
        frames.append((timestamp, doubled_scanlines(tape[pos:pos + size])))
        pos += size
    if pos != len(tape) - 4 or len(frames) < 4:
        raise ValueError("incomplete SDL recording")
    end, = struct.unpack_from("<I", tape, pos)
    output = bytearray(b"\x89PNG\r\n\x1a\n")
    output += chunk(b"IHDR", struct.pack(">IIBBBBB", 640, 340, 8, 2, 0, 0, 0))
    output += chunk(b"acTL", struct.pack(">II", len(frames), 0))
    sequence = 0
    for i, (timestamp, data) in enumerate(frames):
        deadline = frames[i + 1][0] if i + 1 < len(frames) else end
        duration = deadline - timestamp
        if not 0 < duration <= 65535:
            raise ValueError("invalid native frame timestamp")
        output += chunk(b"fcTL", struct.pack(">IIIIIHHBB", sequence, 640, 340, 0, 0, duration, 1000, 0, 0))
        sequence += 1
        if i == 0:
            output += chunk(b"IDAT", data)
        else:
            output += chunk(b"fdAT", struct.pack(">I", sequence) + data)
            sequence += 1
    (directory / "menu.png").write_bytes(output + chunk(b"IEND", b""))
    print(f"Recorded {len(frames)} native SDL frames in {end - frames[0][0]} ms")


if __name__ == "__main__":
    make_menu(Path(sys.argv[1]))
