"""
Fix anatomical foot proportions on `assets/characters/hu_tao/胡桃_barefoot.pmx`
and soften overly red toe-tip shading in `assets/characters/hu_tao/tex/bare_feet.png`.

Fixes:
  1. Un-splays the outward duck-foot twist on the forefoot/toes (aligns forefoot centerline with ankle).
  2. Slims the overly wide forefoot (`0.862 -> ~0.70` PMX units) to slender anime proportions matching Hu Tao's legs.
  3. Streamlines the chunky/bulbous forefoot & instep height while keeping the sole & heel cleanly grounded at y=0.
  4. Recomputes smooth area-weighted vertex normals on the barefoot mesh (`肌_裸足`).
  5. Softens the bruised reddish-pink toe-tip blush in `tex/bare_feet.png` to match Hu Tao's clean warm skin tone.

Always preserves originals in `*_orig_bak.*` on first run so re-runs are idempotent and 100% reversible.
"""
from __future__ import annotations

import math
import os
import shutil
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_hutao_barefoot as b

PMX_PATH = ROOT / "assets" / "characters" / "hu_tao" / "胡桃_barefoot.pmx"
PMX_BAK = ROOT / "assets" / "characters" / "hu_tao" / "胡桃_barefoot_orig_bak.pmx"
TEX_PATH = ROOT / "assets" / "characters" / "hu_tao" / "tex" / "bare_feet.png"
TEX_BAK = ROOT / "assets" / "characters" / "hu_tao" / "tex" / "bare_feet_orig_bak.png"


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def fix_pmx_feet() -> None:
    if not PMX_BAK.exists():
        shutil.copy2(PMX_PATH, PMX_BAK)
        print(f"Backed up original PMX -> {PMX_BAK}")

    pmx = b.parse_pmx(str(PMX_BAK))
    bare_mat = next(m for m in pmx["mats"] if m["name"] == "肌_裸足")
    bare_tris = bare_mat["tris"]
    bare_vset = sorted(set(bare_tris))

    ank_L = next(bn["pos"] for bn in pmx["bones"] if bn["name"] == "左足首D")
    ank_R = next(bn["pos"] for bn in pmx["bones"] if bn["name"] == "右足首D")

    for side, ank in ((+1.0, ank_L), (-1.0, ank_R)):
        ank_x = float(ank[0])
        ank_y = float(ank[1])
        ank_z = float(ank[2])

        side_vis = [
            vi for vi in bare_vset
            if (pmx["verts"][vi]["pos"][0] * side) > 0.0 and pmx["verts"][vi]["pos"][1] < 1.85
        ]
        # Measure original forefoot center X for smooth un-splaying
        ff_xs = [pmx["verts"][vi]["pos"][0] for vi in side_vis if pmx["verts"][vi]["pos"][2] < -0.95]
        ff_cx = float(np.mean(ff_xs)) if ff_xs else ank_x
        target_ff_cx = ank_x + side * 0.025  # subtle natural 2.5mm anatomical offset, zero duck-splay!

        for vi in side_vis:
            x, y, z = pmx["verts"][vi]["pos"]

            # Weight 0 above ankle (y >= 1.45), 1 across full foot (y <= 0.92)
            w_foot = smoothstep(1.42, 0.90, y)
            if w_foot <= 0.0:
                continue

            # Weight along foot length from heel (z >= +0.10 -> 0) to forefoot/toes (z <= -1.25 -> 1)
            w_fwd = smoothstep(0.05, -1.25, z)

            # 1. Smoothly un-splay forefoot centerline back into alignment with ankle
            cur_cx = ank_x + (ff_cx - ank_x) * w_fwd
            tgt_cx = ank_x + (target_ff_cx - ank_x) * w_fwd
            dx_local = x - cur_cx

            # 2. Slim overly wide forefoot & toes (`0.82x` laterally) + slightly slim outer heel (`0.93x`)
            lat_scale = 1.0 - (0.07 + 0.12 * w_fwd) * w_foot
            x_new = tgt_cx + dx_local * lat_scale

            # 3. Gently slim bulky forefoot/instep thickness (`y`) & subtly shorten overly long protruding toe tips
            # Keep sole flush at y=0, gently lower dorsal bulk of forefoot/midfoot
            w_instep = smoothstep(-0.15, -1.15, z) * smoothstep(1.10, 0.72, y)
            y_scale = 1.0 - 0.16 * w_instep
            y_new = y * y_scale

            # 4. Gently ground heel bottom (`z > 0.02, y < 0.35`) so heel rests naturally flush with ball of foot
            w_heel = smoothstep(-0.08, 0.18, z) * smoothstep(0.55, 0.12, y)
            y_new = max(0.0, y_new - 0.032 * w_heel)

            # 5. Subtly tighten overly long forward toe reach (`z < -1.10`) by 6% for delicate anime foot length
            if z < -1.10:
                z_new = -1.10 + (z + 1.10) * (1.0 - 0.06 * w_foot)
            else:
                z_new = z

            pmx["verts"][vi]["pos"] = [float(x_new), float(y_new), float(z_new)]

        # Re-ground lowest sole vertex of this foot cleanly to y = 0.000
        min_y_foot = min(pmx["verts"][vi]["pos"][1] for vi in side_vis if pmx["verts"][vi]["pos"][1] < 0.5)
        if abs(min_y_foot) > 1e-4:
            for vi in side_vis:
                y_cur = pmx["verts"][vi]["pos"][1]
                w_g = smoothstep(1.50, 0.95, y_cur)
                pmx["verts"][vi]["pos"][1] = float(max(0.0, y_cur - min_y_foot * w_g))

    # Recompute smooth area-weighted vertex normals for foot vertices (y < 1.45)
    n_accum = {vi: np.zeros(3, dtype=np.float64) for vi in bare_vset}
    for t in range(0, len(bare_tris), 3):
        a, bi, c = bare_tris[t], bare_tris[t + 1], bare_tris[t + 2]
        pa = np.array(pmx["verts"][a]["pos"], dtype=np.float64)
        pb = np.array(pmx["verts"][bi]["pos"], dtype=np.float64)
        pc = np.array(pmx["verts"][c]["pos"], dtype=np.float64)
        fn = np.cross(pb - pa, pc - pa)
        n_accum[a] += fn
        n_accum[bi] += fn
        n_accum[c] += fn

    for vi in bare_vset:
        if pmx["verts"][vi]["pos"][1] < 1.42:
            nv = n_accum[vi]
            nl = float(np.linalg.norm(nv))
            if nl > 1e-8:
                nv /= nl
                pmx["verts"][vi]["norm"] = [float(nv[0]), float(nv[1]), float(nv[2])]

    # Print post-fix left-foot dimensions
    pts_L = [pmx["verts"][vi]["pos"] for vi in bare_vset if pmx["verts"][vi]["pos"][0] > 0 and pmx["verts"][vi]["pos"][1] < 1.5]
    xs = [p[0] for p in pts_L]; ys = [p[1] for p in pts_L]; zs = [p[2] for p in pts_L]
    print(f"Post-fix L foot: X={min(xs):.3f}..{max(xs):.3f} (w={max(xs)-min(xs):.3f}), Z={min(zs):.3f}..{max(zs):.3f} (len={max(zs)-min(zs):.3f})")

    b.write_pmx(pmx, str(PMX_PATH))


def fix_bare_feet_texture() -> None:
    if not TEX_PATH.exists():
        return
    if not TEX_BAK.exists():
        shutil.copy2(TEX_PATH, TEX_BAK)
        print(f"Backed up original texture -> {TEX_BAK}")
    try:
        from PIL import Image
    except ImportError:
        print("PIL not available in system python; skipping texture softening")
        return
    img = Image.open(TEX_BAK).convert("RGBA")
    arr = np.asarray(img, dtype=np.float32)
    # Sample clean skin base color from center-left pure calf region
    skin_ref = np.median(arr[300:700, 100:450, :3].reshape(-1, 3), axis=0)
    # Soften overly dark/red bruised toe-tip blush (bottom 35% of texture) toward clean warm skin
    h, w, _ = arr.shape
    y_start = int(h * 0.68)
    region = arr[y_start:, :, :3]
    # Detect pixels that are noticeably darker/redder than clean skin
    diff = np.linalg.norm(region - skin_ref[None, None, :], axis=-1)
    blend = np.clip((diff - 8.0) / 45.0, 0.0, 0.72)[..., None]
    arr[y_start:, :, :3] = region * (1.0 - blend) + skin_ref[None, None, :] * blend
    out_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    out_img.save(TEX_PATH)
    print(f"Softened toe-tip redness in {TEX_PATH} (skin_ref={skin_ref.round(1).tolist()})")


if __name__ == "__main__":
    fix_pmx_feet()
    fix_bare_feet_texture()
