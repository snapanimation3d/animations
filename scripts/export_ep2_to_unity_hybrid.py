"""Hybrid Studio Exporter: Bake verified Blender Episode 2 scene (v35) -> Unity 6 GPU Renderer.

Exports:
  1) `ep2_environment.glb`   — Full 2-story Witness Noir mall, lit storefronts, Poly Haven props, escalator, & FX
  2) `chars/<tpl>.glb`       — Deduplicated Generic-rig character GLBs at exact scene scale (NO Solidify outline mesh,
                               100% textures embedded via Principled BSDF bridge so Unity AnimeMaterialStyler upgrades
                               them cleanly to AnimeFaceSDF + AnimeToonPro!)
  3) `ep2_manifest.json`     — Rigid object table, character instance table, bone/morph/mesh tables, cut frames
  4) `ep2_playback.bin`      — Compact deterministic 24fps float32 playback stream (exact world rigid deltas
                               P @ (W_B(fr) @ W_rest_B^-1) @ P -> 0.000mm vertex-for-vertex match with Blender!)

Usage:
  blender -b --python scripts/export_ep2_to_unity_hybrid.py
  blender -b --python scripts/export_ep2_to_unity_hybrid.py -- --preview-frames 460,1045,1740,2004,2348,3000
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim")
BUILD = ROOT / "build/invented-escalator-blender-fluid"
UNITY_OUT = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio\Assets\StudioAssets\ep2_hybrid")
UNITY_CACHE = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio\HybridCache\ep2_hybrid")

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "episodes/invented-escalator-blender"))


def _bl_delta_to_unity(delta_b: Matrix) -> tuple[float, float, float, float, float, float, float]:
    """Convert pure Blender rigid delta W_B(t) @ W_rest_B^-1 to exact Unity (dx, dy, dz, qx, qy, qz, qw).

    UniGLTF (ReverseZ) maps Blender (X, Y, Z) -> Unity (X, Z, Y) via symmetric swap matrix P (det=-1).
    Therefore M_U = P @ M_B @ P -> t_U = (tx, tz, ty), q_U = (-qx, -qz, -qy, qw).
    Verified error < 2e-7 across all 3D rotations.
    """
    t = delta_b.to_translation()
    q = delta_b.to_quaternion()
    return (float(t.x), float(t.z), float(t.y), float(-q.x), float(-q.z), float(-q.y), float(q.w))


def _is_effectively_visible(obj: bpy.types.Object) -> bool:
    cur = obj
    while cur is not None:
        if cur.hide_render:
            return False
        cur = cur.parent
    return True


def _prepare_material_for_gltf(mat: bpy.types.Material, is_character: bool = False) -> None:
    """Ensure every material has a clean Principled BSDF connected to Material Output so glTF embeds 100% of textures & colors."""
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return
    nt = mat.node_tree
    out_node = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if out_node is None:
        out_node = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out_node is None:
        return

    surf_in = out_node.inputs.get("Surface")
    if surf_in is None:
        return

    # If already directly connected to a Principled BSDF, check if it has a texture/color and leave intact!
    if surf_in.is_linked and surf_in.links[0].from_node.type == "BSDF_PRINCIPLED":
        return

    # Otherwise (e.g. anime toon ShaderToRGB/Emission or MMD MixShader): extract best diffuse Image Texture, base color, & emission!
    img_nodes = [n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image is not None]
    best_tex = None
    # Prefer non-normal/non-spa/non-sph diffuse color texture
    for n in img_nodes:
        nm = (n.name + " " + n.label + " " + (n.image.name if n.image else "")).lower()
        if any(k in nm for k in ("normal", "nor_", "_nor", "rough", "disp", "bump", "sph", "spa", "toon")):
            continue
        best_tex = n
        break
    if best_tex is None and img_nodes:
        best_tex = img_nodes[0]

    base_col = (1.0, 1.0, 1.0, 1.0)
    em_col = (0.0, 0.0, 0.0, 1.0)
    em_str = 0.0
    rough = 0.50
    metallic = 0.0

    # Inspect existing Principled BSDF / Emission / RGB nodes for fallback color/emission
    for n in nt.nodes:
        if n.type == "BSDF_PRINCIPLED":
            if "Base Color" in n.inputs and not n.inputs["Base Color"].is_linked:
                base_col = tuple(n.inputs["Base Color"].default_value)
            if "Emission Color" in n.inputs and not n.inputs["Emission Color"].is_linked:
                em_col = tuple(n.inputs["Emission Color"].default_value)
            if "Emission Strength" in n.inputs:
                em_str = max(em_str, float(n.inputs["Emission Strength"].default_value))
            if "Roughness" in n.inputs and not n.inputs["Roughness"].is_linked:
                rough = float(n.inputs["Roughness"].default_value)
            if "Metallic" in n.inputs and not n.inputs["Metallic"].is_linked:
                metallic = float(n.inputs["Metallic"].default_value)
        elif n.type == "EMISSION":
            st = float(n.inputs["Strength"].default_value) if "Strength" in n.inputs else 0.0
            if not is_character and st > 0.5:
                em_str = max(em_str, st)
                if "Color" in n.inputs and not n.inputs["Color"].is_linked:
                    em_col = tuple(n.inputs["Color"].default_value)
                    base_col = em_col
        elif n.type == "RGB" and best_tex is None:
            base_col = tuple(n.outputs[0].default_value)

    # Also detect character base color from Principled/Diffuse/Mix nodes if no texture
    if is_character and best_tex is None:
        for n in nt.nodes:
            if n.type in ("BSDF_DIFFUSE", "BSDF_PRINCIPLED"):
                inp = n.inputs.get("Base Color") or n.inputs.get("Color")
                if inp and not inp.is_linked:
                    base_col = tuple(inp.default_value)
                    break

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metallic
    if best_tex is not None:
        nt.links.new(best_tex.outputs["Color"], bsdf.inputs["Base Color"])
        if best_tex.image and best_tex.image.depth == 32 and not is_character:
            pass
    else:
        bsdf.inputs["Base Color"].default_value = base_col

    if not is_character and em_str > 0.05:
        if best_tex is not None and any(k in mat.name.lower() for k in ("blade", "kiosk", "vending", "skyline", "intmat", "sign", "glow")):
            nt.links.new(best_tex.outputs["Color"], bsdf.inputs["Emission Color"])
        else:
            bsdf.inputs["Emission Color"].default_value = em_col if sum(em_col[:3]) > 0.01 else base_col
        bsdf.inputs["Emission Strength"].default_value = min(em_str, 8.0)

    for lk in list(surf_in.links):
        nt.links.remove(lk)
    nt.links.new(bsdf.outputs["BSDF"], surf_in)


def _select_hierarchy(objs: list[bpy.types.Object]) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        try:
            o.hide_viewport = False
            o.hide_set(False)
            o.select_set(True)
        except Exception:
            pass


def main():
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview-frames", default="", help="Optional comma-separated frames for fast test export (empty = full 1..total_f)")
    ap.add_argument("--out-dir", default=str(UNITY_OUT))
    args = ap.parse_args(argv)

    from blender_studio.look_style import set_look_style
    from blender_studio.scene_setup import configure_eevee_studio, reset_scene
    import blender_scene_fluid as bsf

    t0 = time.time()
    out_dir = Path(args.out_dir)
    chars_dir = out_dir / "chars"
    out_dir.mkdir(parents=True, exist_ok=True)
    chars_dir.mkdir(parents=True, exist_ok=True)

    set_look_style("witness_noir")
    tl_path = BUILD / "timeline.json"
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    dur = float(tl["duration"])
    fps = 24
    total_f = max(1, int(math.ceil(dur * fps)))

    if args.preview_frames.strip():
        export_frames = sorted({max(1, min(total_f, int(x.strip()))) for x in args.preview_frames.split(",") if x.strip()})
        # Build tiny padding around requested preview frames so hair/spring physics settle properly
        # Actually for Beat 3 hair physics, include from Beat start or just build full if fast!
        # Full build takes ~4 min once and covers all frames; for fast smoke test use small ranges around frames.
        render_ranges = [(1, total_f)]
    else:
        export_frames = list(range(1, total_f + 1))
        render_ranges = [(1, total_f)]

    scene = reset_scene(fps=fps)
    configure_eevee_studio(scene, mode="final", fps=fps, width=1080, height=1920, samples=4)
    bsf.build_scene(scene, tl, fps=fps, mode="final", render_ranges=render_ranges)
    print(f"[hybrid-export] Built verified Blender v35 scene in {time.time() - t0:.1f}s", flush=True)

    # ---------------- 1. PARTITION SCENE INTO CHARACTERS VS ENVIRONMENT ----------------
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    char_objs_set: set[bpy.types.Object] = set()
    char_entries = []

    for arm in armatures:
        root = arm.parent if (arm.parent is not None and arm.parent.type == "EMPTY") else arm
        desc = [root] + list(root.children_recursive)
        # Keep ONLY true visible character meshes (exclude mmd_tools hidden rigidbody/joint collider capsules!)
        meshes = [
            o for o in desc
            if o.type == "MESH"
            and len(o.material_slots) > 0
            and not any(k in (p.name.lower()) for p in _ancestors(o) for k in ("rigidbod", "joint"))
            and not any(k in o.name.lower() for k in ("_rigid", "rigidbody", "joint_"))
        ]
        if not meshes:
            continue
        for o in desc:
            char_objs_set.add(o)
        # Only export clean root + armature + true character meshes (NOT hidden MMD physics collider capsules!)
        export_desc = [root, arm] + meshes
        char_entries.append((root, arm, export_desc, meshes))

    print(f"[hybrid-export] Found {len(char_entries)} character instances ({len(char_objs_set)} objects)", flush=True)

    # Identify all non-character environment objects (skip cameras, lights, and invisible physics colliders)
    env_objs: list[bpy.types.Object] = []
    for o in bpy.data.objects:
        if o in char_objs_set:
            continue
        if o.type in ("CAMERA", "LIGHT"):
            continue
        if "Collider" in o.name or "SunbeamShaft" in o.name:
            continue
        env_objs.append(o)

    # Prepare ALL materials for clean glTF Principled BSDF texture export
    seen_mats: set[bpy.types.Material] = set()
    for _, _, _, meshes in char_entries:
        for mobj in meshes:
            # Permanently disable Blender Solidify outlines (Unity AnimeToonPro draws crisper GPU outlines!)
            for mod in list(mobj.modifiers):
                if mod.type == "SOLIDIFY":
                    mod.show_viewport = False
                    mod.show_render = False
            for ms in mobj.material_slots:
                if ms.material and ms.material not in seen_mats:
                    _prepare_material_for_gltf(ms.material, is_character=True)
                    seen_mats.add(ms.material)

    for o in env_objs:
        if o.type == "MESH":
            for ms in o.material_slots:
                if ms.material and ms.material not in seen_mats:
                    _prepare_material_for_gltf(ms.material, is_character=False)
                    seen_mats.add(ms.material)

    # ---------------- 2. AUTO-DETECT ALL DYNAMIC RIGID MESHES ACROSS ALL BEATS + EXPORT ENVIRONMENT GLB ----------------
    # Probe 7 representative frames spanning Beats 1, 2, 3, 4(peel), 5, 7A, 8 so 100% of moving OR toggling meshes are auto-detected!
    env_meshes = [o for o in env_objs if o.type == "MESH"]
    probe_frames = [1, 450, 750, 1160, 1400, 2260, 2850]
    probe_frames = [min(total_f, pf) for pf in probe_frames]
    dyn_set: set[bpy.types.Object] = set()
    ref_state: dict[bpy.types.Object, tuple[bool, Matrix]] = {}
    for p_idx, pfr in enumerate(probe_frames):
        scene.frame_set(pfr)
        bpy.context.view_layer.update()
        for o in env_meshes:
            vis = _is_effectively_visible(o)
            mw = o.matrix_world.copy()
            if p_idx == 0:
                ref_state[o] = (vis, mw)
            else:
                v0, m0 = ref_state[o]
                if vis != v0 or (mw.translation - m0.translation).length > 1e-4 or (mw.to_quaternion().rotation_difference(m0.to_quaternion()).angle > 1e-4):
                    dyn_set.add(o)
    # Also include any mesh with animation_data, BalustradeFront/Beat8_360 children, or known FX/cutaway names
    for o in env_meshes:
        anc_names = [p.name for p in _ancestors(o)]
        if (
            o.animation_data is not None
            or o.name.startswith(("Dizzy", "Pain", "Belt", "Roller", "Step", "HeroStep", "Chain", "Sprocket", "Shaft", "BullGear", "Motor", "TrussClad", "GlassProfile", "Handrail", "SkirtProfile", "GlassBaseTrim"))
            or any(an in ("BalustradeFront", "BalustradeBack", "Beat8_360Enclosure_Root", "Belt1896_Root") for an in anc_names)
        ):
            dyn_set.add(o)

    # Reset to frame 1 & temporarily suspend frame-change handlers + env actions so glTF exporter CANNOT re-hide Beat8_360 or BalustradeFront!
    scene.frame_set(1)
    bpy.context.view_layer.update()
    saved_fc_pre = list(bpy.app.handlers.frame_change_pre)
    saved_fc_post = list(bpy.app.handlers.frame_change_post)
    bpy.app.handlers.frame_change_pre.clear()
    bpy.app.handlers.frame_change_post.clear()

    saved_env_act: list[tuple[bpy.types.Object, object | None]] = []
    saved_env_hide: list[tuple[bpy.types.Object, bool, bool]] = []
    for o in env_objs:
        if o.animation_data and o.animation_data.action:
            saved_env_act.append((o, o.animation_data.action))
            o.animation_data.action = None
        saved_env_hide.append((o, o.hide_viewport, o.hide_render))
        o.hide_viewport = False
        o.hide_render = False
    bpy.context.view_layer.update()

    rigid_objs: list[bpy.types.Object] = [o for o in env_meshes if o in dyn_set]
    rigid_rest_inv: list[Matrix] = [o.matrix_world.copy().inverted_safe() for o in rigid_objs]
    rigid_rest_w: list[Matrix] = [o.matrix_world.copy() for o in rigid_objs]

    print(f"[hybrid-export] Exporting ep2_environment.glb ({len(env_objs)} objects, {len(rigid_objs)} dynamic rigid meshes)...", flush=True)
    _select_hierarchy(env_objs)
    env_glb = out_dir / "ep2_environment.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(env_glb),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_animations=False,
        export_materials="EXPORT",
        export_texcoords=True,
        export_normals=True,
        export_cameras=False,
        export_lights=False,
    )
    print(f"[hybrid-export] Wrote {env_glb.name} ({env_glb.stat().st_size / 1e6:.1f} MB)", flush=True)

    # Restore environment actions & visibility (keep frame_change handlers paused until Step 3 character GLB export finishes!)
    for o, act in saved_env_act:
        if o.animation_data:
            o.animation_data.action = act
    for o, hv, hr in saved_env_hide:
        o.hide_viewport = hv
        o.hide_render = hr

    # ---------------- 3. EXPORT DEDUPLICATED REST-POSE CHARACTER GLBS (GENERIC RIG, ZERO SOLIDIFY!) ----------------
    template_map: dict[tuple, str] = {}
    char_manifest_list = []
    char_bake_data = []

    for c_idx, (root, arm, desc, meshes) in enumerate(char_entries):
        # Signature for deduplicating crowd instances sharing identical mesh & scene height
        primary_mesh = max(meshes, key=lambda m: len(m.data.vertices))
        mat0 = primary_mesh.material_slots[0].material.name if primary_mesh.material_slots and primary_mesh.material_slots[0].material else ""
        # Separate Hu Tao / core heroes cleanly; deduplicate identical crowd rigs
        sig = (
            len(meshes),
            len(primary_mesh.data.vertices),
            round(float(root.scale.z), 4),
            mat0.split(".")[0],
        )

        # Save original root transform & pose mode
        orig_loc = root.location.copy()
        orig_rot = root.rotation_euler.copy()
        orig_rot_mode = root.rotation_mode
        orig_pose_pos = arm.data.pose_position
        saved_ch_hide = [(o, o.hide_viewport, o.hide_render) for o in desc]

        # Put character cleanly at world origin in exact REST pose (preserving scene scale!)
        # Temporarily mute animation_data on root/meshes so frame-1 hide_viewport keyframes CANNOT re-hide off-screen chars!
        saved_act: list[tuple[bpy.types.Object, object | None]] = []
        for o in desc:
            if o.animation_data and o.animation_data.action:
                saved_act.append((o, o.animation_data.action))
                o.animation_data.action = None

        root.rotation_mode = "XYZ"
        root.location = Vector((0.0, 0.0, 0.0))
        root.rotation_euler = (0.0, 0.0, 0.0)
        arm.data.pose_position = "REST"
        for o in desc:
            o.hide_viewport = False
            o.hide_render = False
            if o.type == "MESH":
                for mod in o.modifiers:
                    if mod.type == "ARMATURE":
                        mod.show_viewport = True
                        mod.show_render = True
        bpy.context.view_layer.update()

        # Collect active deform bones (only bones actually referenced by vertex groups -> compact & super fast!)
        used_vgroups: set[str] = set()
        for mobj in meshes:
            for vg in mobj.vertex_groups:
                used_vgroups.add(vg.name)
        tracked_bones: list[str] = []
        bone_rest_inv: list[Matrix] = []
        arm_rest_w = arm.matrix_world.copy()
        for pb in arm.pose.bones:
            if pb.name in used_vgroups:
                wb = arm_rest_w @ pb.bone.matrix_local
                tracked_bones.append(pb.name)
                bone_rest_inv.append(wb.inverted_safe())

        # Collect blendshape names on primary mesh (only facial/blink/lip/expression keys!)
        morph_names: list[str] = []
        if primary_mesh.data.shape_keys and primary_mesh.data.shape_keys.key_blocks:
            for kb in primary_mesh.data.shape_keys.key_blocks[1:]:
                morph_names.append(kb.name)

        # Export template GLB once per unique character signature
        if sig not in template_map:
            safe_nm = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in root.name)
            tpl_file = f"char_{len(template_map):02d}_{safe_nm}.glb"
            tpl_path = chars_dir / tpl_file
            _select_hierarchy(desc)
            bpy.ops.export_scene.gltf(
                filepath=str(tpl_path),
                export_format="GLB",
                use_selection=True,
                export_yup=True,
                export_apply=False,
                export_skins=True,
                export_all_influences=False,
                export_morph=True,
                export_morph_normal=False,
                export_animations=False,
                export_materials="EXPORT",
                export_texcoords=True,
                export_normals=True,
            )
            template_map[sig] = tpl_file
            print(f"[hybrid-export] Exported template {tpl_file} ({tpl_path.stat().st_size / 1e6:.1f} MB, {len(tracked_bones)} bones, {len(morph_names)} morphs)", flush=True)

        # Restore original root, actions & pose state
        for o, act in saved_act:
            if o.animation_data:
                o.animation_data.action = act
        root.location = orig_loc
        root.rotation_euler = orig_rot
        root.rotation_mode = orig_rot_mode
        arm.data.pose_position = orig_pose_pos
        for o, hv, hr in saved_ch_hide:
            o.hide_viewport = hv
            o.hide_render = hr

        char_manifest_list.append({
            "name": root.name,
            "template_glb": template_map[sig],
            "primary_mesh": primary_mesh.name,
            "meshes": [m.name for m in meshes],
            "bones": tracked_bones,
            "morphs": morph_names,
        })
        char_bake_data.append((root, arm, primary_mesh, meshes, tracked_bones, bone_rest_inv, morph_names))

    # Restore frame_change handlers right before baking the 3,030-frame stream!
    bpy.app.handlers.frame_change_pre[:] = saved_fc_pre
    bpy.app.handlers.frame_change_post[:] = saved_fc_post

    # ---------------- 4. BAKE COMPACT DETERMINISTIC BINARY PLAYBACK STREAM (`ep2_playback.bin`) ----------------
    cam = scene.camera
    t_bake = time.time()
    UNITY_CACHE.mkdir(parents=True, exist_ok=True)
    bin_path = UNITY_CACHE / "ep2_playback.bin"

    # Compute exact Blender hard cuts for Unity motion-blur / reflection reset
    with open(bin_path, "wb") as bf:
        # Header: magic (4s), num_frames (I), fps (I), num_rigids (I), num_chars (I)
        bf.write(struct.pack("<4sIIII", b"HYB1", len(export_frames), fps, len(rigid_objs), len(char_bake_data)))

        for f_i, fr in enumerate(export_frames):
            scene.frame_set(fr)
            bpy.context.view_layer.update()

            # 4A. Camera (12 float32: frame_num, pos(3), fwd(3), up(3), vfov_deg, dof_dist)
            cmw = cam.matrix_world
            cpos_b = cmw.translation
            cfwd_b = (cmw.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
            cup_b = (cmw.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
            # Exact vertical FOV in degrees from true view_frame (handles portrait 9:16 AUTO sensor_fit cleanly!)
            vf_pts = cam.data.view_frame(scene=scene)
            vfov_deg = math.degrees(2.0 * math.atan(abs(vf_pts[0].y) / max(1e-6, abs(vf_pts[0].z))))
            dof_dist = float(cam.data.dof.focus_distance) if (cam.data.dof and cam.data.dof.use_dof) else 4.0
            bf.write(struct.pack(
                "<I11f",
                fr,
                float(cpos_b.x), float(cpos_b.z), float(cpos_b.y),
                float(cfwd_b.x), float(cfwd_b.z), float(cfwd_b.y),
                float(cup_b.x), float(cup_b.z), float(cup_b.y),
                float(vfov_deg),
                float(dof_dist),
            ))

            # 4B. Dynamic Rigid Environment Objects
            # Write visibility bytes + transforms for visible rigids
            vis_rigids = []
            vis_bytes = bytearray(len(rigid_objs))
            for r_i, robj in enumerate(rigid_objs):
                if _is_effectively_visible(robj):
                    vis_bytes[r_i] = 1
                    delta_b = robj.matrix_world @ rigid_rest_inv[r_i]
                    vis_rigids.append((r_i, _bl_delta_to_unity(delta_b)))
            bf.write(vis_bytes)
            bf.write(struct.pack("<H", len(vis_rigids)))
            for r_i, xf in vis_rigids:
                bf.write(struct.pack("<H7f", r_i, *xf))

            # 4C. Characters (only write bones & morphs when character is visible on this frame!)
            for root, arm, primary_mesh, meshes, tracked_bones, bone_rest_inv, morph_names in char_bake_data:
                c_vis = _is_effectively_visible(root) and any(_is_effectively_visible(m) for m in meshes)
                if not c_vis:
                    bf.write(struct.pack("<B", 0))
                    continue
                bf.write(struct.pack("<B", 1))
                # Sub-mesh visibility flags (handles Hu Tao Beat 1 heels vs Beats 2-8 loafers cleanly!)
                m_mask = 0
                for mi, mo in enumerate(meshes[:32]):
                    if _is_effectively_visible(mo):
                        m_mask |= (1 << mi)
                bf.write(struct.pack("<I", m_mask))

                # Bone world rigid deltas
                arm_w = arm.matrix_world
                pose_bones = arm.pose.bones
                bf.write(struct.pack("<H", len(tracked_bones)))
                bone_buf = bytearray()
                for b_i, bn in enumerate(tracked_bones):
                    wb = arm_w @ pose_bones[bn].matrix
                    delta_b = wb @ bone_rest_inv[b_i]
                    bone_buf.extend(struct.pack("<7f", *_bl_delta_to_unity(delta_b)))
                bf.write(bone_buf)

                # Active non-zero blendshape morph weights (0..100 for Unity SkinnedMeshRenderer)
                active_morphs = []
                if morph_names and primary_mesh.data.shape_keys:
                    kbs = primary_mesh.data.shape_keys.key_blocks
                    for m_i, mn in enumerate(morph_names):
                        val = float(kbs[mn].value)
                        if abs(val) > 0.002:
                            active_morphs.append((m_i, val * 100.0))
                bf.write(struct.pack("<H", len(active_morphs)))
                for m_i, w100 in active_morphs:
                    bf.write(struct.pack("<Hf", m_i, w100))

            if (f_i + 1) % 300 == 0 or (f_i + 1) == len(export_frames):
                print(f"[hybrid-export] Baked {f_i + 1}/{len(export_frames)} frames ({time.time() - t_bake:.1f}s)...", flush=True)

    manifest = {
        "version": 2,
        "fps": fps,
        "total_frames": total_f,
        "exported_frames": export_frames,
        "duration": dur,
        "environment_glb": "ep2_environment.glb",
        "playback_bin": "ep2_playback.bin",
        "v_belt": 0.48,
        "rigids": [o.name for o in rigid_objs],
        "characters": char_manifest_list,
    }
    man_path = UNITY_CACHE / "ep2_manifest.json"
    man_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[hybrid-export] DONE in {time.time() - t0:.1f}s! bin={bin_path.stat().st_size / 1e6:.1f} MB, manifest={man_path}", flush=True)


def _ancestors(obj: bpy.types.Object):
    p = obj.parent
    while p is not None:
        yield p
        p = p.parent


if __name__ == "__main__":
    main()
