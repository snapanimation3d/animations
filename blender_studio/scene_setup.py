"""Blender 4.5 LTS Eevee Next studio scene setup: lighting, sunlit sky world, and 9:16 camera rig."""
import math
import bpy
from mathutils import Vector

from .anime_shader import make_anime_pbr_material, setup_anime_compositor
from .config import RENDER_PRESETS


def reset_scene(fps: int = 30) -> bpy.types.Scene:
    """Clear current scene data cleanly WITHOUT unloading installed extensions (keeps mmd_tools active!)."""
    scene = bpy.context.scene
    if scene.rigidbody_world:
        try:
            bpy.ops.rigidbody.world_remove()
        except Exception:
            pass

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        if mat.users == 0:
            bpy.data.materials.remove(mat)
    for arm in list(bpy.data.armatures):
        if arm.users == 0:
            bpy.data.armatures.remove(arm)
    for act in list(bpy.data.actions):
        if act.users == 0:
            bpy.data.actions.remove(act)
    for cam in list(bpy.data.cameras):
        if cam.users == 0:
            bpy.data.cameras.remove(cam)
    for lgt in list(bpy.data.lights):
        if lgt.users == 0:
            bpy.data.lights.remove(lgt)

    scene.render.fps = fps
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_current = 1
    return scene


def configure_eevee_studio(
    scene: bpy.types.Scene,
    mode: str = "final",
    fps: int | None = None,
    width: int | None = None,
    height: int | None = None,
    samples: int | None = None,
) -> dict:
    """Configure Blender 4.5 Eevee Next for crisp, vibrant, studio-lit anime 3D Shorts."""
    preset = dict(RENDER_PRESETS.get(mode, RENDER_PRESETS["final"]))
    if fps is not None:
        preset["fps"] = fps
    if width is not None:
        preset["width"] = width
    if height is not None:
        preset["height"] = height
    if samples is not None:
        preset["samples"] = samples

    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = int(preset["width"])
    scene.render.resolution_y = int(preset["height"])
    scene.render.resolution_percentage = 100
    scene.render.fps = int(preset.get("fps", 30))
    scene.render.fps_base = 1.0

    # Eevee Next theatrical quality on RTX 4080: real raytraced reflections & indirect GI on marble, glass & brushed steel!
    from blender_studio.look_style import is_witness_noir
    _witness_cfg = is_witness_noir()
    eevee = scene.eevee
    eevee.taa_render_samples = max(32, int(preset["samples"])) if (_witness_cfg and mode == "final") else int(preset["samples"])
    if hasattr(eevee, "use_shadows"):
        eevee.use_shadows = True
    if hasattr(eevee, "shadow_pool_size"):
        eevee.shadow_pool_size = "1024"
    if hasattr(eevee, "shadow_resolution_scale"):
        eevee.shadow_resolution_scale = 1.0 if mode != "qa" else 0.85
    if hasattr(eevee, "clamp_surface_indirect"):
        eevee.clamp_surface_indirect = 3.0 if _witness_cfg else 2.5
    if hasattr(eevee, "clamp_volume_indirect"):
        eevee.clamp_volume_indirect = 2.0 if _witness_cfg else 2.5
    if hasattr(eevee, "use_raytracing"):
        eevee.use_raytracing = True
        rto = getattr(eevee, "ray_tracing_options", None)
        if rto is not None:
            if hasattr(rto, "resolution_scale"):
                rto.resolution_scale = "2"
            if hasattr(rto, "trace_max_roughness"):
                # Keep raytraced reflections strictly on glossy marble/glass/chrome (<=0.22) so rough plaster/concrete walls NEVER shimmer!
                rto.trace_max_roughness = 0.22 if _witness_cfg else 0.32
            if hasattr(rto, "use_denoise"):
                rto.use_denoise = True

    # High-budget Film Color Management (AgX moody nocturnal neon contrast for witness_noir!)
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - High Contrast" if _witness_cfg else "AgX - Punchy"
    except Exception:
        try:
            scene.view_settings.look = "AgX - Medium High Contrast" if _witness_cfg else "AgX - Punchy"
        except Exception:
            scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.18 if _witness_cfg else -0.10
    scene.view_settings.gamma = 1.0
    setup_anime_compositor(scene)

    # Clean video output defaults
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH" if mode == "final" else "MEDIUM"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.audio_codec = "NONE"

    return preset


def setup_sunlit_world(
    scene: bpy.types.Scene,
    sun_elevation_deg: float = 38.0,
    sun_azimuth_deg: float = 36.0,
    sky_top_rgb: tuple[float, float, float] | None = None,
    sky_horizon_rgb: tuple[float, float, float] | None = None,
    sun_energy: float | None = None,
) -> dict:
    """Create either the original Sunlit Makoto Shinkai world (`sunlit_anime`) or the luminous
    Love, Death + Robots 'The Witness' Hong Kong Neon-Noir Twilight world (`witness_noir`)."""
    from blender_studio.look_style import is_witness_noir
    witness = is_witness_noir()
    if sky_top_rgb is None:
        sky_top_rgb = (0.012, 0.020, 0.058) if witness else (0.04, 0.24, 0.78)
    if sky_horizon_rgb is None:
        sky_horizon_rgb = (0.14, 0.045, 0.18) if witness else (0.58, 0.84, 1.0)
    if sun_energy is None:
        sun_energy = 0.90 if witness else 3.6

    world = scene.world or bpy.data.worlds.new("StudioSkyWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (*sky_horizon_rgb, 1.0)
    mid_e = ramp.color_ramp.elements.new(0.24)
    mid_e.color = (0.05, 0.11, 0.26, 1.0) if witness else (0.18, 0.56, 0.96, 1.0)
    ramp.color_ramp.elements[2].position = 0.65
    ramp.color_ramp.elements[2].color = (*sky_top_rgb, 1.0)
    nt.links.new(tex_coord.outputs["Generated"], sep_xyz.inputs["Vector"])
    nt.links.new(sep_xyz.outputs["Z"], ramp.inputs["Fac"])

    c_map = nt.nodes.new("ShaderNodeMapping")
    c_map.inputs["Scale"].default_value = (2.4, 2.4, 5.5) if witness else (2.2, 2.2, 5.5)
    c_ns = nt.nodes.new("ShaderNodeTexNoise")
    c_ns.inputs["Scale"].default_value = 3.0 if witness else 2.6
    c_ns.inputs["Detail"].default_value = 8.0 if witness else 7.0
    c_ns.inputs["Roughness"].default_value = 0.62 if witness else 0.58
    c_rmp = nt.nodes.new("ShaderNodeValToRGB")
    c_rmp.color_ramp.elements[0].position = 0.52 if witness else 0.54
    c_rmp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    c_rmp.color_ramp.elements[1].position = 0.74 if witness else 0.72
    c_rmp.color_ramp.elements[1].color = (0.85, 0.85, 0.85, 1.0) if witness else (0.92, 0.92, 0.92, 1.0)
    nt.links.new(tex_coord.outputs["Generated"], c_map.inputs["Vector"])
    nt.links.new(c_map.outputs["Vector"], c_ns.inputs["Vector"])
    nt.links.new(c_ns.outputs["Fac"], c_rmp.inputs["Fac"])

    z_mask = nt.nodes.new("ShaderNodeMapRange")
    z_mask.inputs["From Min"].default_value = 0.08
    z_mask.inputs["From Max"].default_value = 0.25
    nt.links.new(sep_xyz.outputs["Z"], z_mask.inputs["Value"])
    c_fac = nt.nodes.new("ShaderNodeMath")
    c_fac.operation = "MULTIPLY"
    nt.links.new(c_rmp.outputs["Color"], c_fac.inputs[0])
    nt.links.new(z_mask.outputs["Result"], c_fac.inputs[1])

    sky_mix = nt.nodes.new("ShaderNodeMix")
    sky_mix.data_type = "RGBA"
    nt.links.new(c_fac.outputs["Value"], sky_mix.inputs["Factor"])
    nt.links.new(ramp.outputs["Color"], sky_mix.inputs["A"])
    sky_mix.inputs["B"].default_value = (0.56, 0.18, 0.48, 1.0) if witness else (1.0, 0.99, 0.96, 1.0)

    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.18 if witness else 0.50
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(sky_mix.outputs["Result"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    lights = {}

    if not witness:
        sun_data = bpy.data.lights.new("StudioKeySun", type="SUN")
        sun_data.energy = sun_energy
        sun_data.color = (1.0, 0.92, 0.78)
        sun_data.angle = math.radians(1.2)
        sun_obj = bpy.data.objects.new("StudioKeySun", sun_data)
        scene.collection.objects.link(sun_obj)
        sun_obj.rotation_euler = (math.radians(90.0 - sun_elevation_deg), 0.0, math.radians(sun_azimuth_deg))
        lights["key"] = sun_obj

        fill_data = bpy.data.lights.new("StudioSkyFill", type="AREA")
        fill_data.energy = 44.0
        fill_data.color = (0.96, 0.90, 0.85)
        fill_data.size = 7.0
        fill_obj = bpy.data.objects.new("StudioSkyFill", fill_data)
        scene.collection.objects.link(fill_obj)
        fill_obj.location = (-4.5, -5.8, 3.8)
        fill_obj.rotation_euler = (math.radians(65), 0.0, math.radians(-35))
        lights["fill"] = fill_obj

        rim_data = bpy.data.lights.new("StudioRimLight", type="AREA")
        rim_data.energy = 85.0
        rim_data.color = (0.72, 0.88, 1.0)
        rim_data.size = 5.5
        rim_obj = bpy.data.objects.new("StudioRimLight", rim_data)
        scene.collection.objects.link(rim_obj)
        rim_obj.location = (3.5, 4.8, 4.8)
        rim_obj.rotation_euler = (math.radians(-62), 0.0, math.radians(145))
        lights["rim"] = rim_obj
        return lights

    # Skip heavy per-sample World VolumeScatter raymarching (compositor Fog Glow + misty HK skyline deliver cleaner halation at 4x render speed!)
    # 1. Natural Cool-Silver Skylight / City-Night Directional Key (grounded shadows, NOT flat midday floodlight!)
    sun_data = bpy.data.lights.new("StudioKeySun", type="SUN")
    sun_data.energy = sun_energy
    sun_data.color = (0.82, 0.89, 1.0)
    sun_data.angle = math.radians(4.2)
    sun_obj = bpy.data.objects.new("StudioKeySun", sun_data)
    scene.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(90.0 - sun_elevation_deg), 0.0, math.radians(sun_azimuth_deg))
    lights["key"] = sun_obj

    # 2. Physically Motivated Practical Pendant Lamp Pools (rich luminous pools carving out of nocturnal mall shadows!)
    for i, bx in enumerate((-11.0, -6.4, -1.8, 3.0, 7.8)):
        sp_d = bpy.data.lights.new(f"PendantPool_{i}", type="SPOT")
        sp_d.energy = 180.0
        sp_d.color = (1.0, 0.78, 0.50)
        sp_d.spot_size = math.radians(92.0)
        sp_d.spot_blend = 0.65
        sp_d.shadow_soft_size = 0.30
        sp_d.use_shadow = i in (2, 3)
        sp_o = bpy.data.objects.new(f"PendantPool_{i}", sp_d)
        scene.collection.objects.link(sp_o)
        sp_o.location = (bx, 2.55, 4.34)
        sp_o.rotation_euler = (math.radians(16.0), 0.0, 0.0)
        lights[f"pendant_{i}"] = sp_o

    # 3. Physically Motivated Practical Storefront & Electric Neon Sign Bounce Lights (vibrant colored light spilling across floors & mall!)
    store_bounces = [
        ("NeonBounce_Arcade1F", (-9.0, 4.30, 1.55), (1.0, 0.14, 0.64), 135.0, 3.0, (math.radians(78), 0.0, 0.0)),
        ("NeonBounce_Ramen2F", (-9.0, 4.30, 4.15), (1.0, 0.52, 0.16), 125.0, 3.0, (math.radians(76), 0.0, 0.0)),
        ("NeonBounce_Optical", (-4.2, 4.35, 1.55), (1.0, 0.18, 0.58), 140.0, 2.8, (math.radians(78), 0.0, 0.0)),
        ("NeonBounce_Center1F", (0.2, 3.85, 1.60), (0.12, 0.94, 1.0), 135.0, 2.8, (math.radians(76), 0.0, 0.0)),
        ("NeonBounce_Cafe", (5.4, 4.35, 1.55), (1.0, 0.62, 0.24), 125.0, 2.8, (math.radians(78), 0.0, 0.0)),
        ("NeonBounce_Bedding2F", (-3.8, 4.35, 4.15), (0.14, 0.96, 0.90), 130.0, 3.0, (math.radians(76), 0.0, 0.0)),
        ("NeonBounce_Clinic2F", (0.8, 4.35, 4.15), (0.20, 0.90, 1.0), 130.0, 2.8, (math.radians(76), 0.0, 0.0)),
        ("NeonBounce_Law2F", (5.4, 4.25, 4.10), (1.0, 0.76, 0.38), 145.0, 3.0, (math.radians(72), 0.0, 0.0)),
        ("NeonBounce_LobbyFloor", (-3.2, -1.65, 2.35), (0.86, 0.80, 1.0), 95.0, 3.6, (math.radians(28), 0.0, 0.0)),
    ]
    for nm, loc, col, en, sz, rot in store_bounces:
        ad = bpy.data.lights.new(nm, type="AREA")
        ad.energy = en
        ad.color = col
        ad.size = sz
        ad.use_shadow = False
        if hasattr(ad, "specular_factor"):
            ad.specular_factor = 0.04
        if hasattr(ad, "spread"):
            ad.spread = math.radians(108.0)
        ao = bpy.data.objects.new(nm, ad)
        scene.collection.objects.link(ao)
        ao.location = loc
        ao.rotation_euler = rot
        lights[nm] = ao

    # 4. Luminous Nocturnal Skylight Overhead Fill (illuminates atrium & escalator architecture clearly while keeping dramatic neon contrast!)
    atr_data = bpy.data.lights.new("StudioAtriumFill", type="AREA")
    atr_data.energy = 52.0
    atr_data.color = (0.64, 0.78, 1.0)
    atr_data.size = 10.5
    atr_data.use_shadow = True
    if hasattr(atr_data, "specular_factor"):
        atr_data.specular_factor = 0.04
    atr_obj = bpy.data.objects.new("StudioAtriumFill", atr_data)
    scene.collection.objects.link(atr_obj)
    atr_obj.location = (0.4, -1.6, 5.8)
    atr_obj.rotation_euler = (math.radians(16), 0.0, 0.0)
    lights["atrium_fill"] = atr_obj

    # 5. Cool-Magenta Front Mechanism & Escalator Fill (clean readable escalator truss, rails & steps WITHOUT blowing out white!)
    mech_data = bpy.data.lights.new("StudioMechFill", type="AREA")
    mech_data.energy = 32.0
    mech_data.color = (0.86, 0.80, 1.0)
    mech_data.size = 6.5
    mech_data.use_shadow = False
    if hasattr(mech_data, "specular_factor"):
        mech_data.specular_factor = 0.04
    mech_obj = bpy.data.objects.new("StudioMechFill", mech_data)
    scene.collection.objects.link(mech_obj)
    mech_obj.location = (-0.6, -5.2, 2.3)
    mech_obj.rotation_euler = (math.radians(74), 0.0, math.radians(-12))
    lights["mech_fill"] = mech_obj

    # 6. Dedicated Focused 2F Escalator Top-Landing Practical Downlight + Canopy & Neon Wash (bright, natural, ZERO white blowout!)
    top_d = bpy.data.lights.new("TopLandingPool", type="SPOT")
    top_d.energy = 195.0
    top_d.color = (1.0, 0.86, 0.68)
    top_d.spot_size = math.radians(96.0)
    top_d.spot_blend = 0.65
    top_d.shadow_soft_size = 0.34
    top_o = bpy.data.objects.new("TopLandingPool", top_d)
    scene.collection.objects.link(top_o)
    top_o.location = (4.6, -0.4, 5.35)
    top_o.rotation_euler = (math.radians(-6.0), 0.0, 0.0)
    lights["top_landing"] = top_o

    top_can_d = bpy.data.lights.new("TopEscWarmCanopy", type="AREA")
    top_can_d.energy = 130.0
    top_can_d.color = (1.0, 0.90, 0.76)
    top_can_d.size = 3.4
    top_can_d.use_shadow = False
    if hasattr(top_can_d, "specular_factor"):
        top_can_d.specular_factor = 0.04
    top_can_o = bpy.data.objects.new("TopEscWarmCanopy", top_can_d)
    scene.collection.objects.link(top_can_o)
    top_can_o.location = (3.55, -0.95, 4.95)
    top_can_o.rotation_euler = (math.radians(14.0), 0.0, 0.0)
    lights["top_esc_canopy"] = top_can_o

    top_key_d = bpy.data.lights.new("TopLandingNeonKey", type="AREA")
    top_key_d.energy = 155.0
    top_key_d.color = (1.0, 0.84, 0.72)
    top_key_d.size = 3.0
    top_key_d.use_shadow = False
    if hasattr(top_key_d, "specular_factor"):
        top_key_d.specular_factor = 0.04
    top_key_o = bpy.data.objects.new("TopLandingNeonKey", top_key_d)
    scene.collection.objects.link(top_key_o)
    top_key_o.location = (5.65, -1.75, 4.45)
    top_key_o.rotation_euler = (math.radians(38.0), 0.0, math.radians(-12.0))
    lights["top_landing_key"] = top_key_o

    top_rim_d = bpy.data.lights.new("TopEscCyanRim", type="AREA")
    top_rim_d.energy = 120.0
    top_rim_d.color = (0.30, 0.92, 1.0)
    top_rim_d.size = 3.6
    top_rim_d.use_shadow = False
    if hasattr(top_rim_d, "specular_factor"):
        top_rim_d.specular_factor = 0.02
    top_rim_o = bpy.data.objects.new("TopEscCyanRim", top_rim_d)
    scene.collection.objects.link(top_rim_o)
    top_rim_o.location = (3.30, 2.25, 4.35)
    top_rim_o.rotation_euler = (math.radians(-42.0), 0.0, 0.0)
    lights["top_esc_cyan_rim"] = top_rim_o

    # 7. Physically Motivated Under-Deck Machine-Room Ceiling Strip Light (subtle natural downlight — sharp contrasty gear teeth, ZERO glare!)
    mot_k_d = bpy.data.lights.new("MotorBayCeilingLight", type="AREA")
    mot_k_d.energy = 20.0
    mot_k_d.color = (1.0, 0.90, 0.76)
    mot_k_d.shape = "RECTANGLE"
    mot_k_d.size = 1.60
    mot_k_d.size_y = 0.65
    mot_k_d.use_shadow = False
    mot_k_o = bpy.data.objects.new("MotorBayCeilingLight", mot_k_d)
    scene.collection.objects.link(mot_k_o)
    mot_k_o.location = (6.35, -0.25, 2.48)
    mot_k_o.rotation_euler = (0.0, 0.0, 0.0)
    lights["motor_key"] = mot_k_o

    return lights


def create_studio_camera(
    scene: bpy.types.Scene,
    name: str = "MainCamera",
    location: tuple[float, float, float] = (0.0, -4.2, 1.45),
    target: tuple[float, float, float] = (0.0, 0.0, 0.95),
    lens: float = 42.0,
    use_dof: bool = False,
    fstop: float = 4.0,
) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Create a 9:16 vertical camera with a tracked CameraTarget empty for effortless smooth cinematography."""
    tgt_obj = bpy.data.objects.new(f"{name}_Target", None)
    tgt_obj.empty_display_type = "PLAIN_AXES"
    tgt_obj.empty_display_size = 0.25
    tgt_obj.location = Vector(target)
    scene.collection.objects.link(tgt_obj)

    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 250.0
    if use_dof:
        cam_data.dof.use_dof = True
        cam_data.dof.focus_object = tgt_obj
        cam_data.dof.aperture_fstop = fstop
        from blender_studio.look_style import is_witness_noir
        if is_witness_noir():
            # Signature 'The Witness' 7-blade vertical-oval anamorphic cinema bokeh discs!
            cam_data.dof.aperture_blades = 7
            cam_data.dof.aperture_ratio = 1.45

    cam_obj = bpy.data.objects.new(name, cam_data)
    cam_obj.location = Vector(location)
    scene.collection.objects.link(cam_obj)

    trk = cam_obj.constraints.new(type="TRACK_TO")
    trk.target = tgt_obj
    trk.track_axis = "TRACK_NEGATIVE_Z"
    trk.up_axis = "UP_Y"

    scene.camera = cam_obj
    return cam_obj, tgt_obj


def keyframe_camera(
    cam_obj: bpy.types.Object,
    tgt_obj: bpy.types.Object,
    frame: int,
    location: tuple[float, float, float],
    target: tuple[float, float, float],
    lens: float | None = None,
) -> None:
    """Insert smooth Bezier camera & look-target keyframes at a given frame."""
    cam_obj.location = Vector(location)
    cam_obj.keyframe_insert(data_path="location", frame=frame)
    tgt_obj.location = Vector(target)
    tgt_obj.keyframe_insert(data_path="location", frame=frame)
    if lens is not None:
        cam_obj.data.lens = lens
        cam_obj.data.keyframe_insert(data_path="lens", frame=frame)


def iter_action_fcurves(action: bpy.types.Action | None):
    """Yield every F-Curve across ALL Blender 4.5+ slotted-action channelbags (with legacy fallback).

    CRITICAL: In Blender 4.5+, `action.fcurves` only inspects the first/default channelbag and
    SILENTLY MISSES F-curves in non-OBJECT channelbags such as `CAMERA` (`cam.data.lens`)!
    """
    if action is None:
        return
    seen: set[int] = set()
    layers = getattr(action, "layers", None)
    if layers:
        for layer in layers:
            for strip in getattr(layer, "strips", ()):
                for cb in getattr(strip, "channelbags", ()):
                    for fc in getattr(cb, "fcurves", ()):
                        fid = id(fc)
                        if fid not in seen:
                            seen.add(fid)
                            yield fc
    if not seen and hasattr(action, "fcurves"):
        for fc in action.fcurves:
            yield fc


def keyframe_camera_shots(
    cam_obj: bpy.types.Object,
    tgt_obj: bpy.types.Object,
    shots: list[list[tuple[float, tuple[float, float, float], tuple[float, float, float], float]]],
    fps: int = 30,
) -> None:
    """Keyframe multi-shot camera cinematography with guaranteed 1-frame CONSTANT hard cuts (including `lens`!).

    Each shot in `shots` is a list of `(time_sec, cam_loc, target_loc, lens_mm)` waypoints.
    Inside each shot, motion uses smooth `BEZIER` interpolation; on the last keyframe before
    every subsequent shot, interpolation is forced to `CONSTANT` across ALL slotted channelbags
    so cameras NEVER whip-pan or zoom-drift across scene cuts!
    """
    cut_hold_frames: set[int] = set()
    for si, shot in enumerate(shots):
        if not shot:
            continue
        shot_frames: list[int] = []
        for t_sec, loc, tgt, lens in shot:
            fr = max(1, int(round(float(t_sec) * fps)) + 1)
            keyframe_camera(cam_obj, tgt_obj, fr, loc, tgt, lens)
            shot_frames.append(fr)
        if si < len(shots) - 1 and shot_frames:
            cut_hold_frames.add(shot_frames[-1])

    for anim_owner in (cam_obj, tgt_obj, cam_obj.data):
        ad = getattr(anim_owner, "animation_data", None)
        if not (ad and ad.action):
            continue
        for fc in iter_action_fcurves(ad.action):
            for kp in fc.keyframe_points:
                fr_i = int(round(kp.co.x))
                if fr_i in cut_hold_frames:
                    kp.interpolation = "CONSTANT"
                else:
                    kp.interpolation = "BEZIER"
                    kp.handle_left_type = "AUTO_CLAMPED"
                    kp.handle_right_type = "AUTO_CLAMPED"
            fc.update()


def set_hierarchy_visibility_keyframe(
    root_obj: bpy.types.Object,
    visible: bool,
    frame: int,
) -> None:
    """Insert stepped CONSTANT hide_viewport/hide_render keyframes on an object and all descendants."""
    objs = [root_obj] + list(root_obj.children_recursive)
    hide = not bool(visible)
    for o in objs:
        o.hide_viewport = hide
        o.hide_render = hide
        o.keyframe_insert(data_path="hide_viewport", frame=frame)
        o.keyframe_insert(data_path="hide_render", frame=frame)
        ad = o.animation_data
        if ad and ad.action:
            for fc in iter_action_fcurves(ad.action):
                if fc.data_path in ("hide_viewport", "hide_render"):
                    for kp in fc.keyframe_points:
                        kp.interpolation = "CONSTANT"
                    fc.update()


def make_pbr_material(
    name: str,
    color: tuple[float, float, float] = (0.8, 0.8, 0.8),
    roughness: float = 0.45,
    metallic: float = 0.0,
    emission_color: tuple[float, float, float] | None = None,
    emission_strength: float = 0.0,
) -> bpy.types.Material:
    """Create a rich painterly anime material with built-in Ambient Occlusion crevice shading."""
    return make_anime_pbr_material(
        name=name,
        color=color,
        roughness=roughness,
        metallic=metallic,
        ao_strength=0.30 if emission_strength <= 0.0 else 0.0,
        emission_color=emission_color,
        emission_strength=emission_strength,
    )


def add_passive_collider(obj: bpy.types.Object, friction: float = 0.5, margin: float = 0.004) -> None:
    """Register any floor, ramp, stair, or prop mesh as a real Bullet physics collider."""
    scene = bpy.context.scene
    if not scene.rigidbody_world:
        bpy.ops.rigidbody.world_add()
    if not obj.rigid_body:
        bpy.context.view_layer.objects.active = obj
        bpy.ops.rigidbody.object_add(type="PASSIVE")
    rb = obj.rigid_body
    rb.collision_shape = "MESH"
    rb.friction = friction
    rb.use_margin = True
    rb.collision_margin = margin
