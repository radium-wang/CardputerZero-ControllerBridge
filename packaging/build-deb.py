#!/usr/bin/env python3
"""Package an existing AArch64 Linux build without requiring dpkg on the build host."""

import argparse
import gzip
import io
import json
import os
import struct
import tarfile
import tempfile
from pathlib import Path

from ui_assets import assets

PACKAGING_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGING_DIR.parent


def validate_binary(binary):
    with binary.open("rb") as executable:
        header = executable.read(64)
    if len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError(f"{binary} is not a 64-bit little-endian ELF executable")
    elf_type, machine = struct.unpack_from("<HH", header, 16)
    if machine != 183 or elf_type not in (2, 3):
        raise ValueError(f"{binary} is not an ARM64 ELF executable")


def deb_tar(entries, timestamp):
    """Return a gzip-compressed ustar with root-owned, reproducible entries."""
    output = io.BytesIO()
    directories = {"."}

    with (
        gzip.GzipFile(fileobj=output, mode="wb", mtime=timestamp) as compressed,
        tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as archive,
    ):
        for path, contents, mode in entries:
            parts = path.split("/")
            for index in range(1, len(parts)):
                directory = "/".join(parts[:index])
                if directory not in directories:
                    info = tarfile.TarInfo(f"./{directory}/")
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    info.mtime = timestamp
                    archive.addfile(info)
                    directories.add(directory)
            info = tarfile.TarInfo(f"./{path}")
            info.mode = mode
            info.mtime = timestamp
            info.size = len(contents)
            archive.addfile(info, io.BytesIO(contents))
    return output.getvalue()


def add_member(output, name, contents, timestamp):
    header = f"{name:<16}{timestamp:<12}{0:<6}{0:<6}{0o100644:<8o}{len(contents):<10}`\n"
    output.write(header.encode("ascii"))
    output.write(contents)
    if len(contents) % 2:
        output.write(b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="compiled controllerbridge for ARM64 Linux")
    parser.add_argument(
        "--renderer", type=Path, help="ARM64 render.so (defaults to the binary directory)"
    )
    parser.add_argument("--output-dir", type=Path, default=PROJECT_DIR / "dist")
    args = parser.parse_args()
    try:
        validate_binary(args.binary)
        renderer = args.renderer or args.binary.with_name("render.so")
        validate_binary(renderer)
        timestamp = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if not 0 <= timestamp < 2**32:
        parser.error("SOURCE_DATE_EPOCH must be a 32-bit unsigned timestamp")

    manifest = json.loads((PROJECT_DIR / "app-builder.json").read_text(encoding="utf-8"))
    package = manifest["package_name"]
    version = manifest["version"]
    rules = f"70-{package}.rules"
    files = [
        (f"usr/bin/{package}", (PACKAGING_DIR / package).read_bytes(), 0o755),
        (f"usr/lib/{package}/controllerbridge", args.binary.read_bytes(), 0o755),
        (
            f"usr/share/APPLaunch/applications/{package}.desktop",
            (PACKAGING_DIR / f"{package}.desktop").read_bytes(),
            0o644,
        ),
        (
            f"usr/share/APPLaunch/share/images/{package}.png",
            (PACKAGING_DIR / f"{package}.png").read_bytes(),
            0o644,
        ),
        (f"usr/share/doc/{package}/README.md", (PROJECT_DIR / "README.md").read_bytes(), 0o644),
        (f"usr/share/doc/{package}/copyright", (PROJECT_DIR / "LICENSE").read_bytes(), 0o644),
    ]
    files.append((f"usr/lib/{package}/render.so", renderer.read_bytes(), 0o644))
    files.append((f"usr/lib/udev/rules.d/{rules}", (PACKAGING_DIR / rules).read_bytes(), 0o644))
    for name in ("applaunch.py", "display.py", "hardware.py", "askpass.py"):
        files.append(
            (
                f"usr/lib/{package}/{name}",
                (PROJECT_DIR / "device" / name).read_bytes(),
                0o755 if name in ("applaunch.py", "askpass.py") else 0o644,
            )
        )
    for name, contents in assets(PROJECT_DIR):
        directory = "share/doc" if name in ("ASSETS.md", "font-license.txt") else "lib"
        files.append((f"usr/{directory}/{package}/{name}", contents, 0o644))
    installed_size = sum((len(contents) + 1023) // 1024 for _, contents, _ in files)
    control = f"""Package: {package}
Version: {version}
Architecture: arm64
Maintainer: Radium Wang <249038647+radium-wang@users.noreply.github.com>
Section: utils
Priority: optional
Installed-Size: {installed_size}
Depends: libc6 (>= 2.34), libstdc++6 (>= 14), libgcc-s1 (>= 3.0), libasound2t64 (>= 1.0.16), libopus0 (>= 1.1), bluez, kmod, systemd (>= 257), udev, sudo, python3, python3-dbus, python3-pil, fonts-droid-fallback
Description: {manifest["description"]}
 Pair a DualSense or DualSense Edge via Bluetooth, then present input and
 supported feedback as a wired USB controller on the attached host.
 Includes an APPLaunch LCD interface and administrative bridge controls.
""".encode()
    control_files = [
        ("control", control, 0o644),
        ("prerm", (PACKAGING_DIR / "prerm").read_bytes(), 0o755),
    ]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    deb = args.output_dir / f"{package}_{version}_arm64.deb"
    with tempfile.NamedTemporaryFile(dir=args.output_dir, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(b"!<arch>\n")
            add_member(temporary, "debian-binary", b"2.0\n", timestamp)
            add_member(temporary, "control.tar.gz", deb_tar(control_files, timestamp), timestamp)
            add_member(temporary, "data.tar.gz", deb_tar(files, timestamp), timestamp)
            temporary.close()
            temporary_path.chmod(0o644)
            temporary_path.replace(deb)
        finally:
            temporary_path.unlink(missing_ok=True)
    print(deb)


if __name__ == "__main__":
    main()
