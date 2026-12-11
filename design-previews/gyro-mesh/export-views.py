"""Render the four GLB files to multi-angle review sheets. Requires Node.js and Pillow."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
MODELS = {
    "ds5": ("DualSense", "PlayStation 30 周年"),
    "edge": ("DualSense Edge", "PlayStation 30 周年"),
    "joycon": ("Joy-Con", "初代 Nintendo Switch"),
    "pro": ("Nintendo Switch Pro Controller", "初代 Nintendo Switch"),
}
VIEWS = {"front": "正面", "oblique": "右前方 · 水平 38° / 俯视 14°", "side": "正侧面 90°",
         "back": "背面 180°", "caps": "键帽近景 68°"}
PAPER = "#ebece6"
PANEL = "#dce0d9"
INK = "#192b28"
MUTED = "#4d645c"


def get_font(size, latin=False):
    fonts = [os.environ.get("REVIEW_FONT")]
    if latin:
        fonts.append("/System/Library/Fonts/HelveticaNeue.ttc")
    fonts += ["/System/Library/Fonts/STHeiti Medium.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "C:/Windows/Fonts/msyh.ttc"]
    for name in fonts:
        if name and Path(name).is_file():
            return ImageFont.truetype(name, size)
    raise RuntimeError("Set REVIEW_FONT to a font file containing Chinese characters.")


def put_image(page, folder, model, view, box):
    left, top, right, bottom = box
    size = (right-left, bottom-top)
    layer = Image.frombytes("RGBA", (800, 470), (folder / f"{model}-{view}.rgba").read_bytes())
    layer.thumbnail(size, Image.Resampling.LANCZOS)
    at = (left+(size[0]-layer.width)//2, top+(size[1]-layer.height)//2)
    page.paste(layer, at, layer)


def board(folder, output, model):
    page = Image.new("RGB", (1460, 900), PAPER)
    pen = ImageDraw.Draw(page)
    title, edition = MODELS[model]
    pen.text((36, 21), title, fill=INK, font=get_font(39, True))
    pen.text((1424, 37), edition, anchor="ra", fill=MUTED, font=get_font(21))
    # The wide close-up uses the same camera projection and surfaces as the other views.
    cells = {"front": (36, 92, 708, 504), "oblique": (722, 92, 1424, 504),
             "side": (36, 520, 486, 872), "back": (499, 520, 949, 872),
             "caps": (962, 520, 1424, 872)}
    for view, (left, top, right, bottom) in cells.items():
        pen.rectangle((left, top, right, bottom), fill=PANEL)
        pen.text((left+14, top+10), VIEWS[view], font=get_font(20), fill=MUTED)
        put_image(page, folder, model, view, (left+5, top+36, right-5, bottom-8))
    page.save(output / f"{model}.png", optimize=True)


def overview(folder, output):
    page = Image.new("RGB", (1528, 1180), PAPER)
    draw = ImageDraw.Draw(page)
    draw.text((28, 18), "手柄三维模型", fill=INK, font=get_font(38))
    columns = ["front", "oblique", "side", "caps"]
    for j, view in enumerate(columns):
        draw.text((32+370*j, 75), VIEWS[view], fill=MUTED, font=get_font(19))
    for row, (model, (title, _)) in enumerate(MODELS.items()):
        top = 113 + row*265
        draw.text((29, top), title, fill=INK, font=get_font(25, True))
        for j, view in enumerate(columns):
            left=28+370*j
            box=(left,top+38,left+358,top+245)
            draw.rectangle(box,fill=PANEL)
            put_image(page,folder,model,view,box)
    page.save(output/"four-views.png", optimize=True)


def orbit(folder, output):
    frames=[]
    with (folder/"orbit.rgba").open("rb") as raw:
        for _ in range(72):
            layer=Image.frombytes("RGBA",(640,360),raw.read(640*360*4))
            frame=Image.new("RGB",layer.size,PANEL)
            frame.paste(layer,mask=layer.getchannel("A"))
            frames.append(frame.resize((480,270),Image.Resampling.LANCZOS))
    frames[0].save(output/"center-orbit.png",save_all=True,append_images=frames[1:],
                   duration=50,loop=0,optimize=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=HERE)
    output=parser.parse_args().out
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        subprocess.run(["node", str(HERE/"render-views.cjs"), str(folder)], check=True)
        for model in MODELS:
            board(folder,output,model)
        overview(folder,output)
        orbit(folder,output)


if __name__ == "__main__":
    main()
