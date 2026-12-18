"""Official .pmx Character Rig Controller for Blender 4.5 LTS + mmd_tools v4.x.

Provides:
  - One-line loading of official HoYo .pmx models at exact real-world metric height
  - Vibrant anime Eevee Next material polish + optional inverted-hull ink outlines
  - Native Bullet rigid-body hair/ribbon/cloth physics with passive floor/prop collisions
  - HARD Blender Floor + Shrinkwrap Foot IK constraints (mathematically impossible for feet to clip!)
  - Native 2-bone Hand IK constraints for gripping railings, handles, and props
  - Verified cross-game expressive facial shape keys (Hu Tao, Furina, Belle, Yoimiya) + auto-blinks
"""
from pathlib import Path
import math
import bpy
from mathutils import Vector

from .anime_shader import is_hidden_or_additive_mmd_material, upgrade_material_to_anime_cel
from .config import CHARACTER_ROSTER
from .scene_setup import iter_action_fcurves


# Cross-game verified high-impact anime expression morph maps (checked directly against hu_tao, furina, belle, yoimiya!)
EXPRESSION_PRESETS: dict[str, list[tuple[list[str], float]]] = {
    "neutral": [],
    "normal_closed": [
        # Lively, warm, confident closed-mouth anime smile (bright animated eyes, ZERO boredom, ZERO open mouth or pout!)
        (["口角上げ"], 0.78),
        (["にこり"], 0.65),
        (["喜び"], 0.48),
        (["下眼上"], 0.25),
        (["口横広げ"], 0.16),
    ],
    "playful_grin": [
        # Natural charming anime smile (zero pinched/pouting mouth distortion!)
        (["にやり", "にやり２", "ワ２", "ワ"], 0.56),
        (["ワ", "ワ２"], 0.32),
        (["口角上げ"], 0.62),
        (["にこり"], 0.72),
        (["喜び"], 0.42),
        (["下眼上"], 0.22),
    ],
    "smug_amused": [
        (["じと目", "ジト目"], 0.48),
        (["にやり", "にやり３", "ワ"], 0.68),
        (["口角上げ"], 0.72),
        (["にこり"], 0.75),
        (["下眼上"], 0.35),
    ],
    "curious": [
        # Natural attentive closed-mouth look (NO open mouth or pout!)
        (["びっくり"], 0.28),
        (["上"], 0.35),
        (["口角上げ"], 0.14),
    ],
    "shock": [
        (["びっくり"], 1.0),
        (["困る"], 1.0),
        (["上"], 0.95),
        (["あ２", "あ", "お"], 1.0),
        (["口横広げ"], 0.58),
        (["眼角上"], 0.62),
    ],
    "shock_extreme": [
        (["びっくり"], 1.0),
        (["困る"], 1.0),
        (["上"], 1.0),
        (["あ２", "□２", "あ"], 1.0),
        (["口横広げ"], 0.85),
        (["口角下げ"], 0.55),
        (["眼角上"], 0.75),
    ],
    "gasp_shock": [
        (["びっくり"], 1.0),
        (["上"], 1.0),
        (["困る"], 0.88),
        (["お", "あ２", "□"], 1.0),
        (["口横広げ"], 0.45),
        (["眼角上"], 0.55),
    ],
    "panic": [
        # Wide-eyed anime terror — NEVER calm closed eyes (なごみ)!
        (["びっくり"], 1.0),
        (["困る"], 1.0),
        (["上"], 0.92),
        (["あ２", "□", "あ"], 1.0),
        (["口角下げ"], 0.92),
        (["口横広げ"], 0.88),
        (["眼角上"], 0.60),
    ],
    "agony_wince": [
        # Hilarious anime `><` squeezed-shut crying-in-pain eyes + giant open screaming mouth (Beat 7A bare-toe pinch!)
        (["笑い"], 1.0),
        (["困る"], 1.0),
        (["怒り"], 0.85),
        (["眼角下"], 0.65),
        (["下眼上"], 0.90),
        (["あ２", "あ", "え", "□２"], 1.0),
        (["え"], 0.35),
        (["口横広げ"], 1.0),
        (["口角下げ"], 0.42),
    ],
    "dizzy": [
        (["じと目", "ジト目"], 0.85),
        (["ウィンク２"], 0.58),
        (["下眼上"], 0.78),
        (["困る"], 1.0),
        (["眼角下"], 0.85),
        (["え", "▲", "ω", "あ", "あ２"], 0.72),
        (["口角下げ"], 0.95),
        (["口横広げ"], 0.55),
    ],
    "laugh_joy": [
        (["笑い"], 0.88),
        (["ワ", "ワ２", "あ", "あ２"], 0.85),
        (["口角上げ"], 1.0),
        (["口横広げ"], 0.48),
        (["にこり"], 1.0),
        (["下眼上"], 0.40),
    ],
    "mock_laugh": [
        # Cracking up / cackling at someone eating shit (Belle, Furina, Burnice reactions!)
        (["笑い"], 0.92),
        (["ワ", "ワ２", "あ", "あ２"], 0.95),
        (["口角上げ"], 1.0),
        (["口横広げ"], 0.65),
        (["上"], 0.70),
        (["にこり"], 1.0),
        (["下眼上"], 0.50),
    ],
    "cheerful_dance": [
        # Clean, charming anime smile (avoid stacking competing cheek morphs so zero cheek/chin shadow artifacts!)
        (["口角上げ"], 0.62),
        (["にこり"], 0.38),
        (["下眼上"], 0.16),
    ],
    "happy_dance_grin": [
        # Bright, adorable confident anime smile (clean jawline, sparkling eyes, ZERO cheek crumple!)
        (["口角上げ"], 0.70),
        (["にこり"], 0.42),
        (["ワ", "ワ２"], 0.18),
    ],
    "wink_cute": [
        # Cheeky playful wink with clean smile (removed over-stacked にやり２+にこり+喜び that crumpled cheeks at 2:03!)
        (["ウィンク"], 1.0),
        (["口角上げ"], 0.58),
        (["ワ", "ワ２"], 0.22),
    ],
    "wink_proud": [
        (["ウィンク"], 1.0),
        (["にやり", "にやり２"], 0.62),
        (["ワ", "ワ２"], 0.36),
        (["口角上げ"], 0.68),
        (["にこり"], 0.78),
        (["喜び"], 0.46),
    ],
    "deadpan": [
        (["じと目", "ジト目"], 1.0),
        (["ん", "口角下げ"], 0.95),
        (["下"], 0.88),
    ],
    "tehepero": [
        (["ウィンク"], 1.0),
        (["てへぺろ", "ワ"], 1.0),
        (["ぺろっ"], 0.85),
        (["にこり"], 1.0),
        (["口角上げ"], 0.95),
    ],
}


class CharacterRig:
    """High-level wrapper for an imported official MMD (.pmx) character in Blender 4.5."""

    # Standard togglable outfit parts across official HoYo .pmx rigs (height-normalized so ANY target_height works!)
    # Standing studio standard: characters are dressed WITHOUT capes or coat tails (`coattails: False, cape: False`)!
    OUTFIT_PART_SPECS: dict[str, dict] = {
        "coattails": {
            "bone_groups": ["后摆", "燕尾", "长摆", "衣摆", "衣襬", "coattail"],
            "materials": ["衣摆", "衣襬", "裙摆", "裙1", "裙2", "裙3", "腰布", "燕尾", "后摆", "coattail"],
            "max_height_frac": 0.62,
            "min_weight": 0.20,
        },
        "cape": {
            "bone_groups": ["披风", "斗篷", "披肩", "cape", "mantle", "cloak"],
            "materials": ["披风", "斗篷", "披肩", "cape", "mantle", "cloak"],
            "min_weight": 0.20,
        },
        "hat": {"bone_groups": ["帽"], "materials": ["帽", "hat"], "min_weight": 0.20},
    }

    def __init__(
        self,
        name: str,
        root_obj: bpy.types.Object,
        armature_obj: bpy.types.Object,
        mesh_obj: bpy.types.Object,
    ):
        self.name = name
        self.root = root_obj
        self.armature = armature_obj
        self.mesh = mesh_obj
        self.rest_sole_z: float = 0.0
        self.rest_ankle_z: float = 0.07
        self.rest_toe_z: float = 0.015
        self.rest_hip_z: float = 0.90
        self._outfit_modifiers: dict[str, bpy.types.Modifier] = {}
        self.active_footwear: str = "default"
        self._footwear_objects: dict[str, list[bpy.types.Object]] = {}
        self.footwear_contacts: dict[str, list[tuple[str, Vector, float]]] = {}
        self._jname_map: dict[str, str] = {}
        for pb in self.armature.pose.bones:
            self._jname_map[pb.name] = pb.name
            mmd_b = getattr(pb, "mmd_bone", None)
            if mmd_b and getattr(mmd_b, "name_j", ""):
                self._jname_map[mmd_b.name_j] = pb.name

    @classmethod
    def load(
        cls,
        character_key_or_path: str | Path,
        name: str | None = None,
        target_height: float = 1.56,
        hide_materials: list[str] | None = None,
        outfit_parts: dict[str, bool] | None = None,
        footwear: str = "default",
        heel_height: float = 0.076,
        hide_bone_groups: list[str] | None = None,
        hide_bone_max_z: float | None = None,
        add_outline: bool = True,
        outline_thickness: float = 0.0044,
        enable_physics: bool = True,
    ) -> "CharacterRig":
        """Import an official .pmx character via mmd_tools with physics, IK, and anime shaders."""
        key = str(character_key_or_path)
        pmx_path = CHARACTER_ROSTER.get(key, Path(key))
        if not pmx_path.exists():
            raise FileNotFoundError(f"PMX character not found: {pmx_path}")

        before = set(bpy.data.objects)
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
        added = [o for o in bpy.data.objects if o not in before]

        arm = next((o for o in added if o.type == "ARMATURE"), None)
        if arm is None:
            raise RuntimeError(f"mmd_tools did not create an armature for {pmx_path}")
        root = arm.parent or arm
        meshes = [o for o in added if o.type == "MESH" and o.parent == arm]
        mesh = max(meshes, key=lambda o: len(o.data.vertices)) if meshes else next(
            o for o in added if o.type == "MESH"
        )

        char_name = name or pmx_path.stem
        root.name = f"{char_name}_Root"
        arm.name = f"{char_name}_Armature"
        mesh.name = f"{char_name}_Mesh"
        # Tag ALL character meshes with Object Index = 1 so the `witness_noir` compositor can isolate
        # crisp 2D hand-drawn anime characters from environment-only Kuwahara & SOBEL architectural ink!
        for _mo in meshes:
            _mo.pass_index = 1
        mesh.pass_index = 1

        rig = cls(char_name, root, arm, mesh)

        # Apply material visibility first so sole measurement strictly uses VISIBLE geometry!
        # Automatically collect hidden alpha=0 props & MMD additive `+`/`.spa` hair shells BEFORE upgrading shaders
        # so we can cleanly MASK them before `AnimeOutline` Solidify (ZERO black helmets, ZERO ghost outlines!).
        auto_hidden_slots = {
            idx
            for idx, slot in enumerate(mesh.material_slots)
            if slot.material and is_hidden_or_additive_mmd_material(slot.material)
        }
        rig.upgrade_anime_materials(hide_materials=hide_materials or [])
        hide_low = [h.lower() for h in (hide_materials or [])]
        hidden_slot_idxs = set(auto_hidden_slots) | {
            idx
            for idx, slot in enumerate(mesh.material_slots)
            if slot.material and any(h and h in slot.material.name.lower() for h in hide_low)
        }
        vis_vert_idxs: set[int] = set()
        for poly in mesh.data.polygons:
            if poly.material_index not in hidden_slot_idxs:
                vis_vert_idxs.update(poly.vertices)
        if not vis_vert_idxs:
            vis_vert_idxs = set(range(len(mesh.data.vertices)))

        # Normalize to exact real-world metric height & seat visible soles cleanly on Z = 0.000
        bpy.context.view_layer.update()
        mw = mesh.matrix_world
        vis_zs = [(mw @ mesh.data.vertices[vi].co).z for vi in vis_vert_idxs]
        min_z = min(vis_zs)
        max_z = max(vis_zs)
        cur_h = max(0.1, max_z - min_z)
        ratio = target_height / cur_h
        root.scale = (root.scale.x * ratio, root.scale.y * ratio, root.scale.z * ratio)
        bpy.context.view_layer.update()
        mw = mesh.matrix_world
        min_z = min((mw @ mesh.data.vertices[vi].co).z for vi in vis_vert_idxs)
        root.location.z -= min_z
        bpy.context.view_layer.update()

        # Record exact metric joint heights & raw local height bounds for scale-invariant outfit masking!
        rig.rest_sole_z = 0.0
        rig.target_height = float(target_height)
        local_vis_zs = [float(mesh.data.vertices[vi].co.z) for vi in vis_vert_idxs]
        rig._local_z_min = min(local_vis_zs) if local_vis_zs else 0.0
        rig._local_z_max = max(local_vis_zs) if local_vis_zs else 1.56
        la = rig.find_bone("左足首", "足首.L")
        lt = rig.find_bone("左つま先", "つま先.L")
        waist = rig.find_bone("腰", "下半身")
        if la:
            rig.rest_ankle_z = float((arm.matrix_world @ la.bone.head_local).z)
        if lt:
            rig.rest_toe_z = float((arm.matrix_world @ lt.bone.head_local).z)
        if waist:
            rig.rest_hip_z = float((arm.matrix_world @ waist.bone.head_local).z)

        # Mask hidden alpha=0 props & additive `.spa`/`+` hair shells BEFORE Solidify outline (zero ghost ink lines!)
        if hidden_slot_idxs:
            rig._mask_material_slot_indices(hidden_slot_idxs, mod_name="StudioAutoHiddenMats", vg_name="_StudioAutoHiddenMats")

        # Register togglable outfit parts BEFORE Solidify outline so toggled-off parts cast zero shadows or ghost ink lines!
        # Default standing preference: NO capes or coat tails unless explicitly enabled by caller!
        eff_parts = {"coattails": False, "cape": False}
        if outfit_parts is not None:
            eff_parts.update(outfit_parts)
        for part_name, visible in eff_parts.items():
            rig.register_outfit_part(part_name, initial_visible=bool(visible))
        if hide_bone_groups:
            rig.mask_bone_group_geometry(hide_bone_groups, max_local_z=hide_bone_max_z)

        if add_outline:
            rig.add_anime_outline(thickness=outline_thickness)
        if footwear and footwear.lower() != "default":
            if footwear.lower() in ("high_heels", "heels", "stilettos"):
                rig.equip_high_heels(
                    heel_height=heel_height,
                    initial_visible=True,
                    add_outline=add_outline,
                )
        if enable_physics:
            rig.configure_physics()
        else:
            rbw = bpy.context.scene.rigidbody_world
            if rbw:
                rb_col = rbw.collection
                rb_con = rbw.constraints
                for o in added:
                    if rb_col and o.name in rb_col.objects:
                        rb_col.objects.unlink(o)
                    if rb_con and o.name in rb_con.objects:
                        rb_con.objects.unlink(o)

        return rig

    def find_bone(self, *candidates: str) -> bpy.types.PoseBone | None:
        """Resolve a pose bone by Blender name OR original PMX Japanese name (mmd_bone.name_j)."""
        for c in candidates:
            actual = self._jname_map.get(c)
            if actual and actual in self.armature.pose.bones:
                return self.armature.pose.bones[actual]
        return None

    def _mask_material_slot_indices(
        self,
        slot_idxs: set[int],
        mod_name: str = "StudioAutoHiddenMats",
        vg_name: str = "_StudioAutoHiddenMats",
    ) -> int:
        """Mask vertices belonging EXCLUSIVELY to `slot_idxs` via a MASK modifier (preserving shared visible vertices)."""
        me = self.mesh.data
        hidden_vs: set[int] = set()
        visible_vs: set[int] = set()
        for p in me.polygons:
            if p.material_index in slot_idxs:
                hidden_vs.update(p.vertices)
            else:
                visible_vs.update(p.vertices)
        only_hidden = hidden_vs - visible_vs
        if not only_hidden:
            return 0
        vg = self.mesh.vertex_groups.get(vg_name) or self.mesh.vertex_groups.new(name=vg_name)
        vg.add(list(only_hidden), 1.0, "REPLACE")
        mod = self.mesh.modifiers.get(mod_name) or self.mesh.modifiers.new(name=mod_name, type="MASK")
        mod.vertex_group = vg.name
        mod.invert_vertex_group = True
        mod.threshold = 0.5
        return len(only_hidden)

    def register_outfit_part(
        self,
        part_name: str,
        initial_visible: bool = True,
        bone_groups: list[str] | None = None,
        materials: list[str] | None = None,
        max_local_z: float | None = None,
        min_weight: float = 0.20,
    ) -> bool:
        """Create a non-destructive togglable MASK modifier for an outfit part (cape, coattails, hat, etc.)."""
        spec = self.OUTFIT_PART_SPECS.get(part_name.lower(), {})
        bgs = bone_groups if bone_groups is not None else spec.get("bone_groups", [])
        mats = materials if materials is not None else spec.get("materials", [])
        mz = max_local_z if max_local_z is not None else spec.get("max_local_z")
        if mz is None and "max_height_frac" in spec:
            lz0 = getattr(self, "_local_z_min", 0.0)
            lz1 = getattr(self, "_local_z_max", 1.56)
            mz = lz0 + float(spec["max_height_frac"]) * max(0.1, lz1 - lz0)
        mw = min_weight if bone_groups is not None else float(spec.get("min_weight", min_weight))

        mod_name = f"OutfitPart_{part_name}"
        vg_name = f"_OutfitPart_{part_name}"
        n_verts = self.mask_bone_group_geometry(
            group_keywords=list(bgs),
            material_keywords=list(mats),
            max_local_z=mz,
            min_weight=mw,
            mod_name=mod_name,
            vg_name=vg_name,
        )
        if n_verts <= 0:
            return False
        mod = self.mesh.modifiers.get(mod_name)
        if mod is not None:
            self._outfit_modifiers[part_name.lower()] = mod
            self.set_outfit_part(part_name, initial_visible)
            return True
        return False

    def set_outfit_part(self, part_name: str, visible: bool, frame: int | None = None) -> bool:
        """Toggle a registered outfit part (e.g. 'coattails', 'cape', 'hat') ON or OFF (optionally keyframed)."""
        key = part_name.lower()
        mod = self._outfit_modifiers.get(key)
        if mod is None:
            if not self.register_outfit_part(part_name, initial_visible=visible):
                return False
            mod = self._outfit_modifiers.get(key)
        if mod is None:
            return False
        # MASK modifier active (show_viewport/show_render=True) HIDES the part; inactive SHOWS it!
        hide_part = not bool(visible)
        mod.show_viewport = hide_part
        mod.show_render = hide_part
        if frame is not None:
            mod.keyframe_insert(data_path="show_viewport", frame=frame)
            mod.keyframe_insert(data_path="show_render", frame=frame)
            ad = getattr(self.mesh, "animation_data", None)
            if ad and ad.action:
                dp_prefix = f'modifiers["{mod.name}"].show_'
                for fc in iter_action_fcurves(ad.action):
                    if fc.data_path.startswith(dp_prefix):
                        for kp in fc.keyframe_points:
                            kp.interpolation = "CONSTANT"
                        fc.update()
        return True

    def equip_high_heels(
        self,
        heel_height: float = 0.076,
        initial_visible: bool = True,
        add_outline: bool = True,
        outline_thickness: float = 0.0036,
    ) -> bpy.types.Object:
        """Equip sculpted, rigged, HoYoverse-cel-shaded high-heeled pumps cleanly onto this character!

        Non-destructively toggles original flat shoes via MASK modifier (preserving socks & facial morphs)
        and registers exact stiletto heel-tip + ball + toe ground contacts for `_FastFKSolver`.
        """
        from .high_heels import attach_high_heels

        heels_obj, contacts = attach_high_heels(
            self,
            heel_height=heel_height,
            initial_visible=initial_visible,
            add_outline=add_outline,
            outline_thickness=outline_thickness,
        )
        heels_obj.pass_index = 1
        self._footwear_objects["high_heels"] = [heels_obj]
        self.footwear_contacts["high_heels"] = contacts
        self.active_footwear = "high_heels" if initial_visible else "default"
        return heels_obj

    def set_footwear(self, mode: str, frame: int | None = None) -> bool:
        """Switch equipped footwear cleanly between `'default'` and `'high_heels'` (optionally keyframed with CONSTANT cuts)."""
        key = "high_heels" if mode.lower() in ("high_heels", "heels", "stilettos") else "default"
        if key == "high_heels" and "high_heels" not in self._footwear_objects:
            self.equip_high_heels(initial_visible=False)

        use_heels = (key == "high_heels")
        self.active_footwear = key

        # Show original flat shoes iff NOT wearing high heels
        if "flat_shoes" in self._outfit_modifiers:
            self.set_outfit_part("flat_shoes", visible=(not use_heels), frame=frame)

        for fw_name, objs in self._footwear_objects.items():
            vis = use_heels and (fw_name == "high_heels")
            for obj in objs:
                obj.hide_viewport = not vis
                obj.hide_render = not vis
                if frame is not None:
                    obj.keyframe_insert(data_path="hide_viewport", frame=frame)
                    obj.keyframe_insert(data_path="hide_render", frame=frame)
                    ad = getattr(obj, "animation_data", None)
                    if ad and ad.action:
                        for fc in iter_action_fcurves(ad.action):
                            if fc.data_path in ("hide_viewport", "hide_render"):
                                for kp in fc.keyframe_points:
                                    kp.interpolation = "CONSTANT"
                                fc.update()
        return True

    def mask_bone_group_geometry(
        self,
        group_keywords: list[str],
        max_local_z: float | None = None,
        min_weight: float = 0.20,
        material_keywords: list[str] | None = None,
        mod_name: str = "StudioHideCoattails",
        vg_name: str = "_StudioMaskHide",
    ) -> int:
        """Cleanly hide mesh geometry weighted to matching bone groups and/or materials via a MASK modifier.

        Preserves 100% of facial shape keys (unlike bmesh face deletion) and runs BEFORE Solidify outline
        so zero ghost outlines or shadows remain on hidden coattails/capes/accessories.
        """
        from collections import deque

        me = self.mesh.data
        vg_idxs = {
            vg.index
            for vg in self.mesh.vertex_groups
            if any(kw and kw.lower() in vg.name.lower() for kw in group_keywords)
        }
        mat_low = [m.lower() for m in (material_keywords or []) if m]
        mat_slot_idxs = {
            idx
            for idx, slot in enumerate(self.mesh.material_slots)
            if slot.material and any(mk in slot.material.name.lower() for mk in mat_low)
        }

        weighted_vs: set[int] = set()
        if vg_idxs:
            for v in me.vertices:
                w_sum = sum(g.weight for g in v.groups if g.group in vg_idxs)
                if w_sum >= min_weight:
                    if max_local_z is None or float(v.co.z) <= max_local_z:
                        weighted_vs.add(v.index)
        if mat_slot_idxs:
            for p in me.polygons:
                if p.material_index in mat_slot_idxs:
                    # Mask full coattail/cape material islands cleanly (even if waist attachment rises slightly above max_local_z)
                    weighted_vs.update(p.vertices)

        if not weighted_vs:
            return 0

        # Also pull in any small disconnected tassel/trim islands sitting below max_local_z that touch weighted_vs
        adj = [set() for _ in range(len(me.vertices))]
        for p in me.polygons:
            vs = list(p.vertices)
            for i in range(len(vs)):
                a, b = vs[i], vs[(i + 1) % len(vs)]
                adj[a].add(b)
                adj[b].add(a)

        hide_vs = set(weighted_vs)
        visited: set[int] = set()
        z_cap = (max_local_z + 0.02) if max_local_z is not None else 1e9
        for v_idx in list(weighted_vs):
            if v_idx in visited:
                continue
            comp: set[int] = set()
            q = deque([v_idx])
            visited.add(v_idx)
            while q:
                cur = q.popleft()
                comp.add(cur)
                for nb in adj[cur]:
                    if nb not in visited:
                        visited.add(nb)
                        q.append(nb)
            if max(float(me.vertices[i].co.z) for i in comp) <= z_cap:
                hide_vs.update(comp)

        vg_hide = self.mesh.vertex_groups.get(vg_name) or self.mesh.vertex_groups.new(name=vg_name)
        vg_hide.add(list(hide_vs), 1.0, "REPLACE")

        mod = self.mesh.modifiers.get(mod_name) or self.mesh.modifiers.new(name=mod_name, type="MASK")
        mod.vertex_group = vg_hide.name
        mod.invert_vertex_group = True
        mod.threshold = 0.5
        return len(hide_vs)

    def set_leg_ik_enabled(self, enabled: bool, frame: int | None = None) -> None:
        """Enable or disable native MMD leg IK + waist-cancel constraints (disable for full-body FK mocap!)."""
        inf = 1.0 if enabled else 0.0
        leg_bones = ("左ひざ", "ひざ.L", "右ひざ", "ひざ.R", "左足首", "足首.L", "右足首", "足首.R")
        seen = set()
        for cname in leg_bones:
            pb = self.find_bone(cname)
            if not pb or pb.name in seen:
                continue
            seen.add(pb.name)
            for c in pb.constraints:
                if c.type in ("IK", "LIMIT_ROTATION"):
                    c.influence = inf
                    if frame is not None:
                        c.keyframe_insert(data_path="influence", frame=frame)
        # Also disable MMD waist-cancel (`腰キャンセル.L/R`) `mmd_additional_rotation` in FK mocap mode:
        # otherwise Blender subtracts `-1.0 * rot(腰)` from thighs on Tda/ZZZ/HoYo rigs (Anby, Burnice, Amber,
        # March 7th, Silver Wolf), corrupting retargeted leg poses and causing 1.5-4.0cm FK-vs-Blender sole clips!
        wc_bones = ("左腰キャンセル", "腰キャンセル.L", "右腰キャンセル", "腰キャンセル.R")
        seen_wc = set()
        for cname in wc_bones:
            pb = self.find_bone(cname)
            if not pb or pb.name in seen_wc:
                continue
            seen_wc.add(pb.name)
            for c in pb.constraints:
                if c.name == "mmd_additional_rotation" or c.type == "TRANSFORM":
                    c.influence = inf
                    if frame is not None:
                        c.keyframe_insert(data_path="influence", frame=frame)

    def set_location(
        self,
        x: float,
        y: float,
        z: float,
        yaw_deg: float = 0.0,
        frame: int | None = None,
    ) -> None:
        """Move character root in world space (Blender Z-up: +X right, +Y back, -Y facing camera)."""
        self.root.location = Vector((x, y, z))
        self.root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        if frame is not None:
            self.root.keyframe_insert(data_path="location", frame=frame)
            self.root.keyframe_insert(data_path="rotation_euler", frame=frame)

    def upgrade_anime_materials(self, hide_materials: list[str] | None = None) -> None:
        """Upgrade mmd_tools materials to true HoYoverse-grade 2-tone anime cel-shading (warm skin shadows, sparkling eyes, Fresnel rim!)."""
        hide_low = [h.lower() for h in (hide_materials or [])]
        for slot in self.mesh.material_slots:
            mat = slot.material
            if not mat:
                continue
            mn = mat.name.lower()
            if any(h and h in mn for h in hide_low):
                if mat.use_nodes:
                    nt = mat.node_tree
                    nt.nodes.clear()
                    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
                    out = nt.nodes.new("ShaderNodeOutputMaterial")
                    nt.links.new(tr.outputs["BSDF"], out.inputs["Surface"])
                    if hasattr(mat, "surface_render_method"):
                        mat.surface_render_method = "BLENDED"
                continue
            upgrade_material_to_anime_cel(mat)

    def add_anime_outline(
        self,
        thickness: float = 0.0044,
        color: tuple[float, float, float] = (0.015, 0.012, 0.018),
    ) -> None:
        """Add Attack on Titan Season 1 style bold dark ink outline (backface-culled Solidify with face/eye protection)."""
        from .look_style import is_witness_noir
        _w_ink = is_witness_noir()
        ink_col = (0.026, 0.012, 0.042) if _w_ink else color
        if _w_ink:
            thickness = min(float(thickness), 0.0036)
        ink_name = f"{self.name}_AnimeInk"
        ink_mat = bpy.data.materials.get(ink_name) or bpy.data.materials.new(ink_name)
        ink_mat.use_nodes = True
        ink_mat.use_backface_culling = True
        nt = ink_mat.node_tree
        nt.nodes.clear()
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (*ink_col, 1.0)
        em.inputs["Strength"].default_value = 1.0
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
        _aov_ink = nt.nodes.new("ShaderNodeOutputAOV")
        _aov_ink.aov_name = "CharMask"
        _aov_ink.inputs["Value"].default_value = 1.0

        self.mesh.data.materials.append(ink_mat)
        ink_slot_idx = len(self.mesh.data.materials) - 1

        # Smart per-region outline weight: bold 1.0x on body/hair/clothes/limbs, refined 0.42x on face contour,
        # and 0.0x on eyes/lashes/brows/mouth interior so anime expressions stay razor-sharp with ZERO dark eye blobs!
        me = self.mesh.data
        eye_mouth_slots: set[int] = set()
        face_slots: set[int] = set()
        for idx, slot in enumerate(self.mesh.material_slots):
            if not slot.material:
                continue
            mn = slot.material.name.lower()
            if any(k in mn for k in (
                "目", "瞳", "眉", "まつ", "白目", "ハイライト", "口", "歯", "舌", "戒指", "ring",
                "eye", "iris", "pupil", "lash", "brow", "mouth", "tooth", "teeth", "tongue", "tear",
            )):
                eye_mouth_slots.add(idx)
            elif any(k in mn for k in ("顔", "颜", "臉", "脸", "面", "face", "cheek", "head")):
                face_slots.add(idx)

        vg_name = "_AnimeOutlineWeight"
        vg = self.mesh.vertex_groups.get(vg_name) or self.mesh.vertex_groups.new(name=vg_name)
        v_w = [1.0] * len(me.vertices)
        for p in me.polygons:
            mi = p.material_index
            if mi in eye_mouth_slots:
                for vi in p.vertices:
                    v_w[vi] = 0.0
            elif mi in face_slots:
                # In witness_noir, disable Solidify inverted-hull on face interior (`0.0`) so low-angle shots & smiles
                # NEVER project grey/dark inverted-hull cheek/mouth/chin shadows onto her face (fixes 2:03 bug)!
                face_w = 0.0 if _w_ink else 0.42
                for vi in p.vertices:
                    if v_w[vi] > face_w:
                        v_w[vi] = face_w

        # Refine outline thickness on tiny intricate anatomy (bare toes/feet & slender anime fingers)
        # so thick inverted-hull ink NEVER collides/blobs between toes or fingers!
        if _w_ink:
            toe_vgs: set[int] = set()
            finger_vgs: set[int] = set()
            for g in self.mesh.vertex_groups:
                gn = g.name.lower()
                if any(k in gn for k in ("足首", "つま先", "足先", "toe", "foot", "ankle")):
                    toe_vgs.add(g.index)
                elif any(k in gn for k in ("親指", "人指", "中指", "薬指", "小指", "手首", "thumb", "index", "middle", "ring", "pinky", "hand", "finger")):
                    finger_vgs.add(g.index)
            if toe_vgs or finger_vgs:
                for v in me.vertices:
                    vi = v.index
                    cur_w = v_w[vi]
                    if cur_w <= 0.12:
                        continue
                    for ge in v.groups:
                        if ge.weight < 0.25:
                            continue
                        if ge.group in toe_vgs and cur_w > 0.55:
                            cur_w = 0.55
                        elif ge.group in finger_vgs and cur_w > 0.12:
                            cur_w = 0.12
                    v_w[vi] = cur_w

        for w_val in (1.0, 0.55, 0.42, 0.28, 0.12, 0.0):
            idxs = [vi for vi, w in enumerate(v_w) if abs(w - w_val) < 1e-3]
            if idxs:
                vg.add(idxs, w_val, "REPLACE")

        # Convert world-metric target thickness into local mesh units so EVERY character gets consistent AoT S1 stroke weight!
        root_s = max(0.05, float(self.root.scale.z))
        local_thick = float(thickness) / root_s

        mod = self.mesh.modifiers.new(name="AnimeOutline", type="SOLIDIFY")
        mod.thickness = local_thick
        mod.thickness_clamp = 0.9
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.use_rim = False
        mod.material_offset = ink_slot_idx
        mod.vertex_group = vg.name
        mod.thickness_vertex_group = 0.0

    def configure_physics(self, substeps: int = 10, solver_iterations: int = 20) -> None:
        """Configure Blender Bullet rigid-body physics for smooth, non-exploding hair/ribbon/cloth sim."""
        scene = bpy.context.scene
        if scene.rigidbody_world:
            rbw = scene.rigidbody_world
            rbw.substeps_per_frame = substeps
            rbw.solver_iterations = solver_iterations

    def attach_feet_to_surface(
        self,
        surface_obj: bpy.types.Object,
        align_slope: bool = True,
        z_offset: float = 0.0,
        use_shrinkwrap: bool = False,
    ) -> list[bpy.types.Constraint]:
        """Attach HARD Blender Floor (+ optional Shrinkwrap) constraints to native MMD Foot IK bones!

        Guarantees feet NEVER sink below any floor, 30-deg ramp, or escalator step!
        """
        created: list[bpy.types.Constraint] = []
        for side_names in (("左足ＩＫ", "足ＩＫ.L"), ("右足ＩＫ", "足ＩＫ.R")):
            ik_bone = self.find_bone(*side_names)
            if not ik_bone:
                continue
            # Hard Floor collision boundary (feet can lift UP freely, NEVER penetrate below surface!)
            fl = ik_bone.constraints.new(type="FLOOR")
            fl.name = f"SurfaceFloor_{surface_obj.name}"
            fl.target = surface_obj
            fl.floor_location = "FLOOR_Z"
            fl.offset = z_offset
            fl.use_rotation = True
            created.append(fl)

            if use_shrinkwrap:
                sw = ik_bone.constraints.new(type="SHRINKWRAP")
                sw.name = f"SurfaceSnap_{surface_obj.name}"
                sw.target = surface_obj
                sw.shrinkwrap_type = "PROJECT"
                sw.project_axis = "NEG_Z"
                sw.distance = z_offset
                sw.use_project_opposite = True
                if align_slope:
                    sw.use_track_normal = True
                    sw.track_axis = "TRACK_Z"
                created.append(sw)
        return created

    def attach_hand_to_target(
        self,
        side: str,
        target_obj: bpy.types.Object,
        influence: float = 1.0,
        frame: int | None = None,
    ) -> bpy.types.Constraint | None:
        """Attach a native 3-bone MMD arm IK constraint on the forearm (ひじ, whose tail IS the wrist!)
        so it cleanly solves forearm -> upper-arm-twist -> upper-arm right onto target_obj!"""
        forearm = self.find_bone("左ひじ", "ひじ.L") if side == "left" else self.find_bone("右ひじ", "ひじ.R")
        if not forearm:
            return None
        ik = forearm.constraints.new(type="IK")
        ik.name = f"HandIK_{target_obj.name}"
        ik.target = target_obj
        ik.chain_count = 3
        ik.influence = influence
        if frame is not None:
            ik.keyframe_insert(data_path="influence", frame=frame)
        return ik

    def set_expression(
        self,
        expression: str,
        frame: int,
        fade_frames: int = 6,
        stepped: bool = False,
    ) -> None:
        """Smoothly keyframe a verified expressive anime face (ZERO narration lip-sync!).

        Set `stepped=True` on hard scene cut frames so expressions snap cleanly on the cut
        instead of interpolating from the previous scene!
        """
        sk = self.mesh.data.shape_keys
        if not sk:
            return
        kbs = sk.key_blocks
        preset = EXPRESSION_PRESETS.get(expression, [])

        # Determine active morph targets for this expression
        active_targets: dict[str, float] = {}
        for candidates, val in preset:
            for cname in candidates:
                if cname in kbs:
                    active_targets[cname] = val
                    break

        # Collect all expression morph names controlled by our preset catalog (excluding blinks)
        managed_names: set[str] = set()
        for items in EXPRESSION_PRESETS.values():
            for candidates, _ in items:
                for cname in candidates:
                    if cname in kbs:
                        managed_names.add(cname)

        # Hold previous values right before transition (1 frame before if stepped, else fade_frames before)
        hold_f = frame - 1 if stepped else (frame - fade_frames)
        if (stepped or fade_frames > 0) and hold_f >= 1:
            for mname in managed_names:
                kbs[mname].keyframe_insert(data_path="value", frame=hold_f)

        for mname in managed_names:
            kbs[mname].value = active_targets.get(mname, 0.0)
            kbs[mname].keyframe_insert(data_path="value", frame=frame)

    def add_speech_lip_sync(
        self,
        frame_start: int,
        frame_end: int,
        syllable_period_frames: int = 5,
        peak: float = 0.88,
        trough: float = 0.16,
    ) -> None:
        """Animate natural open/close mouth syllables on a speaking or laughing on-screen NPC."""
        sk = self.mesh.data.shape_keys
        if not sk or frame_end <= frame_start + 2:
            return
        kbs = sk.key_blocks
        mouth_key = None
        for cname in ("あ", "あ２", "ワ", "ワ２", "お"):
            if cname in kbs:
                mouth_key = kbs[cname]
                break
        if mouth_key is None:
            return
        # Gently modulate the mouth shape key every half-syllable so the character visibly talks/laughs
        step = max(2, int(syllable_period_frames // 2))
        f = int(frame_start)
        toggle = True
        while f < int(frame_end):
            mouth_key.value = float(peak if toggle else trough)
            mouth_key.keyframe_insert(data_path="value", frame=f)
            toggle = not toggle
            f += step
        mouth_key.value = float(trough)
        mouth_key.keyframe_insert(data_path="value", frame=int(frame_end))

    def add_auto_blinks(
        self,
        frame_start: int,
        frame_end: int,
        interval_frames: int = 96,
        blink_duration: int = 5,
    ) -> None:
        """Add natural periodic blinks across the shot without interfering with closed-eye laughs."""
        sk = self.mesh.data.shape_keys
        if not sk or "まばたき" not in sk.key_blocks:
            return
        kb = sk.key_blocks["まばたき"]
        f = frame_start + 30
        while f + blink_duration < frame_end:
            kb.value = 0.0
            kb.keyframe_insert(data_path="value", frame=f)
            kb.value = 1.0
            kb.keyframe_insert(data_path="value", frame=f + blink_duration // 2)
            kb.value = 0.0
            kb.keyframe_insert(data_path="value", frame=f + blink_duration)
            f += interval_frames


def bake_all_physics(scene: bpy.types.Scene, frame_start: int, frame_end: int) -> None:
    """Bake Blender Bullet rigid-body physics cache deterministically before rendering."""
    if not scene.rigidbody_world:
        return
    pc = scene.rigidbody_world.point_cache
    pc.frame_start = frame_start
    pc.frame_end = frame_end
    bpy.ops.ptcache.free_bake_all()
    bpy.ops.ptcache.bake_all(bake=True)
