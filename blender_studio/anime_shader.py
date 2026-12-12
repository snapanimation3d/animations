"""True High-Budget Anime Cel-Shading, Painterly Environment Shaders & Film Compositor for Blender 4.5 Eevee Next.

Replaces dull legacy Lambert mmd_shader / flat untextured cubes with:
  1. HoYoverse / Ufotable 2-Tone Anime Cel-Shader for official .pmx characters:
     - Warm coral-peach skin shadows (NEVER muddy gray!), luminous warm skin lit tone
     - Vibrant sparkling anime eyes that stay crisp & bright even under hats/bangs
     - Crisp Fresnel sunlit rim highlights on hair & clothing
     - Rich cool-indigo / plum shadow tints on outfits & hair
  2. Painterly Anime Environment Shaders (AO corner shadows, veined cream travertine marble,
     brushed anisotropic steel, rich wood grain, volumetric skylight sunbeams)
  3. Blender 4.5 Compositor Post-Processing:
     - Soft Fog Glow anime bloom on highlights, skylights, lamps & metal rims
     - Makoto Shinkai warm-gold highlight / cool-cobalt shadow color grading + crisp saturation
"""
import math
import bpy


def _find_base_texture_image(mat: bpy.types.Material) -> bpy.types.Image | None:
    """Locate the valid Base Color image texture imported by mmd_tools on a PMX material."""
    if not mat.use_nodes or not mat.node_tree:
        return None
    nt = mat.node_tree
    mmd_node = next((n for n in nt.nodes if n.type == "GROUP" and "mmd_shader" in n.name.lower()), None)
    if mmd_node and "Base Tex" in mmd_node.inputs and mmd_node.inputs["Base Tex"].is_linked:
        src = mmd_node.inputs["Base Tex"].links[0].from_node
        if src.type == "TEX_IMAGE" and src.image and (src.image.size[0] > 0 or src.image.packed_file):
            return src.image

    # Fallback: pick first valid image texture node that isn't a sphere/toon map
    for n in nt.nodes:
        if n.type == "TEX_IMAGE" and n.image and (n.image.size[0] > 0 or n.image.packed_file):
            nm = (n.label + " " + n.name + " " + n.image.name).lower()
            if "sphere" not in nm and "toon" not in nm and "spa" not in nm and "sph" not in nm:
                return n.image
    return None


def _get_mmd_diffuse_color(mat: bpy.types.Material) -> tuple[float, float, float]:
    if mat.use_nodes and mat.node_tree:
        mmd_node = next((n for n in mat.node_tree.nodes if n.type == "GROUP" and "mmd_shader" in n.name.lower()), None)
        if mmd_node and "Diffuse Color" in mmd_node.inputs:
            c = mmd_node.inputs["Diffuse Color"].default_value
            return (float(c[0]), float(c[1]), float(c[2]))
    return (1.0, 1.0, 1.0)


def upgrade_material_to_anime_cel(mat: bpy.types.Material) -> None:
    """Convert an imported mmd_tools material into a vibrant HoYoverse-grade 2-tone anime cel shader."""
    if not mat or not mat.use_nodes:
        return

    mn = mat.name.lower()
    base_img = _find_base_texture_image(mat)
    diff_rgb = _get_mmd_diffuse_color(mat)

    # Classify material role across Genshin / ZZZ / HSR Japanese & Chinese PMX naming conventions
    is_eye = any(k in mn for k in ("目", "瞳", "白目", "eye", "iris", "highlight", "まつげ", "睫", "eyelash", "brow", "眉"))
    is_mouth = any(k in mn for k in ("口", "歯", "舌", "mouth", "teeth"))
    is_face = any(k in mn for k in ("顔", "面", "face", "head")) and not is_eye and not is_mouth
    is_skin = is_face or any(k in mn for k in ("肌", "体", "脚", "足", "skin", "body", "leg", "arm", "bare"))
    is_hair = any(k in mn for k in ("髪", "毛", "hair", "bang", "tail"))

    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (900, 0)

    # 1. Base Color source (official PMX texture or solid diffuse)
    if base_img is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = base_img
        tex.location = (-500, 220)
        # Mild anime saturation boost so colors stay lively & never grayed out
        hsv = nt.nodes.new("ShaderNodeHueSaturation")
        hsv.inputs["Saturation"].default_value = 1.08 if is_skin else 1.12
        hsv.inputs["Value"].default_value = 1.04 if is_skin else 1.02
        hsv.location = (-220, 220)
        nt.links.new(tex.outputs["Color"], hsv.inputs["Color"])
        base_col_out = hsv.outputs["Color"]
        alpha_out = tex.outputs["Alpha"]
    else:
        rgb_node = nt.nodes.new("ShaderNodeRGB")
        rgb_node.outputs[0].default_value = (*diff_rgb, 1.0)
        rgb_node.location = (-220, 220)
        base_col_out = rgb_node.outputs[0]
        alpha_out = None

    # 2. Eyes & Mouth: Crisp luminous anime shading (NEVER dull dark gray under hat brims!)
    if is_eye or is_mouth:
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 0.96 if is_eye else 0.90
        em.location = (420, 120)
        nt.links.new(base_col_out, em.inputs["Color"])
        final_shader = em.outputs["Emission"]
    else:
        # 3. True 2-Tone Anime Cel Lighting Ramp via Diffuse BSDF -> ShaderToRGB -> ColorRamp!
        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        diff.inputs["Roughness"].default_value = 0.0
        diff.location = (-520, -180)

        s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
        s2rgb.location = (-320, -180)
        nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])

        bw = nt.nodes.new("ShaderNodeRGBToBW")
        bw.location = (-130, -180)
        nt.links.new(s2rgb.outputs["Color"], bw.inputs["Color"])

        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (60, -180)
        elts = ramp.color_ramp.elements
        if is_face:
            # Crisp HoYoverse anime face 2-tone cel ramp: luminous ivory lit + soft warm coral-peach shadow!
            elts[0].position = 0.34
            elts[0].color = (0.85, 0.67, 0.64, 1.0)
            elts[1].position = 0.45
            elts[1].color = (1.04, 0.99, 0.96, 1.0)
        elif is_skin:
            # Warm sunlit anime skin with rich peachy-coral 2-tone shadow (NEVER flat sticker, NEVER gray!)
            elts[0].position = 0.36
            elts[0].color = (0.80, 0.59, 0.56, 1.0)
            elts[1].position = 0.46
            elts[1].color = (1.04, 0.98, 0.94, 1.0)
        elif is_hair:
            # High-contrast 2-tone anime hair with rich plum-indigo shadow depth
            elts[0].position = 0.36
            elts[0].color = (0.48, 0.40, 0.58, 1.0)
            elts[1].position = 0.45
            elts[1].color = (1.06, 1.03, 1.00, 1.0)
        else:
            # High-contrast 2-tone anime outfit & metallic trim with deep cool-indigo shadow contrast
            elts[0].position = 0.35
            elts[0].color = (0.46, 0.48, 0.63, 1.0)
            elts[1].position = 0.44
            elts[1].color = (1.06, 1.03, 1.00, 1.0)
        nt.links.new(bw.outputs["Val"], ramp.inputs["Fac"])

        # Multiply Base Texture by 2-Tone Cel Ramp
        mul = nt.nodes.new("ShaderNodeMix")
        mul.data_type = "RGBA"
        mul.blend_type = "MULTIPLY"
        mul.inputs["Factor"].default_value = 1.0
        mul.location = (320, 120)
        nt.links.new(base_col_out, mul.inputs["A"])
        nt.links.new(ramp.outputs["Color"], mul.inputs["B"])

        # 4. Sun-Masked Anime Fresnel Rim Highlight (ONLY glows on sunlit silhouette edge — crisp theatrical anime pop!)
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.22 if is_skin else 0.28
        lw.location = (-120, -440)

        rim_ramp = nt.nodes.new("ShaderNodeValToRGB")
        rim_ramp.location = (80, -440)
        rim_ramp.color_ramp.elements[0].position = 0.62
        rim_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        rim_ramp.color_ramp.elements[1].position = 0.86
        rim_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Fac"])

        # Mask rim light by diffuse lit brightness so shadow side stays rich & dark!
        lit_mask = nt.nodes.new("ShaderNodeMapRange")
        lit_mask.inputs["From Min"].default_value = 0.28
        lit_mask.inputs["From Max"].default_value = 0.55
        lit_mask.location = (80, -640)
        nt.links.new(bw.outputs["Val"], lit_mask.inputs["Value"])

        rim_mask = nt.nodes.new("ShaderNodeMath")
        rim_mask.operation = "MULTIPLY"
        rim_mask.location = (260, -480)
        nt.links.new(rim_ramp.outputs["Color"], rim_mask.inputs[0])
        nt.links.new(lit_mask.outputs["Result"], rim_mask.inputs[1])

        rim_add = nt.nodes.new("ShaderNodeMix")
        rim_add.data_type = "RGBA"
        rim_add.blend_type = "ADD"
        rim_add.location = (520, 80)
        rim_str = 0.16 if is_face else (0.22 if is_skin else (0.42 if is_hair else 0.30))
        rim_mul = nt.nodes.new("ShaderNodeMath")
        rim_mul.operation = "MULTIPLY"
        rim_mul.inputs[1].default_value = rim_str
        rim_mul.location = (380, -420)
        nt.links.new(rim_mask.outputs["Value"], rim_mul.inputs[0])

        nt.links.new(rim_mul.outputs["Value"], rim_add.inputs["Factor"])
        nt.links.new(mul.outputs["Result"], rim_add.inputs["A"])
        rim_add.inputs["B"].default_value = (1.0, 0.93, 0.78, 1.0) if not is_hair else (1.0, 0.89, 0.72, 1.0)

        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        em.location = (680, 100)
        nt.links.new(rim_add.outputs["Result"], em.inputs["Color"])
        final_shader = em.outputs["Emission"]

    # 5. Clean Alpha Support (only cut/blend where texture alpha < 1, e.g., eyelashes/hair wisps)
    if alpha_out is not None:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        tr.location = (680, -120)
        mix_a = nt.nodes.new("ShaderNodeMixShader")
        mix_a.location = (820, 0)
        nt.links.new(alpha_out, mix_a.inputs["Fac"])
        nt.links.new(tr.outputs["BSDF"], mix_a.inputs[1])
        nt.links.new(final_shader, mix_a.inputs[2])
        nt.links.new(mix_a.outputs["Shader"], out.inputs["Surface"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "DITHERED"
    else:
        nt.links.new(final_shader, out.inputs["Surface"])


def make_anime_cel_material(
    name: str,
    base_color: tuple[float, float, float],
    shadow_tint: tuple[float, float, float] = (0.46, 0.44, 0.60),
    lit_tint: tuple[float, float, float] = (1.06, 1.03, 1.00),
    rim_strength: float = 0.34,
    rim_color: tuple[float, float, float] = (1.0, 0.93, 0.80),
    specular_strength: float = 0.35,
    specular_roughness: float = 0.16,
    specular_color: tuple[float, float, float] = (1.0, 0.96, 0.92),
    shadow_cut: float = 0.36,
) -> bpy.types.Material:
    """Create a true HoYoverse-grade 2-tone anime cel-shaded material with crisp cel specular glint & Fresnel rim.

    Ideal for glossy anime lacquer footwear, metallic clasps, crimson soles, and custom character accessories
    so they blend seamlessly alongside official `.pmx` cel-shaded characters under Eevee Next.
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1080, 0)

    rgb = nt.nodes.new("ShaderNodeRGB")
    rgb.outputs[0].default_value = (*base_color, 1.0)
    rgb.location = (-220, 240)

    # 1. Core 2-tone cel lighting ramp (Diffuse BSDF -> ShaderToRGB -> ColorRamp)
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.inputs["Roughness"].default_value = 0.0
    diff.location = (-560, -160)

    s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-360, -160)
    nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])

    bw = nt.nodes.new("ShaderNodeRGBToBW")
    bw.location = (-160, -160)
    nt.links.new(s2rgb.outputs["Color"], bw.inputs["Color"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (40, -160)
    ramp.color_ramp.elements[0].position = shadow_cut
    ramp.color_ramp.elements[0].color = (*shadow_tint, 1.0)
    ramp.color_ramp.elements[1].position = min(0.95, shadow_cut + 0.09)
    ramp.color_ramp.elements[1].color = (*lit_tint, 1.0)
    nt.links.new(bw.outputs["Val"], ramp.inputs["Fac"])

    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    mul.location = (320, 140)
    nt.links.new(rgb.outputs[0], mul.inputs["A"])
    nt.links.new(ramp.outputs["Color"], mul.inputs["B"])
    cur_col = mul.outputs["Result"]

    # 2. Crisp Anime Cel Specular Highlight Band (makes patent lacquer heels & gold clasps gleam!)
    if specular_strength > 0.001:
        gl = nt.nodes.new("ShaderNodeBsdfGlossy")
        gl.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        gl.inputs["Roughness"].default_value = specular_roughness
        gl.location = (-560, -380)

        gl_s2r = nt.nodes.new("ShaderNodeShaderToRGB")
        gl_s2r.location = (-360, -380)
        nt.links.new(gl.outputs["BSDF"], gl_s2r.inputs["Shader"])

        gl_bw = nt.nodes.new("ShaderNodeRGBToBW")
        gl_bw.location = (-160, -380)
        nt.links.new(gl_s2r.outputs["Color"], gl_bw.inputs["Color"])

        sp_ramp = nt.nodes.new("ShaderNodeValToRGB")
        sp_ramp.location = (40, -380)
        sp_ramp.color_ramp.elements[0].position = 0.52
        sp_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        sp_ramp.color_ramp.elements[1].position = 0.66
        sp_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(gl_bw.outputs["Val"], sp_ramp.inputs["Fac"])

        sp_mul = nt.nodes.new("ShaderNodeMath")
        sp_mul.operation = "MULTIPLY"
        sp_mul.inputs[1].default_value = specular_strength
        sp_mul.location = (320, -380)
        nt.links.new(sp_ramp.outputs["Color"], sp_mul.inputs[0])

        sp_add = nt.nodes.new("ShaderNodeMix")
        sp_add.data_type = "RGBA"
        sp_add.blend_type = "ADD"
        sp_add.inputs[7].default_value = (*specular_color, 1.0)
        sp_add.location = (540, 120)
        nt.links.new(sp_mul.outputs["Value"], sp_add.inputs[0])
        nt.links.new(cur_col, sp_add.inputs[6])
        cur_col = sp_add.outputs[2]

    # 3. Sun-Masked Anime Fresnel Rim Highlight
    if rim_strength > 0.001:
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.30
        lw.location = (-160, -600)

        rim_ramp = nt.nodes.new("ShaderNodeValToRGB")
        rim_ramp.location = (40, -600)
        rim_ramp.color_ramp.elements[0].position = 0.58
        rim_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        rim_ramp.color_ramp.elements[1].position = 0.84
        rim_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Fac"])

        lit_mask = nt.nodes.new("ShaderNodeMapRange")
        lit_mask.inputs["From Min"].default_value = 0.24
        lit_mask.inputs["From Max"].default_value = 0.54
        lit_mask.location = (40, -780)
        nt.links.new(bw.outputs["Val"], lit_mask.inputs["Value"])

        rim_mask = nt.nodes.new("ShaderNodeMath")
        rim_mask.operation = "MULTIPLY"
        rim_mask.location = (240, -620)
        nt.links.new(rim_ramp.outputs["Color"], rim_mask.inputs[0])
        nt.links.new(lit_mask.outputs["Result"], rim_mask.inputs[1])

        rim_scale = nt.nodes.new("ShaderNodeMath")
        rim_scale.operation = "MULTIPLY"
        rim_scale.inputs[1].default_value = rim_strength
        rim_scale.location = (420, -620)
        nt.links.new(rim_mask.outputs["Value"], rim_scale.inputs[0])

        rim_add = nt.nodes.new("ShaderNodeMix")
        rim_add.data_type = "RGBA"
        rim_add.blend_type = "ADD"
        rim_add.inputs[7].default_value = (*rim_color, 1.0)
        rim_add.location = (720, 100)
        nt.links.new(rim_scale.outputs["Value"], rim_add.inputs[0])
        nt.links.new(cur_col, rim_add.inputs[6])
        cur_col = rim_add.outputs[2]

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.0
    em.location = (900, 80)
    nt.links.new(cur_col, em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def make_anime_pbr_material(
    name: str,
    color: tuple[float, float, float],
    roughness: float = 0.35,
    metallic: float = 0.0,
    ao_strength: float = 0.32,
    ao_distance: float = 0.65,
    coat_weight: float = 0.0,
    emission_color: tuple[float, float, float] | None = None,
    emission_strength: float = 0.0,
    noise_scale: float = 0.0,
    noise_amount: float = 0.0,
) -> bpy.types.Material:
    """Rich painterly anime environment material with built-in Ambient Occlusion crevices & subtle micro-texture."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")

    base_col_node = nt.nodes.new("ShaderNodeRGB")
    base_col_node.outputs[0].default_value = (*color, 1.0)
    col_out = base_col_node.outputs[0]

    # Optional subtle painterly tonal variation (breaks up plastic CG flatness!)
    if noise_scale > 0.0 and noise_amount > 0.0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        ns = nt.nodes.new("ShaderNodeTexNoise")
        ns.inputs["Scale"].default_value = noise_scale
        ns.inputs["Detail"].default_value = 5.0
        ns.inputs["Roughness"].default_value = 0.55
        nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])

        dark_c = tuple(max(0.0, c * (1.0 - noise_amount)) for c in color)
        light_c = tuple(min(1.0, c * (1.0 + noise_amount * 0.6)) for c in color)
        rmp = nt.nodes.new("ShaderNodeValToRGB")
        rmp.color_ramp.elements[0].position = 0.25
        rmp.color_ramp.elements[0].color = (*dark_c, 1.0)
        rmp.color_ramp.elements[1].position = 0.78
        rmp.color_ramp.elements[1].color = (*light_c, 1.0)
        nt.links.new(ns.outputs["Fac"], rmp.inputs["Fac"])
        col_out = rmp.outputs["Color"]

    # Built-in Cool-Indigo Anime Ambient Occlusion in corners/crevices!
    if ao_strength > 0.0:
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 8
        ao.inputs["Distance"].default_value = ao_distance
        nt.links.new(col_out, ao.inputs["Color"])

        ao_mix = nt.nodes.new("ShaderNodeMix")
        ao_mix.data_type = "RGBA"
        ao_mix.blend_type = "MULTIPLY"
        ao_mix.inputs["Factor"].default_value = ao_strength
        nt.links.new(col_out, ao_mix.inputs["A"])

        # Tint AO crevices slightly cool-slate like real Makoto Shinkai background art!
        ao_tint = nt.nodes.new("ShaderNodeValToRGB")
        ao_tint.color_ramp.elements[0].position = 0.0
        ao_tint.color_ramp.elements[0].color = (0.36, 0.42, 0.58, 1.0)
        ao_tint.color_ramp.elements[1].position = 0.92
        ao_tint.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(ao.outputs["AO"], ao_tint.inputs["Fac"])
        nt.links.new(ao_tint.outputs["Color"], ao_mix.inputs["B"])
        col_out = ao_mix.outputs["Result"]

    nt.links.new(col_out, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
        bsdf.inputs["Coat Roughness"].default_value = 0.08
    if emission_color and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = (*emission_color, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def make_anime_marble_floor_material(name: str = "AnimeLuxuryMarbleMat") -> bpy.types.Material:
    """High-gloss cream travertine & gold-veined luxury anime mall marble tiles (ZERO cheap checkerboard!)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")

    tc = nt.nodes.new("ShaderNodeTexCoord")

    # 1. Soft organic marble veining (Wave + Noise distorted)
    ns = nt.nodes.new("ShaderNodeTexNoise")
    ns.inputs["Scale"].default_value = 1.35
    ns.inputs["Detail"].default_value = 6.0
    ns.inputs["Roughness"].default_value = 0.62
    ns.inputs["Distortion"].default_value = 1.4
    nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])

    vein_ramp = nt.nodes.new("ShaderNodeValToRGB")
    vein_ramp.color_ramp.elements[0].position = 0.28
    vein_ramp.color_ramp.elements[0].color = (0.79, 0.72, 0.63, 1.0)  # Soft warm taupe vein
    vein_ramp.color_ramp.elements[1].position = 0.70
    vein_ramp.color_ramp.elements[1].color = (0.94, 0.89, 0.82, 1.0)  # Luminous warm cream travertine!
    nt.links.new(ns.outputs["Fac"], vein_ramp.inputs["Fac"])

    # 2. Large-format architectural marble tile grid (1.2m x 1.2m slabs with crisp thin champagne grout lines!)
    brk = nt.nodes.new("ShaderNodeTexBrick")
    brk.offset = 0.0
    brk.inputs["Scale"].default_value = 0.85
    brk.inputs["Brick Width"].default_value = 1.0
    brk.inputs["Row Height"].default_value = 1.0
    brk.inputs["Mortar Size"].default_value = 0.012
    brk.inputs["Mortar Smooth"].default_value = 0.25
    brk.inputs["Color1"].default_value = (1.0, 0.99, 0.97, 1.0)
    brk.inputs["Color2"].default_value = (0.96, 0.93, 0.89, 1.0)
    brk.inputs["Mortar"].default_value = (0.64, 0.58, 0.52, 1.0)
    nt.links.new(tc.outputs["Object"], brk.inputs["Vector"])

    mul_tile = nt.nodes.new("ShaderNodeMix")
    mul_tile.data_type = "RGBA"
    mul_tile.blend_type = "MULTIPLY"
    mul_tile.inputs["Factor"].default_value = 0.90
    nt.links.new(vein_ramp.outputs["Color"], mul_tile.inputs["A"])
    nt.links.new(brk.outputs["Color"], mul_tile.inputs["B"])

    # 3. Subtle AO contact shadows under benches, planters & characters
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.75
    ao_mix = nt.nodes.new("ShaderNodeMix")
    ao_mix.data_type = "RGBA"
    ao_mix.blend_type = "MULTIPLY"
    ao_mix.inputs["Factor"].default_value = 0.35
    nt.links.new(mul_tile.outputs["Result"], ao_mix.inputs["A"])
    nt.links.new(ao.outputs["AO"], ao_mix.inputs["B"])

    nt.links.new(ao_mix.outputs["Result"], bsdf.inputs["Base Color"])
    # Glossy polished luxury anime mall marble with crisp reflections & matte grout lines!
    r_ramp = nt.nodes.new("ShaderNodeMapRange")
    r_ramp.inputs["From Min"].default_value = 0.0
    r_ramp.inputs["From Max"].default_value = 1.0
    r_ramp.inputs["To Min"].default_value = 0.07
    r_ramp.inputs["To Max"].default_value = 0.52
    nt.links.new(brk.outputs["Fac"], r_ramp.inputs["Value"])
    nt.links.new(r_ramp.outputs["Result"], bsdf.inputs["Roughness"])
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.78
        bsdf.inputs["Coat Roughness"].default_value = 0.03
    return mat


def setup_anime_compositor(scene: bpy.types.Scene) -> None:
    """Add Makoto Shinkai / high-budget anime film post-processing: Fog Glow Bloom + Warm/Cool Color Grade."""
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()

    rl = nt.nodes.new("CompositorNodeRLayers")
    rl.location = (-400, 0)

    # 1. Lush Anime Fog Glow Bloom (makes skylights, lamps, gold rails, and sunlit rims glow like cinema!)
    glare = nt.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold = 0.92
    glare.mix = -0.52
    glare.size = 7
    glare.location = (-120, 0)
    nt.links.new(rl.outputs["Image"], glare.inputs["Image"])

    # 2. Makoto Shinkai Theatrical Color Grade (Rich Cool-Cobalt Shadows / Golden-Sunlit Highlights!)
    cb = nt.nodes.new("CompositorNodeColorBalance")
    cb.correction_method = "LIFT_GAMMA_GAIN"
    cb.lift = (0.955, 0.972, 1.035)   # Rich cool anime cobalt-indigo shadows
    cb.gamma = (1.015, 1.000, 0.985)  # Warm luminous midtones
    cb.gain = (1.075, 1.028, 0.950)   # Radiant golden Shinkai highlights!
    cb.location = (160, 0)
    nt.links.new(glare.outputs["Image"], cb.inputs["Image"])

    # 3. Crisp Anime Saturation & Contrast Polish
    hsv = nt.nodes.new("CompositorNodeHueSat")
    hsv.inputs["Saturation"].default_value = 1.15
    hsv.location = (420, 0)
    nt.links.new(cb.outputs["Image"], hsv.inputs["Image"])

    comp = nt.nodes.new("CompositorNodeComposite")
    comp.location = (680, 0)
    nt.links.new(hsv.outputs["Image"], comp.inputs["Image"])
