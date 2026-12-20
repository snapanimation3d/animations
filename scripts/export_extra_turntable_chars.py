"""Export non-Ep2 PMX characters & alternate skins to clean Principled-BSDF GLBs for 360-degree Unity turntables."""
from __future__ import annotations

import sys
from pathlib import Path

import bpy

ROOT = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim")
CHARS_ROOT = ROOT / "assets/characters"
OUT_DIR = Path(r"C:\Users\MainUser\.gemini\antigravity\scratch\unity-anime-studio\Assets\StudioAssets\turntables\extra_chars")

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from export_ep2_to_unity_hybrid import _prepare_material_for_gltf


def find_largest_pmx(folder: Path, exclude_substr: tuple[str, ...] = ("武器", "枪", "剑", "扇", "disc", "滑板", "驾驶舱")) -> Path | None:
    cands = []
    for p in folder.glob("*.pmx"):
        nl = p.name.lower()
        if any(ex in nl for ex in exclude_substr):
            continue
        cands.append(p)
    if not cands:
        cands = list(folder.glob("*.pmx"))
    return max(cands, key=lambda p: p.stat().st_size) if cands else None


def collect_targets() -> list[tuple[str, Path]]:
    targets: list[tuple[str, Path]] = []
    direct = [
        ("extra_fugue", CHARS_ROOT / "fugue"),
        ("extra_tingyun", CHARS_ROOT / "tingyun"),
        ("extra_topaz", CHARS_ROOT / "topaz"),
        ("extra_yidhari", CHARS_ROOT / "yidhari"),
        ("extra_himeko_youth", CHARS_ROOT / "himeko/Himeko_youth"),
        ("extra_miyabi_skin", CHARS_ROOT / "miyabi/Miyabi_skin"),
        ("extra_sweety_alter", CHARS_ROOT / "sweety/Sweety_alter"),
    ]
    for name, folder in direct:
        if folder.exists():
            pmx = find_largest_pmx(folder)
            if pmx:
                targets.append((name, pmx))

    # Alternate Furina (荒 / Ousia) and Lucia
    furina_alt = CHARS_ROOT / "furina/【芙宁娜_荒】.pmx"
    if furina_alt.exists():
        targets.append(("extra_furina_ousia", furina_alt))
    lucia_main = CHARS_ROOT / "lucia/卢西娅.pmx"
    if lucia_main.exists():
        targets.append(("extra_lucia", lucia_main))
    lucia_alt = CHARS_ROOT / "lucia/Lucia.pmx"
    if lucia_alt.exists():
        targets.append(("extra_lucia_alt", lucia_alt))

    return targets


def export_one(name: str, pmx_path: Path) -> None:
    # Remove previous objects without calling read_factory_settings (which unloads mmd_tools!)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for me in list(bpy.data.meshes):
        if me.users == 0:
            bpy.data.meshes.remove(me)
    for mat in list(bpy.data.materials):
        if mat.users == 0:
            bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_glb = OUT_DIR / f"{name}.glb"

    print(f"[turntable-export] Importing {name} <- {pmx_path}", flush=True)
    bpy.ops.mmd_tools.import_model(
        filepath=str(pmx_path),
        scale=0.08,
        clean_model=False,
        remove_doubles=False,
        fix_bone_order=True,
        fix_ik_links=True,
        rename_bones=True,
        use_mipmap=True,
        log_level="WARNING",
    )

    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None:
        print(f"[turntable-export] SKIP {name}: no armature", flush=True)
        return
    root = arm.parent or arm
    meshes = [
        o for o in root.children_recursive
        if o.type == "MESH"
        and len(o.material_slots) > 0
        and not any(k in o.name.lower() for k in ("_rigid", "rigidbody", "joint_"))
    ]
    if not meshes:
        print(f"[turntable-export] SKIP {name}: no meshes", flush=True)
        return

    seen_mats = set()
    for m in meshes:
        for mod in list(m.modifiers):
            if mod.type == "SOLIDIFY":
                mod.show_viewport = False
                mod.show_render = False
        for ms in m.material_slots:
            if ms.material and ms.material not in seen_mats:
                _prepare_material_for_gltf(ms.material, is_character=True)
                seen_mats.add(ms.material)

    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()

    bpy.ops.object.select_all(action="DESELECT")
    for o in [root, arm] + meshes:
        o.hide_viewport = False
        o.hide_render = False
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm

    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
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
    print(f"[turntable-export] Exported {out_glb.name} ({out_glb.stat().st_size / 1e6:.1f} MB)", flush=True)


def main() -> None:
    targets = collect_targets()
    if "--single" in sys.argv:
        idx = sys.argv.index("--single")
        wanted = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
        targets = [(n, p) for n, p in targets if n == wanted]
    print(f"[turntable-export] Found {len(targets)} extra character GLBs to export.", flush=True)
    for name, pmx_path in targets:
        try:
            export_one(name, pmx_path)
        except Exception as exc:
            print(f"[turntable-export] ERROR exporting {name}: {exc}", flush=True)


if __name__ == "__main__":
    main()
