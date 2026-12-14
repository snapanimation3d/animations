"""Video-to-Mocap AI Bridge (GVHMR / WHAM -> Studio SMPL `.npz`) & Pre-Flight Motion Quality Inspector.

Enables future `3danim` episodes to capture 100% realistic human motion from ANY reference video
(e.g. walking up a ramp, stepping onto an escalator, tripping, dancing) using free local AI
video-to-mocap models (`GVHMR` or `WHAM` on RTX 4080), convert directly into our studio's native
SMPL `.npz` schema consumed by `blender_studio/mocap_retarget.py`, and pre-flight inspect ANY
`.npz` / `.bvh` clip BEFORE loading Blender to catch:
  - T2M stair-climbing confusion (climb slope > 32 deg when you asked for a gentle ramp!)
  - Root teleports / tracking glitches
  - Abnormal stride speeds or frozen clips

CLI Usage:
  python blender_studio/video_mocap_bridge.py --inspect assets/animations/generated/my_clip.npz
  python blender_studio/video_mocap_bridge.py --from-gvhmr path/to/hmr4d_results.pt --out assets/animations/captured/ramp_walk.npz --fps 30
  python blender_studio/video_mocap_bridge.py --from-wham path/to/wham_output.pkl --out assets/animations/captured/ramp_walk.npz --fps 30
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import pickle
import sys
from typing import Any

import numpy as np


def _to_np(x: Any) -> np.ndarray:
    if hasattr(x, "detach"):
        x = x.detach().cpu().numpy()
    return np.asarray(x, dtype=np.float32)


def convert_gvhmr_to_smpl_npz(
    gvhmr_pt_path: str | Path,
    out_npz_path: str | Path,
    *,
    fps: float = 30.0,
    smooth_root_sigma: float = 0.0,
) -> Path:
    """Convert GVHMR `hmr4d_results.pt` global world-grounded SMPL output to studio `.npz`."""
    import torch

    gvhmr_pt_path = Path(gvhmr_pt_path)
    out_npz_path = Path(out_npz_path)
    out_npz_path.parent.mkdir(parents=True, exist_ok=True)

    res = torch.load(str(gvhmr_pt_path), map_location="cpu", weights_only=False)
    sp = res.get("smpl_params_global") or res.get("smpl_params_incam") or res
    if "global_orient" not in sp or "body_pose" not in sp:
        raise KeyError(f"GVHMR file {gvhmr_pt_path} missing global_orient/body_pose (keys: {list(sp.keys())})")

    go = _to_np(sp["global_orient"]).reshape(-1, 1, 3)
    bp = _to_np(sp["body_pose"]).reshape(go.shape[0], -1, 3)
    # Pad/slice cleanly to SMPL-22 (root + 21 body joints)
    if bp.shape[1] > 21:
        bp = bp[:, :21, :]
    poses = np.concatenate([go, bp], axis=1)
    transl = _to_np(sp.get("transl", np.zeros((go.shape[0], 3), dtype=np.float32))).reshape(-1, 3)

    if smooth_root_sigma > 0.0 and len(transl) >= 5:
        transl = _gaussian_smooth_1d(transl, sigma=smooth_root_sigma)

    np.savez(
        str(out_npz_path),
        poses=poses,
        transl=transl,
        fps=np.float32(fps),
        coord_sys=np.array("y_up"),
        source=np.array(f"gvhmr:{gvhmr_pt_path.name}"),
    )
    return out_npz_path


def convert_wham_to_smpl_npz(
    wham_pkl_path: str | Path,
    out_npz_path: str | Path,
    *,
    subject_id: int | None = None,
    fps: float = 30.0,
    smooth_root_sigma: float = 0.0,
) -> Path:
    """Convert WHAM `wham_output.pkl` world-grounded SMPL output to studio `.npz`."""
    wham_pkl_path = Path(wham_pkl_path)
    out_npz_path = Path(out_npz_path)
    out_npz_path.parent.mkdir(parents=True, exist_ok=True)

    with open(wham_pkl_path, "rb") as f:
        data = pickle.load(f)

    if isinstance(data, dict) and "pose_world" not in data:
        # Subject-keyed dictionary {0: {...}, 1: {...}}
        keys = sorted(data.keys())
        sid = subject_id if (subject_id is not None and subject_id in data) else keys[0]
        rec = data[sid]
    else:
        rec = data

    pose_w = _to_np(rec["pose_world"])
    n_f = pose_w.shape[0]
    poses = pose_w.reshape(n_f, -1, 3)[:, :22, :]
    transl = _to_np(rec.get("trans_world", rec.get("transl", np.zeros((n_f, 3), dtype=np.float32)))).reshape(n_f, 3)

    if smooth_root_sigma > 0.0 and len(transl) >= 5:
        transl = _gaussian_smooth_1d(transl, sigma=smooth_root_sigma)

    np.savez(
        str(out_npz_path),
        poses=poses,
        transl=transl,
        fps=np.float32(fps),
        coord_sys=np.array("y_up"),
        source=np.array(f"wham:{wham_pkl_path.name}"),
    )
    return out_npz_path


def _gaussian_smooth_1d(arr: np.ndarray, sigma: float = 1.0) -> np.ndarray:
    rad = max(1, int(math.ceil(sigma * 3.0)))
    xs = np.arange(-rad, rad + 1, dtype=np.float32)
    kern = np.exp(-0.5 * (xs / max(1e-4, sigma)) ** 2)
    kern /= kern.sum()
    padded = np.pad(arr, ((rad, rad), (0, 0)), mode="edge")
    out = np.empty_like(arr)
    for c in range(arr.shape[1]):
        out[:, c] = np.convolve(padded[:, c], kern, mode="valid")
    return out


def _parse_bvh_root_positions(path: Path) -> tuple[np.ndarray, float, float]:
    """Parse exact root XYZ positions (in meters) and FPS from any BVH (Bandai, LAFAN1, CMU, VRM).

    Reads exact `CHANNELS` column indices AND derives exact meter scale directly from HIERARCHY leg bone
    `OFFSET` lengths (works uniformly across cm, inches, MMD 0.08-unit, and meter skeletons!).
    """
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    mi = next((i for i, l in enumerate(lines) if l.strip() == "MOTION"), -1)
    if mi < 0:
        raise ValueError(f"Invalid BVH (no MOTION section): {path}")

    ft_line = next((l for l in lines[mi : mi + 6] if "Frame Time:" in l), "Frame Time: 0.033333")
    ft = float(ft_line.split(":")[-1].strip())
    fps = 1.0 / max(1e-5, ft)

    # Parse hierarchy: track joint names, offsets, and channel start offsets
    cur_joint = ""
    ch_cursor = 0
    root_pos_cols: list[tuple[int, int, int]] = []
    leg_offsets: dict[str, float] = {}
    leg_keys = (
        "leftleg", "lowerleg_l", "leftlowerleg", "l_knee", "leftshin", "ltibia",
        "leftfoot", "foot_l", "l_ankle", "lfoot",
        "rightleg", "lowerleg_r", "rightlowerleg", "r_knee", "rightshin", "rtibia",
        "rightfoot", "foot_r", "r_ankle", "rfoot",
    )
    for l in lines[:mi]:
        s = l.strip()
        if s.startswith("ROOT ") or s.startswith("JOINT "):
            cur_joint = s.split(None, 1)[1].strip()
        elif s.startswith("OFFSET ") and cur_joint:
            parts = s.split()[1:4]
            if len(parts) == 3:
                ox, oy, oz = float(parts[0]), float(parts[1]), float(parts[2])
                norm_j = cur_joint.split(":")[-1].lower()
                if norm_j in leg_keys:
                    leg_offsets[norm_j] = math.sqrt(ox * ox + oy * oy + oz * oz)
        elif s.startswith("CHANNELS "):
            toks = s.split()
            n_ch = int(toks[1])
            ch_names = toks[2 : 2 + n_ch]
            norm_j = cur_joint.split(":")[-1].lower()
            if (len(root_pos_cols) == 0 or norm_j in ("hips", "pelvis", "root")) and all(
                c in ch_names for c in ("Xposition", "Yposition", "Zposition")
            ):
                ix = ch_cursor + ch_names.index("Xposition")
                iy = ch_cursor + ch_names.index("Yposition")
                iz = ch_cursor + ch_names.index("Zposition")
                root_pos_cols.append((ix, iy, iz))
            ch_cursor += n_ch

    if not root_pos_cols:
        root_pos_cols = [(0, 1, 2)]

    # Compute exact leg length (thigh + shin) from hierarchy offsets -> exact meters-per-unit scale!
    l_thigh = next((leg_offsets[k] for k in ("leftleg", "lowerleg_l", "leftlowerleg", "l_knee", "leftshin", "ltibia") if k in leg_offsets), 0.0)
    l_shin = next((leg_offsets[k] for k in ("leftfoot", "foot_l", "l_ankle", "lfoot") if k in leg_offsets), 0.0)
    r_thigh = next((leg_offsets[k] for k in ("rightleg", "lowerleg_r", "rightlowerleg", "r_knee", "rightshin", "rtibia") if k in leg_offsets), 0.0)
    r_shin = next((leg_offsets[k] for k in ("rightfoot", "foot_r", "r_ankle", "rfoot") if k in leg_offsets), 0.0)
    src_leg_len = (l_thigh + l_shin) if (l_thigh > 1e-4 and l_shin > 1e-4) else (r_thigh + r_shin)

    pts = []
    for l in lines[mi + 1 :]:
        s = l.strip()
        if not s or s.startswith(("Frames:", "Frame Time:")):
            continue
        vals = [float(x) for x in s.split()]
        if len(vals) < 3:
            continue
        px = py = pz = 0.0
        for ix, iy, iz in root_pos_cols:
            if max(ix, iy, iz) < len(vals):
                px += vals[ix]
                py += vals[iy]
                pz += vals[iz]
        pts.append((px, py, pz))

    arr = np.asarray(pts, dtype=np.float64)
    if src_leg_len > 1e-4:
        scale_to_m = 0.85 / src_leg_len
    else:
        med_y = float(np.median(np.abs(arr[:, 1]))) if len(arr) else 1.0
        scale_to_m = 0.01 if med_y > 40.0 else (0.08 if med_y > 5.0 else 1.0)
    return arr * scale_to_m, fps, scale_to_m


def preflight_motion_clip(
    path: str | Path,
    *,
    start_sec: float = 0.0,
    end_sec: float | None = None,
) -> dict[str, Any]:
    """Zero-Blender fast motion quality pre-flight check for `.npz` (SMPL) or `.bvh` files."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Motion clip not found: {path}")

    ext = path.suffix.lower()
    warnings: list[str] = []

    if ext == ".npz":
        d = np.load(str(path), allow_pickle=True)
        fps = float(d["fps"].item() if "fps" in d and np.ndim(d["fps"]) == 0 else (d["fps"][0] if "fps" in d else 30.0))
        coord = str(d["coord_sys"].item() if "coord_sys" in d and np.ndim(d["coord_sys"]) == 0 else (d["coord_sys"] if "coord_sys" in d else "y_up")).lower()
        tr = np.asarray(d["transl"], dtype=np.float64) if "transl" in d else np.zeros((1, 3))
        if coord == "z_up":
            horiz = tr[:, :2]
            up = tr[:, 2]
        else:
            horiz = tr[:, [0, 2]]
            up = tr[:, 1]
    elif ext == ".bvh":
        arr_m, fps, _scale_to_m = _parse_bvh_root_positions(path)
        horiz = arr_m[:, [0, 2]]
        up = arr_m[:, 1]
    else:
        return {"path": str(path), "supported": False, "note": f"Inspect {ext} directly inside Blender audit"}

    n_total = len(up)
    if n_total < 2:
        return {"path": str(path), "frames": n_total, "ok": False, "warnings": ["Clip has <2 frames"]}

    i0 = max(0, min(n_total - 2, int(round(max(0.0, start_sec) * fps))))
    i1 = n_total if end_sec is None else max(i0 + 2, min(n_total, int(round(end_sec * fps)) + 1))
    # Auto-skip frame-0 T-pose calibration jump on un-sliced CMU/VRM BVHs when frame 0->1 is a calibration snap!
    if ext == ".bvh" and i0 == 0 and (i1 - i0) >= 6:
        d0 = float(np.hypot(np.linalg.norm(horiz[1] - horiz[0]), up[1] - up[0]))
        med_d = float(np.median(np.hypot(np.linalg.norm(np.diff(horiz[1:i1], axis=0), axis=1), np.diff(up[1:i1]))))
        if d0 > max(0.08, med_d * 8.0):
            i0 = 1

    horiz = horiz[i0:i1]
    up = up[i0:i1]
    n_frames = len(up)
    dur = max(0.0, (n_frames - 1) / max(1.0, fps))
    if n_frames < 2:
        return {"path": str(path), "frames": n_frames, "ok": False, "warnings": ["Clip slice has <2 frames"]}

    dh = np.diff(horiz, axis=0)
    du = np.diff(up)
    step_h = np.linalg.norm(dh, axis=1)
    step_3d = np.sqrt(step_h ** 2 + du ** 2)
    spd_3d = step_3d * fps
    net_h = float(np.linalg.norm(horiz[-1] - horiz[0]))
    net_up = float(up[-1] - up[0])
    total_path_h = float(step_h.sum())
    mean_spd = total_path_h / max(1e-4, dur)
    max_step_cm = float(step_3d.max() * 100.0)
    max_du_cm = float(np.abs(du).max() * 100.0)

    # Measure max climb angle over 0.5s sliding windows (catches T2M 45-deg stair-marching masquerading as ramp walk!)
    win = max(1, int(round(0.5 * fps)))
    max_climb_deg = 0.0
    for i in range(0, max(1, n_frames - win)):
        wh = float(np.linalg.norm(horiz[i + win] - horiz[i]))
        wu = float(up[i + win] - up[i])
        if wh > 0.20 and wu > 0.08:
            ang = math.degrees(math.atan2(wu, wh))
            if ang > max_climb_deg:
                max_climb_deg = ang

    if max_climb_deg > 32.0:
        warnings.append(
            f"STEEP CLIMB WARNING: peak 0.5s climb slope = {max_climb_deg:.1f} deg (>32 deg) — "
            f"looks like STAIR CLIMBING / marching! For a 15-25 deg ramp, use flat Tier-1 optical mocap + terrain_adapt_feet instead."
        )
    if float(spd_3d.max()) > 5.5:
        warnings.append(f"ROOT TELEPORT/SPIKE WARNING: peak root speed = {float(spd_3d.max()):.2f} m/s ({max_step_cm:.1f} cm/frame)")
    if max_du_cm > 5.0:
        warnings.append(f"VERTICAL POP WARNING: peak vertical root step = {max_du_cm:.2f} cm/frame")

    return {
        "path": str(path),
        "frames": n_frames,
        "fps": round(fps, 2),
        "duration_sec": round(dur, 2),
        "net_horiz_m": round(net_h, 2),
        "net_up_m": round(net_up, 2),
        "mean_horiz_speed_mps": round(mean_spd, 2),
        "peak_root_speed_mps": round(float(spd_3d.max()), 2),
        "peak_climb_slope_deg": round(max_climb_deg, 1),
        "peak_vert_step_cm": round(max_du_cm, 2),
        "ok": len(warnings) == 0,
        "warnings": warnings,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="GVHMR/WHAM Video-to-Mocap Bridge & Motion Quality Pre-Flight Inspector")
    p.add_argument("--inspect", default="", help="Pre-flight inspect any .npz or .bvh motion clip")
    p.add_argument("--start-sec", type=float, default=0.0, help="Optional slice start seconds for --inspect")
    p.add_argument("--end-sec", type=float, default=None, help="Optional slice end seconds for --inspect")
    p.add_argument("--from-gvhmr", default="", help="Convert GVHMR hmr4d_results.pt -> studio SMPL .npz")
    p.add_argument("--from-wham", default="", help="Convert WHAM wham_output.pkl -> studio SMPL .npz")
    p.add_argument("--out", default="", help="Output .npz path for --from-gvhmr / --from-wham")
    p.add_argument("--fps", type=float, default=30.0)
    p.add_argument("--smooth-root", type=float, default=0.0, help="Optional Gaussian sigma for root translation smoothing")
    args = p.parse_args()

    if args.from_gvhmr:
        if not args.out:
            raise ValueError("--out is required with --from-gvhmr")
        out_p = convert_gvhmr_to_smpl_npz(args.from_gvhmr, args.out, fps=args.fps, smooth_root_sigma=args.smooth_root)
        print("[video_mocap_bridge] Converted GVHMR ->", out_p)
        print(json.dumps(preflight_motion_clip(out_p), indent=2))
    elif args.from_wham:
        if not args.out:
            raise ValueError("--out is required with --from-wham")
        out_p = convert_wham_to_smpl_npz(args.from_wham, args.out, fps=args.fps, smooth_root_sigma=args.smooth_root)
        print("[video_mocap_bridge] Converted WHAM ->", out_p)
        print(json.dumps(preflight_motion_clip(out_p), indent=2))
    elif args.inspect:
        rep = preflight_motion_clip(args.inspect, start_sec=args.start_sec, end_sec=args.end_sec)
        print(json.dumps(rep, indent=2))
        sys.exit(0 if rep.get("ok", True) else 1)
    else:
        p.print_help()


if __name__ == "__main__":
    main()
