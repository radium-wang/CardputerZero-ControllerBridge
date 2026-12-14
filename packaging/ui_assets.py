"""Extract device assets directly from the simulator's self-contained UI."""

import base64
import io
import json
import re

from fontTools.ttLib import TTFont


def assets(project):
    html = (project / "simulator/dualsense-receiver.html").read_text()

    def section(name):
        return html.split('id="' + name + '"', 1)[1].split(">", 1)[1].split("</", 1)[0].strip()

    art = json.loads(section("ds-controller-art"))
    for name, model in art.items():
        for element in ("art", "cap", "rear"):
            if element not in model:
                continue
            yield name + "-" + element + ".png", base64.b64decode(model.pop(element).split(",")[1])
    yield "pads.json", json.dumps(art).encode()
    yield "mesh.gz", base64.b64decode(section("ds-offline-gyro-bytes"))
    data = re.search(r'woff2;base64,([^"]+)', html)[1]
    font = TTFont(io.BytesIO(base64.b64decode(data)), recalcTimestamp=False)
    font.flavor = None
    output = io.BytesIO()
    font.save(output)
    yield "pixel.ttf", output.getvalue()
    yield "glyphs.txt", "".join(map(chr, font.getBestCmap())).encode()
    yield "font-license.txt", html.split('id="ds5-font-licenses"><pre>')[1].split("</pre>")[0].encode()
    yield "ASSETS.md", (project / "simulator/gyro-mesh/ASSETS.md").read_bytes()
