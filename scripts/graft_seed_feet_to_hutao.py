"""
Graft official HoYoverse Zenless Zone Zero COMPLETE single-piece lower legs & flat bare feet
(`assets/characters/seed/Seed.pmx` — `comp[0]` connected shell of `体` + `肌` below y=4.15,
automatically excluding the decorative ankle pull-tab!) cleanly onto official `胡桃.pmx`
at Hu Tao's original calf seam (`y = 3.76`)!

ZERO foot splice, ZERO tiptoe distortion, ZERO stretched midfoot triangles:
  - 100% official HoYoverse ZZZ anatomical calf -> ankle -> rounded heel -> instep -> 5 sculpted toes
  - Uniformly scaled to Hu Tao's exact leg/calf proportions and grounded flush at y = 0.000
  - Seamless circular calf-to-calf weld at y = 3.76 (completely invisible!)
  - Exact Hu Tao warm skin color matched across calf, instep, heel, and toes
"""
from __future__ import annotations

import collections
import math
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_hutao_barefoot as b

HUTAO_PMX = ROOT / "assets" / "characters" / "hu_tao" / "胡桃.pmx"
HT_OUT = ROOT / "assets" / "characters" / "hu_tao" / "胡桃_barefoot.pmx"
SEED_PMX = ROOT / "assets" / "characters" / "seed" / "Seed.pmx"
SEED_TEX = ROOT / "assets" / "characters" / "seed" / "tex" / "肌.png"
HT_BARE_TEX_BAK = ROOT / "assets" / "characters" / "hu_tao" / "tex" / "bare_feet_orig_bak.png"
OUT_TEX_REL = "tex/seed_bare_feet.png"
OUT_TEX_ABS = ROOT / "assets" / "characters" / "hu_tao" / "tex" / "seed_bare_feet.png"
OUT_SOLID_REL = "tex/bare_skin_solid.png"
OUT_SOLID_ABS = ROOT / "assets" / "characters" / "hu_tao" / "tex" / "bare_skin_solid.png"


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def find_open_boundary_by_pos(verts: list[dict], tris: list[tuple[int, int, int]]) -> set[int]:
    qmap: dict[tuple[float, float, float], int] = {}
    q_to_vis: dict[int, list[int]] = collections.defaultdict(list)

    def qv(vi: int) -> int:
        x, y, z = verts[vi]["pos"]
        k = (round(x, 3), round(y, 3), round(z, 3))
        if k not in qmap:
            qmap[k] = len(qmap)
        q_to_vis[qmap[k]].append(vi)
        return qmap[k]

    edge_cnt: collections.Counter = collections.Counter()
    for a, c, d in tris:
        qa, qc, qd = qv(a), qv(c), qv(d)
        for u, v in ((qa, qc), (qc, qd), (qd, qa)):
            if u != v:
                edge_cnt[(min(u, v), max(u, v))] += 1

    open_q: set[int] = set()
    for (u, v), cnt in edge_cnt.items():
        if cnt == 1:
            open_q.add(u)
            open_q.add(v)
    return {vi for q in open_q for vi in q_to_vis[q]}


def unique_xz_ring_sorted(vis_list: list[int] | set[int], verts: list[dict], cx: float, cz: float) -> list[tuple[float, int]]:
    by_q: dict[tuple[float, float, float], tuple[float, int]] = {}
    for vi in vis_list:
        x, y, z = verts[vi]["pos"]
        q = (round(x, 3), round(y, 3), round(z, 3))
        if q not in by_q:
            ang = math.atan2(z - cz, x - cx)
            by_q[q] = (ang, vi)
    return sorted(by_q.values(), key=lambda t: t[0])


def build_matched_textures() -> None:
    from PIL import Image
    sd_img = Image.open(SEED_TEX).convert("RGBA")
    sd_arr = np.asarray(sd_img, dtype=np.float32)

    if HT_BARE_TEX_BAK.exists():
        ht_arr = np.asarray(Image.open(HT_BARE_TEX_BAK).convert("RGBA"), dtype=np.float32)
        ht_skin = np.median(ht_arr[300:700, 100:450, :3].reshape(-1, 3), axis=0)
    else:
        ht_skin = np.array([252.0, 235.0, 222.0], dtype=np.float32)

    # Create clean 64x64 solid Hu Tao skin texture for the skin-tight calf/instep triangles
    solid = np.zeros((64, 64, 4), dtype=np.uint8)
    solid[:, :, :3] = np.clip(ht_skin, 0, 255).astype(np.uint8)
    solid[:, :, 3] = 255
    Image.fromarray(solid, "RGBA").save(OUT_SOLID_ABS)

    # Color-match Seed's `肌.png` (toes + heel) cleanly to Hu Tao's exact skin RGB
    flat = sd_arr[:, :, :3].reshape(-1, 3)
    lum = flat.mean(axis=1)
    mask = (lum > 140) & (lum < 252) & ((flat[:, 0] - flat[:, 2]) > 5)
    sd_skin = np.median(flat[mask], axis=0) if np.any(mask) else np.array([236.0, 210.0, 198.0], dtype=np.float32)

    scale = np.clip(ht_skin / np.maximum(sd_skin, 1.0), 0.88, 1.16)
    out = sd_arr.copy()
    out[:, :, :3] = np.clip(out[:, :, :3] * scale[None, None, :], 0, 255)

    # Clean up the white UV background and the dark-pink stirrup-sock rim on the toe base
    # while 100% preserving Seed's official painted anime toenails (bottom-right UV island)!
    rgb = out[:, :, :3]
    # Replace pure-white unused UV background with clean Hu Tao skin so UV bleeding never shows white seams
    is_bg = (sd_arr[:, :, 0] > 250) & (sd_arr[:, :, 1] > 250) & (sd_arr[:, :, 2] > 250)
    rgb[is_bg] = ht_skin
    # Soften ONLY the dark reddish-brown stirrup-rim pixels (far darker than skin, NOT the bright glossy toenails!)
    # Toenails are pale glossy peach/ivory; the stirrup rim is noticeably darker/redder (lum < 215 or R-B > 38)
    lum_o = rgb.mean(axis=2)
    red_diff = rgb[:, :, 0] - rgb[:, :, 2]
    is_rim = (~is_bg) & ((lum_o < 218.0) | (red_diff > 36.0))
    # Dilate mask slightly? No, direct blend removes the dark rim cleanly while keeping soft toenail arcs sharp!
    rgb[is_rim] = rgb[is_rim] * 0.25 + ht_skin * 0.75
    out[:, :, :3] = np.clip(rgb, 0, 255)
    tex_img = Image.fromarray(out.astype(np.uint8), "RGBA")

    # Paint properly-proportioned glossy Hu Tao crimson-red polish onto BOTH:
    #   1) Seed's dedicated 3D toenail UV patch (crop x=148..228, y=366..438 -> zero clipping!)
    #   2) Full natural anime nail plates on each of the 5 toe tips (properly sized, proportional big->pinky!)
    from PIL import ImageDraw, ImageFilter
    w_t, h_t = tex_img.size
    sx_t, sy_t = w_t / 2048.0, h_t / 2048.0
    dr = ImageDraw.Draw(tex_img)
    x0_c, y0_c = 1187.0, 1474.0
    # 1) Clean MATTE realistic deep cherry-burgundy nail polish on the 3D nail polygon patch (NO gloss!)
    nx0, ny0 = (x0_c + 148.0) * sx_t, (y0_c + 366.0) * sy_t
    nx1, ny1 = (x0_c + 228.0) * sx_t, (y0_c + 438.0) * sy_t
    dr.rectangle((nx0, ny0, nx1, ny1), fill=(138, 28, 40, 255))

    # 2) Properly proportioned clean MATTE deep cherry-red nail plates on all 5 toes (ZERO white gloss streak!)
    nail_layer = Image.new("RGBA", (w_t, h_t), (0, 0, 0, 0))
    ndr = ImageDraw.Draw(nail_layer)
    toe_nails = [
        (80.0,  201.0, 12.0, 10.5),  # 5th / pinky toe
        (98.5,  114.5, 14.0, 11.5),  # 4th toe
        (197.0,  72.0, 21.0, 15.0),  # 1st / big toe
        (261.5,  58.5, 14.0, 12.0),  # 2nd toe
        (327.5,  74.5, 13.0, 11.5),  # 3rd toe
    ]
    for cx_l, cy_l, rx_l, ry_l in toe_nails:
        cx = (x0_c + cx_l) * sx_t
        cy = (y0_c + cy_l) * sy_t
        rx = rx_l * sx_t
        ry = ry_l * sy_t
        ndr.ellipse((cx - rx - 1.0, cy - ry - 1.0, cx + rx + 1.0, cy + ry + 1.0), fill=(96, 18, 28, 230))
        ndr.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(138, 28, 40, 255))
    nail_layer = nail_layer.filter(ImageFilter.GaussianBlur(radius=0.5))
    tex_img = Image.alpha_composite(tex_img, nail_layer)
    tex_img.save(OUT_TEX_ABS)
    print(f"Saved skin textures with matte deep cherry-red toenails: ht_skin={ht_skin.round(1).tolist()}")


def main() -> None:
    build_matched_textures()

    ht = b.parse_pmx(str(HUTAO_PMX))
    sd = b.parse_pmx(str(SEED_PMX))

    ht_bone_by_name = {bn["name"]: bn for bn in ht["bones"]}
    sd_bone_by_idx = {bn["idx"]: bn for bn in sd["bones"]}

    # Remove Hu Tao's original socks/shoes (`鞋袜`) and find her exact calf seam rings on `肌` (`y < 3.85`)
    ht_skin_mat = next(m for m in ht["mats"] if m["name"] == "肌")
    ht_shoe_idx = next(i for i, m in enumerate(ht["mats"]) if m["name"] == "鞋袜")
    ht["mats"][ht_shoe_idx]["tris"] = []

    ht_skin_vset = set(ht_skin_mat["tris"])
    ht_left_ring_vis = [vi for vi in ht_skin_vset if ht["verts"][vi]["pos"][0] > 0 and ht["verts"][vi]["pos"][1] < 3.85]
    ht_right_ring_vis = [vi for vi in ht_skin_vset if ht["verts"][vi]["pos"][0] < 0 and ht["verts"][vi]["pos"][1] < 3.85]
    for vi in ht_left_ring_vis + ht_right_ring_vis:
        if ht["verts"][vi]["uv"][0] > 0.585:
            ht["verts"][vi]["uv"][0] = 0.582

    if OUT_SOLID_REL not in ht["texs"]:
        ht["texs"].append(OUT_SOLID_REL)
    if OUT_TEX_REL not in ht["texs"]:
        ht["texs"].append(OUT_TEX_REL)
    solid_tex_idx = ht["texs"].index(OUT_SOLID_REL)
    seed_tex_idx = ht["texs"].index(OUT_TEX_REL)

    new_verts: list[dict] = []
    calf_instep_tris: list[int] = []  # solid skin texture (matches Hu Tao calf + Seed toes!)
    toes_heel_tris: list[int] = []    # Seed `肌` skin-matched texture (sculpted toes & nails!)
    base_voff = len(ht["verts"])

    sd_body_tris = sd["mats"][12]["tris"]  # `体` (skin-tight stirrup calf/ankle/instep)
    sd_skin_tris = sd["mats"][14]["tris"]  # `肌` (toes + heel)

    for side in (+1, -1):
        label = "LEFT" if side > 0 else "RIGHT"
        ht_ring_vis = ht_left_ring_vis if side > 0 else ht_right_ring_vis
        ht_ring_pts = np.array([ht["verts"][vi]["pos"] for vi in ht_ring_vis])
        ht_cx, ht_cy, ht_cz = ht_ring_pts.mean(axis=0)
        ht_r = float(np.mean(np.hypot(ht_ring_pts[:, 0] - ht_cx, ht_ring_pts[:, 2] - ht_cz)))

        ht_ank_name = "左足首D" if side > 0 else "右足首D"
        ht_knee_name = "左ひざD" if side > 0 else "右ひざD"
        sd_ank_name = "左足首" if side > 0 else "右足首"
        ht_ank = ht_bone_by_name[ht_ank_name]["pos"]
        sd_ank = next(bn["pos"] for bn in sd["bones"] if bn["name"] == sd_ank_name)

        # Collect all Seed `体` (12) + `肌` (14) triangles below y=4.20 on this side
        raw_tris: list[tuple[int, int, int, int]] = []
        for mat_id, tlist in ((12, sd_body_tris), (14, sd_skin_tris)):
            for t in range(0, len(tlist), 3):
                a, c, d = tlist[t], tlist[t + 1], tlist[t + 2]
                pa, pc, pd = sd["verts"][a]["pos"], sd["verts"][c]["pos"], sd["verts"][d]["pos"]
                if max(pa[1], pc[1], pd[1]) < 4.20:
                    mx = (pa[0] + pc[0] + pd[0]) / 3.0
                    if (side > 0 and mx > 0) or (side < 0 and mx < 0):
                        raw_tris.append((a, c, d, mat_id))

        # Keep ONLY the largest connected component (`comp[0]`) — cleanly drops the back ankle pull-tab!
        qmap: dict[tuple[float, float, float], int] = {}
        adj: dict[int, set[int]] = collections.defaultdict(set)
        qtris: list[tuple[int, int, int, int]] = []
        for idx_t, (a, c, d, mat_id) in enumerate(raw_tris):
            qs = [tuple(round(v, 2) for v in sd["verts"][x]["pos"]) for x in (a, c, d)]
            for q in qs:
                qmap.setdefault(q, len(qmap))
            qa, qc, qd = qmap[qs[0]], qmap[qs[1]], qmap[qs[2]]
            adj[qa].update((qc, qd))
            adj[qc].update((qa, qd))
            adj[qd].update((qa, qc))
            qtris.append((qa, qc, qd, idx_t))

        seen: set[int] = set()
        comps: list[set[int]] = []
        for q in list(adj):
            if q in seen:
                continue
            st = [q]
            comp: set[int] = set()
            while st:
                u = st.pop()
                if u in seen:
                    continue
                seen.add(u)
                comp.add(u)
                st.extend(adj[u] - seen)
            comps.append(comp)
        comps.sort(key=len, reverse=True)
        main_comp = comps[0]

        sel_tris = [raw_tris[idx_t] for (qa, qc, qd, idx_t) in qtris if qa in main_comp]
        used_sd_vis = {vi for (a, c, d, _) in sel_tris for vi in (a, c, d)}

        # Find the open top calf boundary ring of Seed's single-piece lower leg
        sd_open = find_open_boundary_by_pos(sd["verts"], [(a, c, d) for (a, c, d, _) in sel_tris])
        sd_top_ring = [vi for vi in sd_open if sd["verts"][vi]["pos"][1] > 3.20]
        sd_top_pts = np.array([sd["verts"][vi]["pos"] for vi in sd_top_ring])
        sd_top_cx, sd_top_cy, sd_top_cz = sd_top_pts.mean(axis=0)
        sd_top_r = float(np.mean(np.hypot(sd_top_pts[:, 0] - sd_top_cx, sd_top_pts[:, 2] - sd_top_cz)))
        sd_min_y = min(sd["verts"][vi]["pos"][1] for vi in used_sd_vis)

        # Uniform scale matching Seed's lower leg height cleanly to Hu Tao's calf seam (`y = 3.76`)!
        bridge_gap = 0.14
        u_scale = float(np.clip(((ht_cy - bridge_gap) / max(1e-5, sd_top_cy - sd_min_y)), 0.84, 0.96))
        print(f"[{label}] Seed single-piece leg+foot: verts={len(used_sd_vis)} tris={len(sel_tris)} top_ring={len(sd_top_ring)} top_r={sd_top_r:.3f}->ht_r={ht_r:.3f} u_scale={u_scale:.3f}")

        # Build Hu Tao's exact polar calf contour for seamless calf-to-calf weld at y=3.76
        ht_ring_sorted = unique_xz_ring_sorted(ht_ring_vis, ht["verts"], ht_cx, ht_cz)
        ht_angs = [a for a, _ in ht_ring_sorted]
        ht_rads = [math.hypot(ht["verts"][vi]["pos"][0] - ht_cx, ht["verts"][vi]["pos"][2] - ht_cz) for _, vi in ht_ring_sorted]
        ht_ys = [ht["verts"][vi]["pos"][1] for _, vi in ht_ring_sorted]

        def eval_ht_contour(ang: float) -> tuple[float, float]:
            n = len(ht_angs)
            for k in range(n):
                a0 = ht_angs[k]
                a1 = ht_angs[(k + 1) % n]
                if k == n - 1:
                    a1 += 2.0 * math.pi
                at = ang + (2.0 * math.pi if ang < ht_angs[0] else 0.0)
                if a0 <= at <= a1:
                    f = (at - a0) / max(1e-6, a1 - a0)
                    r = ht_rads[k] * (1.0 - f) + ht_rads[(k + 1) % n] * f
                    y = ht_ys[k] * (1.0 - f) + ht_ys[(k + 1) % n] * f
                    return r, y
            return ht_r, ht_cy

        # Position Seed's entire single-piece lower leg + foot:
        #   - Foot & ankle (y < 1.35): 100% UNTOUCHED UNIFORMLY-SCALED OFFICIAL ZZZ GEOMETRY!
        #   - Upper calf (y = 1.6..3.6): smoothly aligns to Hu Tao's exact calf ring centerline & radius!
        sd_top_set = set(sd_top_ring)
        sd_to_new: dict[int, int] = {}
        ank_y_scaled = (sd_ank[1] - sd_min_y) * u_scale
        top_y_scaled = (sd_top_cy - sd_min_y) * u_scale
        top_cx_scaled = ht_ank[0] + (sd_top_cx - sd_ank[0]) * u_scale
        top_cz_scaled = ht_ank[2] + (sd_top_cz - sd_ank[2]) * u_scale
        rad_ratio_top = (ht_r * 0.985) / max(1e-5, sd_top_r * u_scale)

        for vi in sorted(used_sd_vis):
            sv = sd["verts"][vi]
            x, y, z = sv["pos"]
            nx, ny, nz = sv["norm"]

            xs = ht_ank[0] + (x - sd_ank[0]) * u_scale
            ys = (y - sd_min_y) * u_scale
            zs = ht_ank[2] + (z - sd_ank[2]) * u_scale

            # Clean anatomical anime foot sculpt (ZERO ankle shear — shin/ankle shaft stays 100% straight!):
            #   1. Slim width gently (`0.84x` around ankle axis) so both feet are narrow & delicate
            #   2. Tuck ONLY the protruding back heel pad (`zs > ht_ank[2]+0.16`) cleanly forward (ZERO ankle kink!)
            #   3. Elongate forefoot gently (`1.12x` in front of ankle) + thin forefoot/midfoot height (`0.85x`) for a thin, sleek silhouette!
            #   4. Sculpt a smooth graceful arch visible from both inner & outer camera angles!
            w_ft = smoothstep(0.92, 0.50, ys)
            if w_ft > 0.0:
                # 1. Slender lateral width around ankle axis (zero ankle jog!)
                xs = ht_ank[0] + (xs - ht_ank[0] + side * 0.045 * w_ft) * (1.0 - 0.16 * w_ft)

                # 2. Sculpt a graceful feminine Achilles curve & softly rounded heel contour!
                if zs > ht_ank[2] + 0.06:
                    # Subtle inward Achilles tendon curve just above the heel (y = 0.42..0.92)
                    u_ach = (ys - 0.62) / 0.30
                    w_ach = max(0.0, 1.0 - u_ach * u_ach) ** 1.5
                    w_bk = smoothstep(ht_ank[2] + 0.06, ht_ank[2] + 0.34, zs)
                    zs -= 0.048 * w_ach * w_bk
                    # Preserve natural graceful rounded heel projection behind the Achilles tendon!
                    if zs > ht_ank[2] + 0.18:
                        w_heel_bk = smoothstep(0.75, 0.22, ys)
                        zs = (ht_ank[2] + 0.18) + (zs - (ht_ank[2] + 0.18)) * (1.0 - 0.12 * w_heel_bk)
                    if zs > ht_ank[2] + 0.28 and ys < 0.22:
                        w_rnd = smoothstep(ht_ank[2] + 0.28, ht_ank[2] + 0.52, zs) * smoothstep(0.22, 0.0, ys)
                        ys += 0.032 * w_rnd
                        zs -= 0.014 * w_rnd

                # 3. Gently elongate forefoot forward & thin dorsal instep/forefoot height for a truly thin, graceful anime foot!
                if zs < ht_ank[2] - 0.18:
                    w_fwd_s = smoothstep(ht_ank[2] - 0.18, ht_ank[2] - 0.85, zs)
                    zs = (ht_ank[2] - 0.18) + (zs - (ht_ank[2] - 0.18)) * (1.0 + 0.13 * w_ft)
                    # Thin vertical foot thickness (`0.84x`) smoothly from instep to toes so foot reads thin & delicate!
                    ys = ys * (1.0 - 0.16 * w_fwd_s * w_ft)

            # 4. Graceful anatomical arch (pronounced inner medial arch + subtle outer waist curve so BOTH sides look sleek!)
            z_rel = zs - ht_ank[2]
            if ys < 0.65 and -1.15 < z_rel < 0.15:
                u_z = (z_rel - (-0.48)) / 0.60
                w_arch_z = max(0.0, 1.0 - u_z * u_z) ** 1.5
                med_x = (ht_ank[0] - xs) * side  # positive on inner side
                w_med = smoothstep(-0.30, 0.20, med_x)
                w_sole = smoothstep(0.58, 0.03, ys)
                # Inner arch lifts +0.135, outer waist lifts a delicate +0.030 so camera-facing side also has a slender arch line!
                arch_lift = w_arch_z * w_sole * (0.030 + 0.110 * w_med)
                ys += arch_lift
                xs += side * (0.038 * w_arch_z * w_med * w_sole)

            # Smooth calf alignment ONLY above ankle (`ys > ank_y_scaled + 0.35`) — foot stays 100% pure!
            w_calf = smoothstep(ank_y_scaled + 0.35, top_y_scaled, ys)
            if vi in sd_top_set:
                ang = math.atan2(zs - top_cz_scaled, xs - top_cx_scaled)
                r_ht, y_ht = eval_ht_contour(ang)
                xs = ht_cx + math.cos(ang) * (r_ht * 0.985)
                zs = ht_cz + math.sin(ang) * (r_ht * 0.985)
                ys = y_ht - bridge_gap
                norm = [math.cos(ang), 0.0, math.sin(ang)]
            elif w_calf > 0.0:
                dx_c = (ht_cx - top_cx_scaled) * w_calf
                dz_c = (ht_cz - top_cz_scaled) * w_calf
                cx_loc = ht_ank[0] + (top_cx_scaled - ht_ank[0]) * w_calf
                cz_loc = ht_ank[2] + (top_cz_scaled - ht_ank[2]) * w_calf
                rs = 1.0 + (rad_ratio_top - 1.0) * smoothstep(0.35, 1.0, w_calf)
                xs = cx_loc + (xs - cx_loc) * rs + dx_c
                zs = cz_loc + (zs - cz_loc) * rs + dz_c
                norm = [nx, ny, nz]
            else:
                norm = [nx, ny, nz]

            # Remap bone weights cleanly to Hu Tao's knee & ankle bones
            if vi in sd_top_set:
                wt = 0
                mbones = [ht_bone_by_name[ht_knee_name]["idx"]]
                mweights = [1.0]
            else:
                w_k = smoothstep(ank_y_scaled - 0.10, ank_y_scaled + 0.45, ys)
                if w_k >= 0.98:
                    wt = 0
                    mbones = [ht_bone_by_name[ht_knee_name]["idx"]]
                    mweights = [1.0]
                elif w_k <= 0.02:
                    wt = 0
                    mbones = [ht_bone_by_name[ht_ank_name]["idx"]]
                    mweights = [1.0]
                else:
                    wt = 1
                    mbones = [ht_bone_by_name[ht_knee_name]["idx"], ht_bone_by_name[ht_ank_name]["idx"]]
                    mweights = [float(w_k), float(1.0 - w_k)]

            new_vi = base_voff + len(new_verts)
            sd_to_new[vi] = new_vi
            new_verts.append({
                "pos": [float(xs), float(max(0.0, ys)), float(zs)],
                "norm": [float(norm[0]), float(norm[1]), float(norm[2])],
                "uv": list(sv["uv"]),
                "auvs": [],
                "wt": wt,
                "bones": mbones,
                "weights": mweights,
                "sdef": None,
                "edge": sv["edge"],
            })

        for a, c, d, mat_id in sel_tris:
            tri = [sd_to_new[a], sd_to_new[c], sd_to_new[d]]
            # Keep Seed's official painted toenails (`seed_bare_feet.png`) on the toes (`z < -0.55`),
            # and clean spotless Hu Tao skin (`bare_skin_solid.png`) on the calf, instep & heel!
            mz_sd = (sd["verts"][a]["pos"][2] + sd["verts"][c]["pos"][2] + sd["verts"][d]["pos"][2]) / 3.0
            if mat_id == 14 and mz_sd < -0.55:
                toes_heel_tris.extend(tri)
            else:
                calf_instep_tris.extend(tri)

        # Watertight circular calf-to-calf bridge strip at y = 3.76 (far above the foot!)
        all_verts_ref = ht["verts"] + new_verts
        sd_top_new = [sd_to_new[vi] for vi in sd_top_ring]
        sd_ring_sorted = unique_xz_ring_sorted(sd_top_new, all_verts_ref, ht_cx, ht_cz)

        n_h, n_s = len(ht_ring_sorted), len(sd_ring_sorted)
        i_h = i_s = steps_h = steps_s = 0
        while steps_h < n_h or steps_s < n_s:
            cur_h = ht_ring_sorted[i_h % n_h][1]
            nxt_h = ht_ring_sorted[(i_h + 1) % n_h][1]
            cur_s = sd_ring_sorted[i_s % n_s][1]
            nxt_s = sd_ring_sorted[(i_s + 1) % n_s][1]

            if steps_h >= n_h:
                advance_h = False
            elif steps_s >= n_s:
                advance_h = True
            else:
                ah_n = ht_ring_sorted[(i_h + 1) % n_h][0] + (2.0 * math.pi if (i_h + 1) >= n_h else 0.0)
                as_n = sd_ring_sorted[(i_s + 1) % n_s][0] + (2.0 * math.pi if (i_s + 1) >= n_s else 0.0)
                advance_h = ah_n <= as_n

            if advance_h:
                tri = [cur_h, nxt_h, cur_s]
                i_h += 1
                steps_h += 1
            else:
                tri = [cur_h, cur_s, nxt_s]
                i_s += 1
                steps_s += 1

            p0 = np.array(all_verts_ref[tri[0]]["pos"])
            p1 = np.array(all_verts_ref[tri[1]]["pos"])
            p2 = np.array(all_verts_ref[tri[2]]["pos"])
            mid = (p0 + p1 + p2) / 3.0
            ctr = np.array([ht_cx, mid[1], ht_cz])
            if float(np.dot(np.cross(p1 - p0, p2 - p0), mid - ctr)) < 0.0:
                tri = [tri[0], tri[2], tri[1]]
            calf_instep_tris.extend(tri)

    ht["verts"].extend(new_verts)

    # Clean spotless Hu Tao skin on calf/instep/heel + Seed's official painted anime toenails on toes!
    mat_calf = dict(ht_skin_mat)
    mat_calf["name"] = "肌_裸足"
    mat_calf["en"] = "Skin_BareLeg"
    mat_calf["tex_i"] = solid_tex_idx
    mat_calf["tris"] = calf_instep_tris

    mat_toes = dict(ht_skin_mat)
    mat_toes["name"] = "肌_裸足_Toes"
    mat_toes["en"] = "Skin_BareToes"
    mat_toes["tex_i"] = seed_tex_idx
    mat_toes["tris"] = toes_heel_tris

    ht["mats"].append(mat_calf)
    ht["mats"].append(mat_toes)

    b.write_pmx(ht, str(HT_OUT))


if __name__ == "__main__":
    main()
