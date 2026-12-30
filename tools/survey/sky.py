"""The sky, and the light it gives. One photographed sky (Poly Haven, CC0) becomes studio/survey/sky.bin.

    python tools/survey/sky.py kloofendal_48d_partly_cloudy_puresky_8k.hdr

The picture holds the upper half, with more rows near the horizon, where a rider looks. The strength and colour of
sunlight, skylight and haze are measured in the same photo, so that the ground is lit by the sky that shows.
"""

import io
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack  # noqa: E402

DEST = Path(__file__).resolve().parents[2] / "studio/survey/sky.bin"
EXPOSURE = 0.95
WIDE, HIGH = 8192, 1024
BLUE = 1.75  # cameras show the blue of a clear sky deeper than it is measured


def display(light):
    """Scene light to display RGB: true up to 0.6, then a soft end. The shaders do the same."""
    over = np.maximum(light - 0.6, 0)
    x = np.minimum(light, 0.6) + 0.4 * (1 - np.exp(-over / 0.4))
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)


def graded(light, gain):
    """The sky as photos of mountain roads show it, brighter and bluer than its light on the land."""
    grey = light @ np.array([0.3, 0.6, 0.1], light.dtype)
    return np.maximum(grey[..., None] + (light - grey[..., None]) * BLUE, 0.03) * gain


def main(source):
    import cv2
    from PIL import Image

    sky = cv2.imread(str(source), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_COLOR)[..., ::-1].astype(np.float32)
    h, w, _ = sky.shape
    up = np.pi / 2 - (np.arange(h) + 0.5) / h * np.pi
    round_ = (np.arange(w) + 0.5) / w * 2 * np.pi
    bright = cv2.GaussianBlur(sky @ np.float32([0.2126, 0.7152, 0.0722]), (0, 0), 3)
    i, j = np.unravel_index(np.argmax(bright), bright.shape)
    area = (np.pi / h) * (2 * np.pi / w) * np.cos(up)[:, None]
    beside = np.cos(up)[:, None] * np.cos(round_ - round_[j])[None] * np.cos(up[i]) + np.sin(up)[:, None] * np.sin(up[i])
    disc = beside > np.cos(np.radians(3))
    sun = (sky * (area * disc)[..., None]).sum((0, 1))
    flat = (sky * (area * ~disc * np.maximum(0, np.sin(up))[:, None])[..., None]).sum((0, 1))
    # The side of an upright wall sees half of the sky.
    lit = sun * np.sin(up[i]) + flat
    balance = lit[1] / lit  # sunlit white paper on the ground comes out white
    print("sun height", np.degrees(up[i]).round(2), "sun", sun, "sky", flat, "balance", balance)

    clear = np.where(disc[..., None], np.minimum(sky, 4), sky)
    top = clear[: h // 2][::-1]  # from the horizon up
    t = (np.arange(HIGH) + 0.5) / HIGH
    row = (0.55 * t + 0.45 * t * t) * (h // 2) - 0.5
    gx, gy = np.meshgrid((np.arange(WIDE, dtype=np.float32) + 0.5) / WIDE * w - 0.5, row.astype(np.float32))
    seen = cv2.remap(top, gx, gy, cv2.INTER_AREA if w > WIDE else cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    picture = display(graded(seen * balance.astype(np.float32) * EXPOSURE, 1.6))
    noise = np.random.default_rng(4).random(picture.shape[:2])[..., None] - 0.5
    out = io.BytesIO()
    Image.fromarray(np.clip(np.rint(picture * 255 + noise), 0, 255).astype(np.uint8)[::-1]).save(
        out, "AVIF", quality=58, speed=4, subsampling="4:2:0"
    )
    # The haze in front of far land has the colour of the sky low above the horizon, without its clouds.
    low = np.median(top[round(h / 180) : round(h / 180 * 5)], axis=0)
    ring = cv2.GaussianBlur(np.tile(low, (3, 1))[None].reshape(1, -1, 3), (0, 0), w / 40)[0][w : 2 * w]
    air = graded(ring.reshape(64, -1, 3).mean(1) * balance * EXPOSURE, 1.22)
    header = {
        "sun": {"up": round(float(np.sin(up[i])), 5), "at": round(j / w, 5)},
        # Light on level ground, with 1 for sun and sky together.
        "direct": [round(float(v), 4) for v in sun * np.sin(up[i]) / lit],
        "sky": [round(float(v), 4) for v in flat / lit],
        "air": [[round(float(v), 4) for v in c] for c in air],
        # Straight up, for reflections in water and glass.
        "zenith": [round(float(v), 4) for v in graded(np.median(top[-h // 9 :].reshape(-1, 3), 0) * balance * EXPOSURE, 1.4)],
    }
    data = pack.container(header, {"picture": out.getvalue()})
    DEST.write_bytes(data)
    print(DEST, len(data) // 1000, "kB", {k: header[k] for k in ("sun", "direct", "sky")}, air[::8].round(3).tolist())


if __name__ == "__main__":
    main(Path(sys.argv[1]))
