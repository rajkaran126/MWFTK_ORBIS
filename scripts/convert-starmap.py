"""Convert the NASA SVS HDR star map (EXR, linear) into an 8-bit sRGB JPEG for real-time use.

    python scripts/convert-starmap.py [--exposure 1.0]

Why: a 4K float texture is too heavy for integrated GPUs (measured 1.3 FPS on Intel UHD) and decoding the EXR stalls
the browser's main thread. Tone mapping: v = 1 - exp(-exposure * x) (keeps the Milky Way and faint stars visible while
compressing bright stars), then the standard sRGB transfer function. Star positions are unchanged (same projection).
Source credit: NASA/Goddard Space Flight Center Scientific Visualization Studio. Gaia DR2: ESA/Gaia/DPAC.
"""
import argparse
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "public" / "assets" / "sky" / "starmap_2020_4k.exr"
DST = SRC.with_suffix(".jpg")

ap = argparse.ArgumentParser()
ap.add_argument("--exposure", type=float, default=1.0)
args = ap.parse_args()

with OpenEXR.File(str(SRC)) as f:
    ch = f.channels()
    if "RGB" in ch:
        rgb = np.asarray(ch["RGB"].pixels, dtype=np.float32)
    else:
        rgb = np.stack([np.asarray(ch[c].pixels, dtype=np.float32) for c in ("R", "G", "B")], axis=-1)
rgb = np.nan_to_num(np.clip(rgb, 0, None))
print(f"source {SRC.name}: {rgb.shape[1]}x{rgb.shape[0]}, linear mean {rgb.mean():.4f}, p99.9 {np.percentile(rgb, 99.9):.3f}")
t = 1.0 - np.exp(-args.exposure * rgb)
srgb = np.where(t <= 0.0031308, 12.92 * t, 1.055 * np.power(t, 1 / 2.4) - 0.055)
img = (np.clip(srgb, 0, 1) * 255 + 0.5).astype(np.uint8)
Image.fromarray(img, "RGB").save(DST, quality=92, optimize=True)
print(f"wrote {DST.name}: {DST.stat().st_size} bytes, 8-bit mean {img.mean():.1f}")
