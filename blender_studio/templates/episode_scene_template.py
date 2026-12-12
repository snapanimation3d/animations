"""Starter Episode 3+ Blender 4.5 LTS Scene Template (Incremental Per-Beat Ready).

Copy this file to `episodes/<new-slug>/blender_scene.py` and customize!
Demonstrates:
  - Named beats (`SCENE_CUT_SECS`, `BEAT_IDS`, `get_beats()`) + `render_ranges` for fast single-beat re-renders
  - Vibrant sunlit architectural world (NEVER plain white/gray!)
  - Official .pmx character import with toggleable outfit parts (`outfit_parts={"coattails": False}`)
  - Real 120fps CMU + 30fps VRM mocap composition via `bake_composed_character(..., frame_ranges=...)`
  - Verified expressive anime facial shape-key animation + auto-blinks (ZERO narration lip-sync!)
  - Smooth Bezier 9:16 camera sweeps with CONSTANT hard cuts at beat boundaries
"""
import math
import bpy
from mathutils import Vector

from blender_studio.character_rig import CharacterRig
from blender_studio.config import ASSETS_DIR
from blender_studio.mocap_retarget import bake_composed_character, layer_upper_body, load_retargeted_clip
from blender_studio.scene_setup import (
    add_passive_collider,
    create_studio_camera,
    keyframe_camera_shots,
    make_pbr_material,
    setup_sunlit_world,
)

CMU_DIR = ASSETS_DIR / "animations" / "cmu"
VRM_DIR = ASSETS_DIR / "animations" / "bvh"

# Define editorial scene cut timestamps and beat IDs for `--beats B1,B2` incremental rendering:
SCENE_CUT_SECS = [4.0, 8.0]
BEAT_IDS = ["B1", "B2", "B3"]


def get_beats(timeline: dict | None = None, fps: int = 30) -> dict[str, tuple[float, float]]:
    """Lightweight beat table (zero Blender overhead) read by `render_episode.py --beats`."""
    dur = float((timeline or {}).get("duration") or 12.0)
    edges = [0.0] + list(SCENE_CUT_SECS) + [dur]
    return {bid: (float(edges[i]), float(edges[i + 1])) for i, bid in enumerate(BEAT_IDS)}


def build_scene(
    scene: bpy.types.Scene,
    timeline: dict,
    fps: int = 30,
    mode: str = "final",
    render_ranges: list[tuple[int, int]] | None = None,
) -> dict:
    """Build the Episode 3+ 3D world, characters, composed mocap, and camera keyframes."""
    duration = float(timeline.get("duration") or 12.0)

    def f(sec: float) -> int:
        return max(1, int(round(sec * fps)) + 1)

    # 1. Sunlit Cerulean Sky World + 3-Point Anime Lighting
    setup_sunlit_world(scene, sun_elevation_deg=42.0, sun_azimuth_deg=35.0, sun_energy=3.2)

    # 2. Grounded Architectural Floor
    bpy.ops.mesh.primitive_plane_add(size=24.0, location=(0.0, 0.0, 0.0))
    floor_obj = bpy.context.active_object
    floor_obj.name = "StudioFloor"
    floor_obj.data.materials.append(make_pbr_material("WarmStoneTile", color=(0.76, 0.65, 0.50), roughness=0.35))
    add_passive_collider(floor_obj, friction=0.6)

    # 3. Load Official Hu Tao (.pmx) with Toggleable Outfit Parts (e.g. coattails/cape/hat) + Crisp Anime Outlines
    hu_tao = CharacterRig.load(
        "hu_tao",
        name="HuTao",
        target_height=1.58,
        outfit_parts={"coattails": False},
        add_outline=True,
        outline_thickness=0.0020,
        enable_physics=False,
    )

    # 4. Compose Real CMU + VRM Mocap (passes `frame_ranges=render_ranges` for fast single-beat updates!)
    clip_cache: dict = {}
    c_idle = load_retargeted_clip(hu_tao, VRM_DIR / "neutral_idle2.bvh", auto_yaw_align=False, clip_cache=clip_cache)
    c_pride = load_retargeted_clip(hu_tao, VRM_DIR / "pride.bvh", upper_body_only=True, auto_yaw_align=False, clip_cache=clip_cache)

    def hu_tao_eval(t: float) -> dict:
        pose = layer_upper_body(
            c_idle.sample(t * 0.85, loop_mode="pingpong"),
            c_pride.sample(t * 0.72, loop_mode="pingpong"),
            hu_tao,
            weight=0.80,
        )
        return {
            "root_x": 0.0, "root_y": 0.0, "root_z": 0.0,
            "yaw_deg": 0.0, "pose": pose, "hand_pose": "relaxed",
            "ground_mode": "feet", "surface_z_fn": (lambda _x, _y: 0.0),
        }

    bake_composed_character(
        hu_tao, fps, duration, hu_tao_eval, "HuTao",
        scene_cut_secs=SCENE_CUT_SECS,
        frame_ranges=render_ranges,
    )

    # 5. Verified Expressive Anime Faces + Auto-Blinks (ZERO narration lip-sync!)
    hu_tao.add_auto_blinks(1, f(duration))
    hu_tao.set_expression("playful_grin", frame=1, stepped=True)
    hu_tao.set_expression("curious", frame=f(4.0), stepped=True)
    hu_tao.set_expression("laugh_joy", frame=f(8.0), stepped=True)

    # 6. Smooth 9:16 Vertical Studio Camera Shots (AUTOMATIC 1-frame CONSTANT hard cuts between beats!)
    cam, tgt = create_studio_camera(scene, location=(0.9, -3.4, 1.35), target=(0.0, 0.0, 0.95), lens=42.0)
    keyframe_camera_shots(
        cam,
        tgt,
        shots=[
            # Shot 1 (Beat B1): smooth Bezier push-in, hard-cut on last frame before B2
            [
                (0.0, (1.1, -3.5, 1.35), (0.0, 0.0, 0.95), 42.0),
                (3.96, (0.5, -3.0, 1.38), (0.0, 0.0, 0.98), 46.0),
            ],
            # Shot 2 (Beat B2): fresh angle, hard-cut on last frame before B3
            [
                (4.0, (-0.9, -2.8, 1.42), (0.0, 0.0, 1.02), 48.0),
                (7.96, (-0.3, -2.9, 1.38), (0.0, 0.0, 1.00), 45.0),
            ],
            # Shot 3 (Beat B3): wide payoff shot
            [
                (8.0, (0.2, -3.2, 1.32), (0.0, 0.0, 0.98), 42.0),
                (duration, (0.4, -3.4, 1.36), (0.0, 0.0, 0.96), 40.0),
            ],
        ],
        fps=fps,
    )

    return {
        "duration": duration,
        "beats": get_beats(timeline, fps),
        "thumbnails": [
            {"name": "thumb_vertical_01.png", "time": duration * 0.25, "horizontal": False},
            {"name": "thumb_horizontal_01.png", "time": duration * 0.75, "horizontal": True},
        ],
    }
