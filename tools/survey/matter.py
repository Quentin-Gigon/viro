"""Close-up photos of grass, rock, gravel and so on (Poly Haven, CC0) as one file, studio/survey/matter.bin.

    python tools/survey/matter.py FOLDER     FOLDER holds <id>_diff, <id>_nor and <id>_disp pictures

The aerial photo gives the ground its colour. These pictures only add the grain of the material, so each is divided by
its own mean colour. Large blotches go too, because they would repeat every few metres.
"""

import io
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daylight  # noqa: E402
import pack  # noqa: E402

DEST = Path(__file__).resolve().parents[2] / "studio/survey/matter.bin"
SIZE = 1024
MEAN = 0.25  # the mean of every layer, so that it can be up to four times as bright in places
# Name in the shader, picture, metres across. Tiles divide a square's side, so that they go on in the next one.
LAYERS = [
    ("turf", "leafy_grass", 2), ("wood", "forrest_ground_01", 2.5), ("rock", "rock_face_03", 5), ("scree", "rocks_ground_01", 2.5),
    ("asphalt", "asphalt_04", 4), ("gravel", "rocky_trail", 2), ("soil", "farm_soil", 2.5), ("setts", "patterned_cobblestone", 2.5),
    ("concrete", "concrete_floor_worn_001", 4), ("wall", "stone_wall_04", 2), ("cracked", "asphalt_02", 4), ("straw", "withered_grass", 2),
    ("tiles", "roof_09", 4), ("planks", "weathered_brown_planks", 2), ("bark", "pine_bark", 2),
]


def avif(pixels, quality):
    from PIL import Image

    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "AVIF", quality=quality, speed=4, subsampling="4:4:4" if quality > 60 else "4:2:0")
    return out.getvalue()


def main(folder):
    import cv2

    def read(name, kind):
        path = next(folder.glob(f"{name}_{kind}.*"))
        im = cv2.imread(str(path), cv2.IMREAD_COLOR)[..., ::-1]
        return cv2.resize(im, (SIZE, SIZE), interpolation=cv2.INTER_AREA)

    blocks, layers = {}, []
    for k, (role, name, tile) in enumerate(LAYERS):
        light = daylight.linear(read(name, "diff"))
        big = np.tile(light, (3, 3, 1))[SIZE // 2 : -SIZE // 2, SIZE // 2 : -SIZE // 2]
        blur = cv2.GaussianBlur(big, (0, 0), SIZE / 7)[SIZE // 2 : -SIZE // 2, SIZE // 2 : -SIZE // 2]
        mean = light.mean((0, 1))
        grain = light / mean * (mean / blur) ** (0.4 if role in ("rock", "wall") else 0.8)
        grain *= 1 / grain.mean((0, 1))
        colour = daylight.display(np.clip(grain * MEAN, 0, 1))
        normal, height = read(name, "nor"), read(name, "disp")[..., 0].astype(np.float32)
        low, high = np.percentile(height, [1, 99])
        relief = np.dstack([normal[..., 0], normal[..., 1], np.clip((height - low) / max(1, high - low) * 255, 0, 255).astype(np.uint8)])
        blocks[f"colour{k}"] = avif(np.rint(colour * 255).astype(np.uint8), 48)
        blocks[f"relief{k}"] = avif(relief, 52)
        layers.append({"name": role, "tile": tile, "mean": [round(float(v), 4) for v in mean]})
        print(role, name, len(blocks[f"colour{k}"]) // 1000, len(blocks[f"relief{k}"]) // 1000, "kB", mean.round(3), flush=True)
    data = pack.container({"size": SIZE, "mean": MEAN, "layers": layers}, blocks)
    DEST.write_bytes(data)
    print(DEST, len(data) // 1000, "kB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
