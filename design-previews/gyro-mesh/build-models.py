"""Build the four controller GLBs offline, using only the Python standard library."""
import argparse
from pathlib import Path

from glb_tools import Scene
from joycon import build_joycon
from pro import build_pro
from sony import build_sony


HERE = Path(__file__).resolve().parent
MODELS = {
    "ds5": ("DualSense 30th Anniversary", build_sony),
    "edge": ("DualSense Edge 30th Anniversary", lambda scene: build_sony(scene, edge=True)),
    "joycon": ("Nintendo Switch Joy-Con (L/R)", build_joycon),
    "pro": ("Nintendo Switch Pro Controller", build_pro),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE, help="Output directory")
    parser.add_argument("models", nargs="*", metavar="MODEL", help=", ".join(MODELS))
    args = parser.parse_args()
    for identifier in args.models:
        if identifier not in MODELS:
            parser.error(f"Unknown model {identifier!r}. Choose from {', '.join(MODELS)}")
    args.out.mkdir(parents=True, exist_ok=True)
    for identifier in args.models or MODELS:
        title, build = MODELS[identifier]
        scene = Scene(title)
        build(scene)
        path = args.out / (identifier + ".glb")
        scene.write(path)
        print(f"{path.name}  {len(scene.meshes)} meshes  {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
