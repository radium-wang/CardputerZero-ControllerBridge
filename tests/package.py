"""Check the generated Debian package, not just the source manifest."""

import io
import json
import re
import struct
import sys
import tarfile
from email.parser import BytesParser
from pathlib import Path

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "app-builder.json").read_text())
pkg = manifest["package_name"]
version = manifest["version"]
deb = Path(sys.argv[1])
assert deb.name == f"{pkg}_{version}_arm64.deb"


def archive(payload):
    files = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
        for item in tar:
            path = item.name.removeprefix("./")
            assert not path.startswith("/") and ".." not in path.split("/")
            assert item.uid == item.gid == 0 and not item.mode & 0o6022
            if item.isdir():
                continue
            assert item.isfile() and path not in files
            files[path] = (tar.extractfile(item).read(), item.mode)
    return files


with deb.open("rb") as stream:
    assert stream.read(8) == b"!<arch>\n"
    entries = {}
    while header := stream.read(60):
        assert header[58:] == b"`\n"
        size = int(header[48:58])
        entries[header[:16].decode().strip()] = stream.read(size)
        stream.read(size % 2)
assert entries["debian-binary"] == b"2.0\n"
control = archive(entries["control.tar.gz"])
assert set(control) == {"control", "prerm"} and control["prerm"][1] == 0o755
fields = BytesParser().parsebytes(control["control"][0])
assert (fields["Package"], fields["Version"], fields["Architecture"]) == (pkg, version, "arm64")
files = archive(entries["data.tar.gz"])
app = f"usr/lib/{pkg}/"
menu = "usr/share/APPLaunch/"
rules = f"usr/lib/udev/rules.d/70-{pkg}.rules"
cli = f"usr/bin/{pkg}"
for path in files:
    assert path.startswith((app, menu, f"usr/share/doc/{pkg}/")) or path in (rules, cli), path
assert not re.search(rb"RUN|PROGRAM|IMPORT", files[rules][0])
assert files[rules][0].count(b'TAG+="uaccess"') == 2
desktop = files[f"{menu}applications/{pkg}.desktop"][0].decode().splitlines()
assert f"Exec=/{app}applaunch.py" in desktop and "Terminal=false" in desktop
assert f"Icon=share/images/{pkg}.png" in desktop
assert f"Name={manifest['app_name']}" in desktop
assert f"bridge=/{app}controllerbridge".encode() in files[cli][0]
assert f'CLI = "/{cli}"'.encode() in files[app + "hardware.py"][0]
for script in (files[cli], files[app + "hardware.py"], control["prerm"]):
    assert f"{pkg}.service".encode() in script[0]
assert f"/run/{pkg}.lock".encode() in files[app + "controllerbridge"][0]
for path in (cli, app + "controllerbridge", app + "applaunch.py", app + "askpass.py"):
    assert files[path][1] == 0o755
for name in ("controllerbridge", "render.so"):
    content = files[app + name][0]
    assert content[:7] == b"\x7fELF\x02\x01\x01" and struct.unpack_from("<H", content, 18)[0] == 183
assert b'--uid="$uid"' in files[cli][0] and b"NoNewPrivileges=yes" in files[cli][0]
assert b"DS5B_OWNER_PID" in files[app + "controllerbridge"][0]
assert b'--wait --setenv="DS5B_OWNER_PID=$$"' in files[cli][0]
assert b'--setenv="DS5B_OWNER_PID=$app_pid"' in files[cli][0]
for name in ("copyright", "ASSETS.md", "font-license.txt"):
    assert files[f"usr/share/doc/{pkg}/{name}"][0]


def dimensions(data):
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack_from(">II", data, 16)


store = manifest["store"]
assert 1 <= len(store["screenshots"]) <= 6
for shot in store["screenshots"]:
    assert dimensions((root / shot).read_bytes()) == (320, 170)
icon = (root / store["icon"]).read_bytes()
assert dimensions(icon) == (256, 256) and files[f"{menu}share/images/{pkg}.png"][0] == icon
print(f"PASS: {deb.name}, {len(files)} files, APPLaunch, ARM64, permissions, assets and licenses")
