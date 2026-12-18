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


def _is_spa_or_additive_image(img: bpy.types.Image | None) -> bool:
    if img is None:
        return False
    nm = (img.name + " " + getattr(img, "filepath", "")).lower().replace("\\", "/")
    base = nm.rsplit("/", 1)[-1]
    return (
        "spa_" in base
        or "sph+" in base
        or "sph_" in base
        or base.startswith(("spa", "sph", "sh.", "sh_"))
        or ".spa" in base
        or ".sph" in base
    )


def is_hidden_or_additive_mmd_material(mat: bpy.types.Material) -> bool:
    """Return True if an imported PMX material should be hidden/masked (alpha=0 props, additive `+`/`spa` hair shells, or missing shadow overlays)."""
    if not mat:
        return False
    mn = mat.name.lower()
    # Strip Blender `.001` duplicate suffix when checking trailing `+`
    mn_base = mn.split(".", 1)[0] if "." in mn and mn.rsplit(".", 1)[-1].isdigit() else mn

    mmd_mat = getattr(mat, "mmd_material", None)
    mmd_alpha = float(getattr(mmd_mat, "alpha", 1.0)) if mmd_mat is not None else 1.0
    sph_type = int(getattr(mmd_mat, "sphere_texture_type", 0)) if mmd_mat is not None else 0

    # 1. Explicitly hidden MMD props/weapons (e.g. Burnice's alpha=0.00 flamethrowers)
    if mmd_alpha <= 0.02:
        return True

    # Inspect linked Base Tex on mmd_shader if present
    base_img = None
    missing_base = False
    if mat.use_nodes and mat.node_tree:
        mmd_node = next((n for n in mat.node_tree.nodes if n.type == "GROUP" and "mmd_shader" in n.name.lower()), None)
        if mmd_node and "Base Tex" in mmd_node.inputs and mmd_node.inputs["Base Tex"].is_linked:
            src = mmd_node.inputs["Base Tex"].links[0].from_node
            if src.type == "TEX_IMAGE" and src.image:
                if src.image.size[0] > 0 or src.image.packed_file:
                    base_img = src.image
                else:
                    missing_base = True

    # 2. Missing image on secondary shadow/overlay slot (e.g. Anby's `目影` -> missing B.jpg)
    if missing_base and (mmd_alpha < 0.95 or any(k in mn_base for k in ("影", "shadow", "spa", "sph"))):
        return True

    # 3. MMD additive hair/specular halo overlay shells (`髮+`, `髮sph+`, `肌2+`, `sh.png`, `spa_h.png`, `sph+.png`)
    #    Converting these to opaque cel shaders produces a solid pitch-black helmet over the real hair!
    if _is_spa_or_additive_image(base_img):
        return True
    if mn_base.endswith("+") and (sph_type == 2 or any(k in mn_base for k in ("髪", "髮", "发", "sph", "spa", "肌", "hair"))):
        return True

    return False


def _find_base_texture_image(mat: bpy.types.Material) -> bpy.types.Image | None:
    """Locate the valid Base Color image texture imported by mmd_tools on a PMX material (skipping .spa/.sph maps)."""
    if not mat.use_nodes or not mat.node_tree:
        return None
    nt = mat.node_tree
    mmd_node = next((n for n in nt.nodes if n.type == "GROUP" and "mmd_shader" in n.name.lower()), None)
    if mmd_node and "Base Tex" in mmd_node.inputs and mmd_node.inputs["Base Tex"].is_linked:
        src = mmd_node.inputs["Base Tex"].links[0].from_node
        if src.type == "TEX_IMAGE" and src.image and (src.image.size[0] > 0 or src.image.packed_file):
            if not _is_spa_or_additive_image(src.image):
                return src.image

    # Fallback: pick first valid image texture node that isn't a sphere/toon map
    for n in nt.nodes:
        if n.type == "TEX_IMAGE" and n.image and (n.image.size[0] > 0 or n.image.packed_file):
            nm = (n.label + " " + n.name + " " + n.image.name).lower()
            if "sphere" not in nm and "toon" not in nm and not _is_spa_or_additive_image(n.image):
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

    # Hide alpha=0 props, MMD additive `.spa`/`+` hair shells, and broken shadow overlays cleanly!
    if is_hidden_or_additive_mmd_material(mat):
        nt = mat.node_tree
        nt.nodes.clear()
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(tr.outputs["BSDF"], out.inputs["Surface"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        return

    mn = mat.name.lower()
    mmd_mat = getattr(mat, "mmd_material", None)
    mmd_alpha = max(0.0, min(1.0, float(getattr(mmd_mat, "alpha", 1.0)))) if mmd_mat is not None else 1.0
    base_img = _find_base_texture_image(mat)
    diff_rgb = _get_mmd_diffuse_color(mat)

    # Classify material role across Genshin / ZZZ / HSR Japanese, Traditional & Simplified Chinese PMX conventions
    is_eye_shadow = any(k in mn for k in ("目影", "眼影", "二重影", "eyeshadow"))
    is_eye = (not is_eye_shadow) and any(
        k in mn for k in ("目", "瞳", "白目", "眼白", "眼睛", "星目", "目光", "eye", "iris", "highlight", "まつげ", "睫", "eyelash", "brow", "眉", "二重")
    )
    is_mouth = any(k in mn for k in ("口", "歯", "齿", "齒", "牙", "舌", "mouth", "teeth"))
    is_face = any(k in mn for k in ("顔", "颜", "臉", "脸", "面", "face", "head")) and not is_eye and not is_eye_shadow and not is_mouth
    is_skin_excl = any(k in mn for k in ("手套", "腿环", "腿環", "腿饰", "腿飾", "鞋", "袜", "襪"))
    is_skin = is_face or (
        (not is_skin_excl) and any(k in mn for k in ("肌", "皮肤", "脖子", "手", "腿", "脚", "足", "skin", "leg", "arm", "bare"))
    )
    # Include Japanese 髪 (U+9AEA), Traditional 髮 (U+9AEE), and Simplified 发 (U+53D1)!
    is_hair = any(k in mn for k in ("髪", "髮", "发", "毛", "hair", "bang"))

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
        from blender_studio.look_style import is_witness_noir as _is_w_em
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = (1.12 if _is_w_em() else 0.96) if is_eye else (0.98 if _is_w_em() else 0.90)
        em.location = (420, 120)
        nt.links.new(base_col_out, em.inputs["Color"])
        final_shader = em.outputs["Emission"]
    else:
        # Branch cleanly on look style (`sunlit_anime` vs `witness_noir`) so the original look is NEVER overwritten!
        from blender_studio.look_style import is_witness_noir
        _witness = is_witness_noir()

        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        diff.inputs["Roughness"].default_value = 0.15 if _witness else 0.0
        diff.location = (-560, -180)

        s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
        s2rgb.location = (-360, -180)
        nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])

        bw = nt.nodes.new("ShaderNodeRGBToBW")
        bw.location = (-180, -260)
        nt.links.new(s2rgb.outputs["Color"], bw.inputs["Color"])

        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (60, -260)
        elts = ramp.color_ramp.elements
        if not _witness:
            # ORIGINAL `sunlit_anime` 2-Tone HoYoverse Cel Ramp (100% preserved!)
            if is_face:
                elts[0].position = 0.34
                elts[0].color = (0.85, 0.67, 0.64, 1.0)
                elts[1].position = 0.45
                elts[1].color = (1.04, 0.99, 0.96, 1.0)
            elif is_skin:
                elts[0].position = 0.36
                elts[0].color = (0.80, 0.59, 0.56, 1.0)
                elts[1].position = 0.46
                elts[1].color = (1.04, 0.98, 0.94, 1.0)
            elif is_hair:
                elts[0].position = 0.36
                elts[0].color = (0.48, 0.40, 0.58, 1.0)
                elts[1].position = 0.45
                elts[1].color = (1.06, 1.03, 1.00, 1.0)
            else:
                elts[0].position = 0.35
                elts[0].color = (0.46, 0.48, 0.63, 1.0)
                elts[1].position = 0.44
                elts[1].color = (1.06, 1.03, 1.00, 1.0)
            nt.links.new(bw.outputs["Val"], ramp.inputs["Fac"])

            mul = nt.nodes.new("ShaderNodeMix")
            mul.data_type = "RGBA"
            mul.blend_type = "MULTIPLY"
            mul.inputs["Factor"].default_value = 1.0
            mul.location = (380, 120)
            nt.links.new(base_col_out, mul.inputs["A"])
            nt.links.new(ramp.outputs["Color"], mul.inputs["B"])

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
            rim_add.location = (540, 80)
            rim_str = 0.16 if is_face else (0.22 if is_skin else (0.42 if is_hair else 0.30))
            rim_mul = nt.nodes.new("ShaderNodeMath")
            rim_mul.operation = "MULTIPLY"
            rim_mul.inputs[1].default_value = rim_str
            rim_mul.location = (380, -420)
            nt.links.new(rim_mask.outputs["Value"], rim_mul.inputs[0])
            nt.links.new(rim_mul.outputs["Value"], rim_add.inputs["Factor"])
            nt.links.new(mul.outputs["Result"], rim_add.inputs["A"])
            rim_add.inputs["B"].default_value = (1.0, 0.93, 0.78, 1.0) if not is_hair else (1.0, 0.89, 0.72, 1.0)
        else:
            # TRUE HAND-DRAWN 2D ANIME CEL SHADER (ZERO 3D multi-light shadows, ZERO 3D nose/chin/knee blobs!)
            # Uses ONE pure directional graphic key vector `dot(N_clean, L_key)` -> `CONSTANT` 2-tone cel cut,
            # flattened 2D skin/face normals, and baked-3D-AO texture flattening so characters look 100% like
            # genuine 2D hand-drawn anime cels composited into 'The Witness' / 'K-Pop Demon Hunters' neon noir!
            # Remove unused 3D diffuse shading nodes on this branch cleanly
            nt.nodes.remove(bw)
            nt.nodes.remove(s2rgb)
            nt.nodes.remove(diff)

            # Flatten baked 3D AO/shading gradients inside imported .pmx textures while preserving warm anime blush on faces/skin!
            gam_2d = nt.nodes.new("ShaderNodeGamma")
            gam_2d.inputs["Gamma"].default_value = 0.94 if is_face else (0.92 if is_skin else (0.88 if is_hair else 0.84))
            nt.links.new(base_col_out, gam_2d.inputs["Color"])
            flat_col_out = gam_2d.outputs["Color"]

            if not is_skin and not is_hair:
                # Gently lift dark outfits so ornate gold embroidery & crisp 2D cel folds read cleanly in dark noir!
                hsv_o = nt.nodes.new("ShaderNodeHueSaturation")
                hsv_o.inputs["Saturation"].default_value = 1.10
                hsv_o.inputs["Value"].default_value = 1.24
                nt.links.new(flat_col_out, hsv_o.inputs["Color"])
                flat_col_out = hsv_o.outputs["Color"]

            geom_2d = nt.nodes.new("ShaderNodeNewGeometry")
            if is_face or is_skin:
                # Flatten Z normal completely so 3D nose, chin, eyelids, and kneecaps NEVER cast 3D shadow bumps!
                sep_n = nt.nodes.new("ShaderNodeSeparateXYZ")
                nt.links.new(geom_2d.outputs["Normal"], sep_n.inputs["Vector"])
                mul_nz = nt.nodes.new("ShaderNodeMath")
                mul_nz.operation = "MULTIPLY"
                mul_nz.inputs[1].default_value = 0.02 if is_face else 0.08
                nt.links.new(sep_n.outputs["Z"], mul_nz.inputs[0])
                cmb_n = nt.nodes.new("ShaderNodeCombineXYZ")
                nt.links.new(sep_n.outputs["X"], cmb_n.inputs["X"])
                nt.links.new(sep_n.outputs["Y"], cmb_n.inputs["Y"])
                nt.links.new(mul_nz.outputs["Value"], cmb_n.inputs["Z"])
                norm_2d = nt.nodes.new("ShaderNodeVectorMath")
                norm_2d.operation = "NORMALIZE"
                nt.links.new(cmb_n.outputs["Vector"], norm_2d.inputs[0])
                n_out = norm_2d.outputs["Vector"]
            else:
                n_out = geom_2d.outputs["Normal"]

            # ONE clean directional anime graphic key light:
            #   - For faces: camera-frontal key `(0.0, -0.95, 0.30)` so BOTH eyes, cheeks & nose stay 100% evenly
            #     lit whether the character faces left, right, or front (ZERO zombie half-face shadow patches!)
            #   - For body/hair/clothes: crisp graphic front-left-top key `(-0.42, -0.82, 0.39)`
            dot_key = nt.nodes.new("ShaderNodeVectorMath")
            dot_key.operation = "DOT_PRODUCT"
            dot_key.inputs[1].default_value = (0.0, -0.95, 0.30) if is_face else (-0.42, -0.82, 0.39)
            nt.links.new(n_out, dot_key.inputs[0])

            # Map dot product [-1, +1] -> [0, 1] for clean CONSTANT ColorRamp thresholds
            map_d = nt.nodes.new("ShaderNodeMapRange")
            map_d.inputs["From Min"].default_value = -1.0
            map_d.inputs["From Max"].default_value = 1.0
            map_d.inputs["To Min"].default_value = 0.0
            map_d.inputs["To Max"].default_value = 1.0
            nt.links.new(dot_key.outputs["Value"], map_d.inputs["Value"])

            # Pure CONSTANT 2-tone flat 2D anime cel ColorRamp (K-Pop Demon Hunters rich violet-plum shadows + luminous peach skin!)
            ramp.color_ramp.interpolation = "CONSTANT"
            if is_face:
                # Studio 2D anime face rule (ufotable / Sony K-Pop Demon Hunters):
                # 100% pure even luminous flat 2D cel skin — ZERO normal-based shadow polygons popping across cheeks/jaw!
                elts[0].position = 0.0
                elts[0].color = (1.03, 0.97, 0.94, 1.0)
                elts[1].position = 0.99
                elts[1].color = (1.03, 0.97, 0.94, 1.0)
            elif is_skin:
                # Authentic 2D anime legs/arms/hands: warm healthy idol skin tone + rosy-peach cel shadow (zero gray/dirty fingers!)
                elts[0].position = 0.0
                elts[0].color = (0.86, 0.67, 0.69, 1.0)
                elts[1].position = 0.34
                elts[1].color = (1.03, 0.96, 0.92, 1.0)
            elif is_hair:
                # Saturated electric indigo-violet shadow band for KPDH pop!
                elts[0].position = 0.0
                elts[0].color = (0.36, 0.25, 0.62, 1.0)
                elts[1].position = 0.44
                elts[1].color = (1.03, 0.98, 1.05, 1.0)
            else:
                # Rich plum-indigo shadow band on outfits
                elts[0].position = 0.0
                elts[0].color = (0.35, 0.29, 0.62, 1.0)
                elts[1].position = 0.44
                elts[1].color = (1.03, 0.99, 1.03, 1.0)
            nt.links.new(map_d.outputs["Result"], ramp.inputs["Fac"])

            mul = nt.nodes.new("ShaderNodeMix")
            mul.data_type = "RGBA"
            mul.blend_type = "MULTIPLY"
            mul.inputs["Factor"].default_value = 1.0
            mul.location = (380, 120)
            nt.links.new(flat_col_out, mul.inputs["A"])
            nt.links.new(ramp.outputs["Color"], mul.inputs["B"])
            cur_2d = mul.outputs["Result"]

            # Signature Sony 'K-Pop Demon Hunters' / 'Spider-Verse' Graphic Halftone Dot Screen-Tone inside dark shadow bands
            # (STRICTLY on outfits & hair — NEVER on skin/face so faces & legs stay 100% silky-clean 2D anime!)
            if (not is_face) and (not is_skin):
                tc_ht = nt.nodes.new("ShaderNodeTexCoord")
                vor_ht = nt.nodes.new("ShaderNodeTexVoronoi")
                vor_ht.feature = "F1"
                vor_ht.inputs["Scale"].default_value = 58.0 if is_hair else 52.0
                vor_ht.inputs["Randomness"].default_value = 0.0
                nt.links.new(tc_ht.outputs["Object"], vor_ht.inputs["Vector"])

                dot_rmp = nt.nodes.new("ShaderNodeValToRGB")
                dot_rmp.color_ramp.interpolation = "CONSTANT"
                dot_rmp.color_ramp.elements[0].position = 0.0
                dot_rmp.color_ramp.elements[0].color = (0.78, 0.68, 0.94, 1.0)
                dot_rmp.color_ramp.elements[1].position = 0.34
                dot_rmp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
                nt.links.new(vor_ht.outputs["Distance"], dot_rmp.inputs["Fac"])

                sh_mask = nt.nodes.new("ShaderNodeMath")
                sh_mask.operation = "LESS_THAN"
                sh_mask.inputs[1].default_value = 0.44
                nt.links.new(map_d.outputs["Result"], sh_mask.inputs[0])

                ht_fac = nt.nodes.new("ShaderNodeMath")
                ht_fac.operation = "MULTIPLY"
                ht_fac.inputs[1].default_value = 0.48
                nt.links.new(sh_mask.outputs["Value"], ht_fac.inputs[0])

                ht_mul = nt.nodes.new("ShaderNodeMix")
                ht_mul.data_type = "RGBA"
                ht_mul.blend_type = "MULTIPLY"
                nt.links.new(ht_fac.outputs["Value"], ht_mul.inputs["Factor"])
                nt.links.new(cur_2d, ht_mul.inputs["A"])
                nt.links.new(dot_rmp.outputs["Color"], ht_mul.inputs["B"])
                cur_2d = ht_mul.outputs["Result"]

            # Iconic flat 2D K-Pop idol anime hair highlight ribbon ("angel ring" stepped flat cel highlight on hair only!)
            if is_hair:
                sep_h = nt.nodes.new("ShaderNodeSeparateXYZ")
                nt.links.new(geom_2d.outputs["Normal"], sep_h.inputs["Vector"])
                hl_band = nt.nodes.new("ShaderNodeValToRGB")
                hl_band.color_ramp.interpolation = "CONSTANT"
                hl_band.color_ramp.elements[0].position = 0.0
                hl_band.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
                hl_band.color_ramp.elements[1].position = 0.56
                hl_band.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
                e_top = hl_band.color_ramp.elements.new(0.76)
                e_top.color = (0.0, 0.0, 0.0, 1.0)
                nt.links.new(sep_h.outputs["Z"], hl_band.inputs["Fac"])

                hl_lit = nt.nodes.new("ShaderNodeMath")
                hl_lit.operation = "GREATER_THAN"
                hl_lit.inputs[1].default_value = 0.44
                nt.links.new(map_d.outputs["Result"], hl_lit.inputs[0])

                hl_m = nt.nodes.new("ShaderNodeMath")
                hl_m.operation = "MULTIPLY"
                nt.links.new(hl_band.outputs["Color"], hl_m.inputs[0])
                nt.links.new(hl_lit.outputs["Value"], hl_m.inputs[1])

                hl_str = nt.nodes.new("ShaderNodeMath")
                hl_str.operation = "MULTIPLY"
                hl_str.inputs[1].default_value = 0.30
                nt.links.new(hl_m.outputs["Value"], hl_str.inputs[0])

                hl_add = nt.nodes.new("ShaderNodeMix")
                hl_add.data_type = "RGBA"
                hl_add.blend_type = "ADD"
                hl_add.inputs["B"].default_value = (1.0, 0.72, 0.98, 1.0)
                nt.links.new(hl_str.outputs["Value"], hl_add.inputs["Factor"])
                nt.links.new(cur_2d, hl_add.inputs["A"])
                cur_2d = hl_add.outputs["Result"]

            # Dual Bi-Color K-Pop Demon Hunters Neon Rim Sculpting:
            #   - Lit-side silhouette edge: electric hot-magenta rim `(1.0, 0.24, 0.78)`
            #   - Shadow-side silhouette edge: electric cyan rim `(0.12, 0.92, 1.0)`
            #   (0.0 on face so faces stay 100% pure 2D cel; delicate 0.11 on skin; crisp punch on hair & outfits!)
            lw = nt.nodes.new("ShaderNodeLayerWeight")
            lw.inputs["Blend"].default_value = 0.24
            lw.location = (-120, -440)
            rim_ramp = nt.nodes.new("ShaderNodeValToRGB")
            rim_ramp.color_ramp.interpolation = "CONSTANT"
            rim_ramp.location = (80, -440)
            rim_ramp.color_ramp.elements[0].position = 0.0
            rim_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
            rim_ramp.color_ramp.elements[1].position = 0.78
            rim_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
            nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Fac"])

            lit_step = nt.nodes.new("ShaderNodeMath")
            lit_step.operation = "GREATER_THAN"
            lit_step.inputs[1].default_value = 0.44
            lit_step.location = (80, -640)
            nt.links.new(map_d.outputs["Result"], lit_step.inputs[0])

            # 1) Hot-Magenta Lit-Side Rim
            rim_mask = nt.nodes.new("ShaderNodeMath")
            rim_mask.operation = "MULTIPLY"
            rim_mask.location = (260, -480)
            nt.links.new(rim_ramp.outputs["Color"], rim_mask.inputs[0])
            nt.links.new(lit_step.outputs["Value"], rim_mask.inputs[1])

            rim_mag = nt.nodes.new("ShaderNodeMix")
            rim_mag.data_type = "RGBA"
            rim_mag.blend_type = "ADD"
            rim_mag.location = (500, 80)
            rim_str_m = 0.0 if is_face else (0.11 if is_skin else (0.48 if is_hair else 0.42))
            rim_mul = nt.nodes.new("ShaderNodeMath")
            rim_mul.operation = "MULTIPLY"
            rim_mul.inputs[1].default_value = rim_str_m
            rim_mul.location = (380, -420)
            nt.links.new(rim_mask.outputs["Value"], rim_mul.inputs[0])
            nt.links.new(rim_mul.outputs["Value"], rim_mag.inputs["Factor"])
            nt.links.new(cur_2d, rim_mag.inputs["A"])
            rim_mag.inputs["B"].default_value = (1.0, 0.24, 0.78, 1.0)

            # 2) Opposing Electric-Cyan Shadow-Side Rim (signature K-Pop MV bi-color edge pop!)
            sh_rim_inv = nt.nodes.new("ShaderNodeMath")
            sh_rim_inv.operation = "SUBTRACT"
            sh_rim_inv.use_clamp = True
            sh_rim_inv.inputs[0].default_value = 1.0
            nt.links.new(lit_step.outputs["Value"], sh_rim_inv.inputs[1])

            rim_cyan_mask = nt.nodes.new("ShaderNodeMath")
            rim_cyan_mask.operation = "MULTIPLY"
            nt.links.new(rim_ramp.outputs["Color"], rim_cyan_mask.inputs[0])
            nt.links.new(sh_rim_inv.outputs["Value"], rim_cyan_mask.inputs[1])

            rim_str_c = 0.0 if is_face else (0.08 if is_skin else (0.38 if is_hair else 0.34))
            rim_mul_c = nt.nodes.new("ShaderNodeMath")
            rim_mul_c.operation = "MULTIPLY"
            rim_mul_c.inputs[1].default_value = rim_str_c
            nt.links.new(rim_cyan_mask.outputs["Value"], rim_mul_c.inputs[0])

            rim_add = nt.nodes.new("ShaderNodeMix")
            rim_add.data_type = "RGBA"
            rim_add.blend_type = "ADD"
            rim_add.location = (580, 80)
            nt.links.new(rim_mul_c.outputs["Value"], rim_add.inputs["Factor"])
            nt.links.new(rim_mag.outputs["Result"], rim_add.inputs["A"])
            rim_add.inputs["B"].default_value = (0.12, 0.92, 1.0, 1.0)

        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        em.location = (680, 100)
        nt.links.new(rim_add.outputs["Result"], em.inputs["Color"])
        final_shader = em.outputs["Emission"]

    # 5. Clean Alpha Support (honors texture alpha AND semi-transparent `mmd_material.alpha` e.g. eye-shadow overlays!)
    use_alpha = (alpha_out is not None) or (mmd_alpha < 0.99)
    if use_alpha:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        tr.location = (680, -120)
        mix_a = nt.nodes.new("ShaderNodeMixShader")
        mix_a.location = (820, 0)
        if alpha_out is not None and mmd_alpha < 0.99:
            a_mul = nt.nodes.new("ShaderNodeMath")
            a_mul.operation = "MULTIPLY"
            a_mul.inputs[1].default_value = mmd_alpha
            a_mul.location = (680, -240)
            nt.links.new(alpha_out, a_mul.inputs[0])
            nt.links.new(a_mul.outputs["Value"], mix_a.inputs["Fac"])
        elif alpha_out is not None:
            nt.links.new(alpha_out, mix_a.inputs["Fac"])
        else:
            mix_a.inputs["Fac"].default_value = mmd_alpha
        nt.links.new(tr.outputs["BSDF"], mix_a.inputs[1])
        nt.links.new(final_shader, mix_a.inputs[2])
        nt.links.new(mix_a.outputs["Shader"], out.inputs["Surface"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED" if mmd_alpha < 0.95 else "DITHERED"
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
    from blender_studio.look_style import is_witness_noir
    if is_witness_noir():
        ramp.color_ramp.interpolation = "CONSTANT"
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (*shadow_tint, 1.0)
        ramp.color_ramp.elements[1].position = min(0.90, shadow_cut * 0.72)
        ramp.color_ramp.elements[1].color = (*lit_tint, 1.0)
    else:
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

    from blender_studio.look_style import is_witness_noir
    _witness = is_witness_noir()
    eff_nscale = noise_scale if (noise_scale > 0.0 or not _witness) else 3.8
    eff_namt = noise_amount if (noise_amount > 0.0 or not _witness) else (0.0 if (emission_color and emission_strength > 0.0) else 0.12)
    if eff_nscale > 0.0 and eff_namt > 0.0:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1.8, 0.7, 1.4) if _witness else (1.0, 1.0, 1.0)
        ns = nt.nodes.new("ShaderNodeTexNoise")
        ns.inputs["Scale"].default_value = eff_nscale
        ns.inputs["Detail"].default_value = 8.0 if _witness else 5.0
        ns.inputs["Roughness"].default_value = 0.68 if _witness else 0.55
        if _witness:
            ns.inputs["Distortion"].default_value = 0.65
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], ns.inputs["Vector"])

        dark_c = tuple(max(0.0, c * (1.0 - eff_namt)) for c in color)
        light_c = tuple(min(1.0, c * (1.0 + eff_namt * (0.85 if _witness else 0.6))) for c in color)
        rmp = nt.nodes.new("ShaderNodeValToRGB")
        rmp.color_ramp.elements[0].position = 0.25
        rmp.color_ramp.elements[0].color = (*dark_c, 1.0)
        rmp.color_ramp.elements[1].position = 0.75 if _witness else 0.78
        rmp.color_ramp.elements[1].color = (*light_c, 1.0)
        nt.links.new(ns.outputs["Fac"], rmp.inputs["Fac"])
        col_out = rmp.outputs["Color"]

        if _witness:
            # Subtle flicker-free tactile bump + roughness variation (gentle low-frequency relief!)
            bmp = nt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = 0.09 if metallic < 0.5 else 0.05
            bmp.inputs["Distance"].default_value = 0.010
            nt.links.new(ns.outputs["Fac"], bmp.inputs["Height"])
            nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])

            r_map = nt.nodes.new("ShaderNodeMapRange")
            r_map.inputs["To Min"].default_value = max(0.06, roughness - 0.08)
            r_map.inputs["To Max"].default_value = min(0.95, roughness + 0.10)
            nt.links.new(ns.outputs["Fac"], r_map.inputs["Value"])
            nt.links.new(r_map.outputs["Result"], bsdf.inputs["Roughness"])

    # Built-in Cool-Indigo Anime Ambient Occlusion in corners/crevices!
    if ao_strength > 0.0:
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 16 if _witness else 8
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

    # World-space Geometry Position so separate adjacent floor slabs (GF_Left, GF_Front, GF_Right, UpperDeck)
    # share 100% seamless, continuous grout lines and marble veins!
    geom = nt.nodes.new("ShaderNodeNewGeometry")

    # 1. Soft organic marble veining (Wave + Noise distorted)
    ns = nt.nodes.new("ShaderNodeTexNoise")
    ns.inputs["Scale"].default_value = 1.35
    ns.inputs["Detail"].default_value = 6.0
    ns.inputs["Roughness"].default_value = 0.62
    ns.inputs["Distortion"].default_value = 1.4
    nt.links.new(geom.outputs["Position"], ns.inputs["Vector"])

    from blender_studio.look_style import is_witness_noir
    _witness = is_witness_noir()
    vein_ramp = nt.nodes.new("ShaderNodeValToRGB")
    vein_ramp.color_ramp.elements[0].position = 0.28
    vein_ramp.color_ramp.elements[0].color = (0.22, 0.25, 0.34, 1.0) if _witness else (0.79, 0.72, 0.63, 1.0)
    vein_ramp.color_ramp.elements[1].position = 0.70
    vein_ramp.color_ramp.elements[1].color = (0.38, 0.40, 0.50, 1.0) if _witness else (0.94, 0.89, 0.82, 1.0)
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
    nt.links.new(geom.outputs["Position"], brk.inputs["Vector"])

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
    """Switchable Studio Compositor:
      - `sunlit_anime`: Original Makoto Shinkai / anime film Fog Glow + Warm/Cool Grade (100% preserved!).
      - `witness_noir`: Love, Death + Robots 'The Witness' Anisotropic Kuwahara Oil-Brush + Dual Glare + Chromatic Aberration + Vignette."""
    from blender_studio.look_style import is_witness_noir
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()

    if not is_witness_noir():
        rl = nt.nodes.new("CompositorNodeRLayers")
        rl.location = (-400, 0)
        glare = nt.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 0.92
        glare.mix = -0.52
        glare.size = 7
        glare.location = (-120, 0)
        nt.links.new(rl.outputs["Image"], glare.inputs["Image"])

        cb = nt.nodes.new("CompositorNodeColorBalance")
        cb.correction_method = "LIFT_GAMMA_GAIN"
        cb.lift = (0.955, 0.972, 1.035)
        cb.gamma = (1.015, 1.000, 0.985)
        cb.gain = (1.075, 1.028, 0.950)
        cb.location = (160, 0)
        nt.links.new(glare.outputs["Image"], cb.inputs["Image"])

        hsv = nt.nodes.new("CompositorNodeHueSat")
        hsv.inputs["Saturation"].default_value = 1.15
        hsv.location = (420, 0)
        nt.links.new(cb.outputs["Image"], hsv.inputs["Image"])

        comp = nt.nodes.new("CompositorNodeComposite")
        comp.location = (680, 0)
        nt.links.new(hsv.outputs["Image"], comp.inputs["Image"])
        return

    # Enable Normal + Mist + Object Index passes so Kuwahara oil-brush & SOBEL architectural ink
    # apply STRICTLY to the environment (`pass_index != 1`), leaving characters 100% razor-sharp pure 2D anime!
    vl = scene.view_layers[0]
    if hasattr(vl, "use_pass_normal"):
        vl.use_pass_normal = True
    if hasattr(vl, "use_pass_mist"):
        vl.use_pass_mist = True
    if hasattr(vl, "use_pass_object_index"):
        vl.use_pass_object_index = True
    if scene.world and hasattr(scene.world, "mist_settings"):
        scene.world.mist_settings.start = 1.5
        scene.world.mist_settings.depth = 14.0
        scene.world.mist_settings.falloff = "QUADRATIC"

    rl = nt.nodes.new("CompositorNodeRLayers")
    rl.location = (-920, 0)

    # Character vs Environment isolation mask (`pass_index == 1` -> characters stay 100% pure 2D cel anime!)
    char_mask_out = None
    env_mask_out = None
    if "IndexOB" in rl.outputs:
        id_m = nt.nodes.new("CompositorNodeIDMask")
        id_m.index = 1
        id_m.use_antialiasing = True
        id_m.location = (-720, -480)
        nt.links.new(rl.outputs["IndexOB"], id_m.inputs["ID value"])
        char_mask_out = id_m.outputs["Alpha"]

        env_inv = nt.nodes.new("CompositorNodeMath")
        env_inv.operation = "SUBTRACT"
        env_inv.use_clamp = True
        env_inv.inputs[0].default_value = 1.0
        env_inv.location = (-540, -480)
        nt.links.new(id_m.outputs["Alpha"], env_inv.inputs[1])
        env_mask_out = env_inv.outputs["Value"]

    # 1. GPU-Accelerated Anisotropic Kuwahara Painterly Oil-Brush Pass (Environment ONLY — Mielgo brushwork!)
    kuw = nt.nodes.new("CompositorNodeKuwahara")
    kuw.variation = "ANISOTROPIC"
    if "Size" in kuw.inputs:
        kuw.inputs["Size"].default_value = 4.5 if kuw.inputs["Size"].type == "VALUE" else 5
    if "Uniformity" in kuw.inputs:
        kuw.inputs["Uniformity"].default_value = 6 if kuw.inputs["Uniformity"].type == "INT" else 6.0
    if "Sharpness" in kuw.inputs:
        kuw.inputs["Sharpness"].default_value = 0.80
    if "Eccentricity" in kuw.inputs:
        kuw.inputs["Eccentricity"].default_value = 1.55
    if "High Precision" in kuw.inputs:
        kuw.inputs["High Precision"].default_value = True
    kuw.location = (-680, 160)
    nt.links.new(rl.outputs["Image"], kuw.inputs["Image"])

    # Blend 44% rich painterly oil-brushwork strictly onto the environment (0% on 2D anime characters!)
    paint_mix = nt.nodes.new("CompositorNodeMixRGB")
    paint_mix.blend_type = "MIX"
    paint_mix.inputs["Fac"].default_value = 0.44
    paint_mix.location = (-440, 0)
    if env_mask_out is not None:
        k_fac = nt.nodes.new("CompositorNodeMath")
        k_fac.operation = "MULTIPLY"
        k_fac.inputs[1].default_value = 0.44
        k_fac.location = (-440, -340)
        nt.links.new(env_mask_out, k_fac.inputs[0])
        nt.links.new(k_fac.outputs["Value"], paint_mix.inputs["Fac"])
    nt.links.new(rl.outputs["Image"], paint_mix.inputs[1])
    nt.links.new(kuw.outputs["Image"], paint_mix.inputs[2])

    # 1B. SIGNATURE 'THE WITNESS' GRAPHIC-NOVEL ARCHITECTURAL INK LINEWORK (Environment ONLY — ZERO lines on characters!)
    ink_in = paint_mix.outputs["Image"]
    if "Normal" in rl.outputs:
        sob = nt.nodes.new("CompositorNodeFilter")
        sob.filter_type = "SOBEL"
        sob.inputs["Fac"].default_value = 1.0
        sob.location = (-680, -240)
        nt.links.new(rl.outputs["Normal"], sob.inputs["Image"])

        ebw = nt.nodes.new("CompositorNodeRGBToBW")
        ebw.location = (-500, -240)
        nt.links.new(sob.outputs["Image"], ebw.inputs["Image"])

        ermp = nt.nodes.new("CompositorNodeValToRGB")
        ermp.location = (-320, -240)
        ermp.color_ramp.elements[0].position = 0.34
        ermp.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
        ermp.color_ramp.elements[1].position = 0.62
        ermp.color_ramp.elements[1].color = (0.05, 0.03, 0.12, 1.0)
        nt.links.new(ebw.outputs["Val"], ermp.inputs["Fac"])

        # Fade ink lines gently in distant bokeh background using Mist pass AND zero out completely on characters!
        ink_fac_out = env_mask_out
        if "Mist" in rl.outputs:
            m_inv = nt.nodes.new("CompositorNodeMapRange")
            m_inv.use_clamp = True
            m_inv.inputs["From Min"].default_value = 0.15
            m_inv.inputs["From Max"].default_value = 0.85
            m_inv.inputs["To Min"].default_value = 0.56
            m_inv.inputs["To Max"].default_value = 0.08
            m_inv.location = (-320, -440)
            nt.links.new(rl.outputs["Mist"], m_inv.inputs["Value"])
            if env_mask_out is not None:
                i_gate = nt.nodes.new("CompositorNodeMath")
                i_gate.operation = "MULTIPLY"
                i_gate.location = (-220, -440)
                nt.links.new(m_inv.outputs["Value"], i_gate.inputs[0])
                nt.links.new(env_mask_out, i_gate.inputs[1])
                ink_fac_out = i_gate.outputs["Value"]
            else:
                ink_fac_out = m_inv.outputs["Value"]

        ink_mul = nt.nodes.new("CompositorNodeMixRGB")
        ink_mul.blend_type = "MULTIPLY"
        ink_mul.inputs["Fac"].default_value = 0.52
        ink_mul.location = (-220, 0)
        if ink_fac_out is not None:
            nt.links.new(ink_fac_out, ink_mul.inputs["Fac"])
        nt.links.new(paint_mix.outputs["Image"], ink_mul.inputs[1])
        nt.links.new(ermp.outputs["Image"], ink_mul.inputs[2])
        ink_in = ink_mul.outputs["Image"]

    # 2. Lush Cinema Neon Halation Fog Glow + Punchy K-Pop MV Anamorphic Horizontal Neon Streaks
    glare = nt.nodes.new("CompositorNodeGlare")
    glare.name = "KPDH_StageGlow"
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.threshold = 0.62
    glare.mix = -0.26
    glare.size = 9
    glare.location = (0, 0)
    nt.links.new(ink_in, glare.inputs["Image"])

    streaks = nt.nodes.new("CompositorNodeGlare")
    streaks.glare_type = "STREAKS"
    streaks.quality = "HIGH"
    streaks.streaks = 2
    streaks.angle_offset = 0.0
    streaks.threshold = 1.05
    streaks.fade = 0.91
    streaks.mix = -0.52
    streaks.location = (220, 0)
    nt.links.new(glare.outputs["Image"], streaks.inputs["Image"])

    # 3. Signature 'The Witness' / 'K-Pop Demon Hunters' Graphic Chromatic Aberration (environment ONLY — ZERO doubled face!)
    lens = nt.nodes.new("CompositorNodeLensdist")
    lens.name = "KPDH_LensDist"
    if hasattr(lens, "use_fit"):
        lens.use_fit = True
    for k in ("Distortion", "Distort"):
        if k in lens.inputs:
            lens.inputs[k].default_value = 0.0
    if "Dispersion" in lens.inputs:
        lens.inputs["Dispersion"].default_value = 0.007
    lens.location = (440, 0)
    nt.links.new(streaks.outputs["Image"], lens.inputs["Image"])

    # 3B. Composite crisp, un-dispersed 2D anime characters (`pass_index == 1`) cleanly back over the
    # painterly/bloomed/chromatic-aberrated environment so Hu Tao's face & eyes stay 100% razor-sharp with ZERO doubling!
    post_lens_out = lens.outputs["Image"]
    if char_mask_out is not None:
        char_comp = nt.nodes.new("CompositorNodeMixRGB")
        char_comp.blend_type = "MIX"
        char_comp.location = (560, 0)
        nt.links.new(char_mask_out, char_comp.inputs["Fac"])
        nt.links.new(lens.outputs["Image"], char_comp.inputs[1])
        nt.links.new(rl.outputs["Image"], char_comp.inputs[2])
        post_lens_out = char_comp.outputs["Image"]

    # 3C. Animatable Impact-Frame Exposure/Contrast Node (animated in blender_scene_fluid.py for 1-frame KPDH slapstick punch!)
    exp_node = nt.nodes.new("CompositorNodeExposure")
    exp_node.name = "KPDH_ImpactExposure"
    exp_node.inputs["Exposure"].default_value = 0.0
    exp_node.location = (620, 0)
    nt.links.new(post_lens_out, exp_node.inputs["Image"])

    # 4. Bold K-Pop Demon Hunters Split-Tone Grade (Rich Midnight-Violet/Indigo Shadows + Electric Neon Highlights!)
    cb = nt.nodes.new("CompositorNodeColorBalance")
    cb.correction_method = "LIFT_GAMMA_GAIN"
    cb.lift = (0.946, 0.934, 1.058)
    cb.gamma = (1.018, 0.990, 1.022)
    cb.gain = (1.085, 1.015, 0.965)
    cb.location = (740, 0)
    nt.links.new(exp_node.outputs["Image"], cb.inputs["Image"])

    # 5. Vibrant Neon-Pop Saturation (ZERO sharpen filter -> ZERO texture aliasing!)
    hsv = nt.nodes.new("CompositorNodeHueSat")
    hsv.inputs["Saturation"].default_value = 1.30
    hsv.inputs["Value"].default_value = 1.02
    hsv.location = (900, 0)
    nt.links.new(cb.outputs["Image"], hsv.inputs["Image"])

    # 5B. Subtle Theatrical 35mm Film Grain (unifies 2D anime cels + 3D painterly neon mall into one cohesive illustrated frame!)
    grain_tex = bpy.data.textures.get("KPDH_FilmGrain") or bpy.data.textures.new("KPDH_FilmGrain", type="NOISE")
    grain_node = nt.nodes.new("CompositorNodeTexture")
    grain_node.texture = grain_tex
    grain_node.location = (900, -240)
    grain_mix = nt.nodes.new("CompositorNodeMixRGB")
    grain_mix.blend_type = "OVERLAY"
    grain_mix.inputs["Fac"].default_value = 0.042
    grain_mix.location = (1040, 0)
    nt.links.new(hsv.outputs["Image"], grain_mix.inputs[1])
    nt.links.new(grain_node.outputs["Color"], grain_mix.inputs[2])

    # 6. Theatrical Cinema Vignette (Blender 4.5 socket API: Size on EllipseMask & Blur -> silky smooth, ZERO center oval!)
    em = nt.nodes.new("CompositorNodeEllipseMask")
    if "Size" in em.inputs:
        em.inputs["Size"].default_value = (0.90, 0.92)
    else:
        em.width = 0.90
        em.height = 0.92
    em.location = (780, -340)
    blur = nt.nodes.new("CompositorNodeBlur")
    blur.filter_type = "GAUSS"
    if "Size" in blur.inputs:
        blur.inputs["Size"].default_value = (320, 320)
    else:
        blur.use_relative = True
        blur.factor_x = 28.0
        blur.factor_y = 28.0
    blur.location = (980, -340)
    nt.links.new(em.outputs["Mask"], blur.inputs["Image"])

    vig = nt.nodes.new("CompositorNodeMixRGB")
    vig.blend_type = "MULTIPLY"
    vig.inputs["Fac"].default_value = 0.34
    vig.location = (1200, 0)
    nt.links.new(grain_mix.outputs["Image"], vig.inputs[1])
    nt.links.new(blur.outputs["Image"], vig.inputs[2])

    comp = nt.nodes.new("CompositorNodeComposite")
    comp.location = (1400, 0)
    nt.links.new(vig.outputs["Image"], comp.inputs["Image"])
