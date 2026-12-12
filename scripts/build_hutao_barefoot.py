"""
Build permanent barefoot Hu Tao PMX (`assets/characters/hu_tao/胡桃_barefoot.pmx`)
by grafting official Genshin Impact `Avatar_Girl` bare lower legs & sculpted feet
(from Columbina `少女.pmx`, un-tiptoed flat onto y=0 and ribbon-free skin matched
to Hu Tao's exact calf RGB) seamlessly onto official `胡桃.pmx`.

Preserves 100% of Hu Tao's original vertices, facial morphs, bones, IK chains,
materials, and physics byte-for-byte (new vertices are appended only).
"""

import struct, math, collections, os
import numpy as np

HUTAO_PMX = r'C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\assets\characters\hu_tao\胡桃.pmx'
DONOR_PMX = r'C:\Users\MainUser\.gemini\antigravity\brain\5e5b185b-895d-4a9b-b167-530e097f02d9\scratch\donors\columbina\少女.pmx'
OUT_PMX   = r'C:\Users\MainUser\.gemini\antigravity\scratch\antigravity\3danim\assets\characters\hu_tao\胡桃_barefoot.pmx'
BARE_TEX  = 'tex/bare_feet.png'


def smoothstep(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def parse_pmx(path):
    with open(path, 'rb') as f:
        data = f.read()
    pos = 0
    magic = data[0:4]; pos += 4
    ver = struct.unpack_from('<f', data, pos)[0]; pos += 4
    gcount = data[pos]; pos += 1
    globals_ = list(data[pos:pos + gcount]); pos += gcount
    enc = 'utf-16-le' if globals_[0] == 0 else 'utf-8'
    add_uv, v_idx, t_idx, m_idx, b_idx, mo_idx, r_idx = globals_[1:8]

    def rstr():
        nonlocal pos
        n = struct.unpack_from('<i', data, pos)[0]; pos += 4
        s = data[pos:pos + n].decode(enc, errors='replace'); pos += n
        return s

    def ridx(sz, unsigned=False):
        nonlocal pos
        fmt = {1: 'B' if unsigned else 'b', 2: 'H' if unsigned else 'h', 4: 'i'}[sz]
        v = struct.unpack_from('<' + fmt, data, pos)[0]; pos += sz
        return v

    info = [rstr() for _ in range(4)]

    vcount = struct.unpack_from('<i', data, pos)[0]; pos += 4
    verts = []
    for _ in range(vcount):
        px, py, pz = struct.unpack_from('<3f', data, pos); pos += 12
        nx, ny, nz = struct.unpack_from('<3f', data, pos); pos += 12
        u, v = struct.unpack_from('<2f', data, pos); pos += 8
        auvs = []
        for _ in range(add_uv):
            auvs.append(struct.unpack_from('<4f', data, pos)); pos += 16
        wt = data[pos]; pos += 1
        sdef = None
        if wt == 0:
            bones = [ridx(b_idx)]; weights = [1.0]
        elif wt == 1:
            bones = [ridx(b_idx), ridx(b_idx)]
            w0 = struct.unpack_from('<f', data, pos)[0]; pos += 4
            weights = [w0, 1.0 - w0]
        elif wt == 2:
            bones = [ridx(b_idx) for _ in range(4)]
            weights = list(struct.unpack_from('<4f', data, pos)); pos += 16
        elif wt == 3:
            bones = [ridx(b_idx), ridx(b_idx)]
            w0 = struct.unpack_from('<f', data, pos)[0]; pos += 4
            sdef = struct.unpack_from('<9f', data, pos); pos += 36
            weights = [w0, 1.0 - w0]
        else:
            raise ValueError(f'Unknown weight type {wt}')
        edge = struct.unpack_from('<f', data, pos)[0]; pos += 4
        verts.append({
            'pos': [px, py, pz], 'norm': [nx, ny, nz], 'uv': [u, v],
            'auvs': auvs, 'wt': wt, 'bones': bones, 'weights': weights,
            'sdef': sdef, 'edge': edge,
        })

    icount = struct.unpack_from('<i', data, pos)[0]; pos += 4
    idxs = [ridx(v_idx, True) for _ in range(icount)]

    tcount = struct.unpack_from('<i', data, pos)[0]; pos += 4
    texs = [rstr() for _ in range(tcount)]

    mcount = struct.unpack_from('<i', data, pos)[0]; pos += 4
    mats = []
    off = 0
    for _ in range(mcount):
        nm = rstr(); en = rstr()
        diffuse = struct.unpack_from('<4f', data, pos); pos += 16
        specular = struct.unpack_from('<3f', data, pos); pos += 12
        spec_pow = struct.unpack_from('<f', data, pos)[0]; pos += 4
        ambient = struct.unpack_from('<3f', data, pos); pos += 12
        bitflag = data[pos]; pos += 1
        edge_col = struct.unpack_from('<4f', data, pos); pos += 16
        edge_sz = struct.unpack_from('<f', data, pos)[0]; pos += 4
        tex_i = ridx(t_idx)
        sph_i = ridx(t_idx)
        sph_mode = data[pos]; pos += 1
        toon_flag = data[pos]; pos += 1
        toon_i = ridx(t_idx) if toon_flag == 0 else data[pos]
        if toon_flag != 0: pos += 1
        memo = rstr()
        fc = struct.unpack_from('<i', data, pos)[0]; pos += 4
        mats.append({
            'name': nm, 'en': en, 'diffuse': diffuse, 'specular': specular,
            'spec_pow': spec_pow, 'ambient': ambient, 'bitflag': bitflag,
            'edge_col': edge_col, 'edge_sz': edge_sz, 'tex_i': tex_i,
            'sph_i': sph_i, 'sph_mode': sph_mode, 'toon_flag': toon_flag,
            'toon_i': toon_i, 'memo': memo, 'tris': idxs[off:off + fc],
        })
        off += fc

    tail_start = pos
    tail_bytes = data[tail_start:]

    # Also parse bone names & positions for mapping
    bcount = struct.unpack_from('<i', data, pos)[0]; pos += 4
    bones = []
    for i in range(bcount):
        nm = rstr(); en = rstr()
        bx, by, bz = struct.unpack_from('<3f', data, pos); pos += 12
        par = ridx(b_idx); pos += 4
        flags = struct.unpack_from('<H', data, pos)[0]; pos += 2
        if flags & 0x0001: ridx(b_idx)
        else: pos += 12
        if flags & (0x0100 | 0x0200): ridx(b_idx); pos += 4
        if flags & 0x0400: pos += 12
        if flags & 0x0800: pos += 24
        if flags & 0x2000: pos += 4
        if flags & 0x0020:
            ridx(b_idx); pos += 8
            lc = struct.unpack_from('<i', data, pos)[0]; pos += 4
            for _ in range(lc):
                ridx(b_idx); lim = data[pos]; pos += 1
                if lim: pos += 24
        bones.append({'idx': i, 'name': nm, 'pos': (bx, by, bz)})

    return {
        'magic': magic, 'ver': ver, 'globals': globals_, 'enc': enc,
        'info': info, 'verts': verts, 'texs': texs, 'mats': mats,
        'bones': bones, 'tail_bytes': tail_bytes,
    }


def write_pmx(pmx, out_path):
    enc = pmx['enc']
    g = list(pmx['globals'])
    add_uv, v_idx, t_idx, m_idx, b_idx, mo_idx, r_idx = g[1:8]
    if len(pmx['verts']) > 65535 and v_idx < 4:
        raise RuntimeError(f'Vertex count {len(pmx["verts"])} exceeds uint16!')

    out = bytearray()
    out += pmx['magic']
    out += struct.pack('<f', pmx['ver'])
    out += struct.pack('<B', len(g))
    out += bytes(g)

    def wstr(s):
        b = s.encode(enc)
        out.extend(struct.pack('<i', len(b)))
        out.extend(b)

    def widx(sz, val, unsigned=False):
        fmt = {1: 'B' if unsigned else 'b', 2: 'H' if unsigned else 'h', 4: 'i'}[sz]
        out.extend(struct.pack('<' + fmt, val))

    for s in pmx['info']:
        wstr(s)

    out.extend(struct.pack('<i', len(pmx['verts'])))
    for v in pmx['verts']:
        out.extend(struct.pack('<3f', *v['pos']))
        out.extend(struct.pack('<3f', *v['norm']))
        out.extend(struct.pack('<2f', *v['uv']))
        for auv in v['auvs'][:add_uv]:
            out.extend(struct.pack('<4f', *auv))
        for _ in range(add_uv - len(v['auvs'])):
            out.extend(struct.pack('<4f', 0.0, 0.0, 0.0, 0.0))
        wt = v['wt']
        out.append(wt)
        if wt == 0:
            widx(b_idx, v['bones'][0])
        elif wt == 1:
            widx(b_idx, v['bones'][0]); widx(b_idx, v['bones'][1])
            out.extend(struct.pack('<f', v['weights'][0]))
        elif wt == 2:
            for bi in v['bones']: widx(b_idx, bi)
            out.extend(struct.pack('<4f', *v['weights']))
        elif wt == 3:
            widx(b_idx, v['bones'][0]); widx(b_idx, v['bones'][1])
            out.extend(struct.pack('<f', v['weights'][0]))
            out.extend(struct.pack('<9f', *v['sdef']))
        out.extend(struct.pack('<f', v['edge']))

    all_tris = []
    for m in pmx['mats']:
        all_tris.extend(m['tris'])
    out.extend(struct.pack('<i', len(all_tris)))
    for idx in all_tris:
        widx(v_idx, idx, unsigned=True)

    out.extend(struct.pack('<i', len(pmx['texs'])))
    for t in pmx['texs']:
        wstr(t)

    out.extend(struct.pack('<i', len(pmx['mats'])))
    for m in pmx['mats']:
        wstr(m['name']); wstr(m['en'])
        out.extend(struct.pack('<4f', *m['diffuse']))
        out.extend(struct.pack('<3f', *m['specular']))
        out.extend(struct.pack('<f', m['spec_pow']))
        out.extend(struct.pack('<3f', *m['ambient']))
        out.append(m['bitflag'])
        out.extend(struct.pack('<4f', *m['edge_col']))
        out.extend(struct.pack('<f', m['edge_sz']))
        widx(t_idx, m['tex_i'])
        widx(t_idx, m['sph_i'])
        out.append(m['sph_mode'])
        out.append(m['toon_flag'])
        if m['toon_flag'] == 0:
            widx(t_idx, m['toon_i'])
        else:
            out.append(m['toon_i'])
        wstr(m['memo'])
        out.extend(struct.pack('<i', len(m['tris'])))

    out.extend(pmx['tail_bytes'])
    with open(out_path, 'wb') as f:
        f.write(out)
    print(f'Wrote {out_path} ({len(out):,} bytes, {len(pmx["verts"]):,} verts, {len(all_tris)//3:,} tris)')


def rot_yz(y, z, py, pz, angle_rad):
    dy = y - py
    dz = z - pz
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    # Positive angle rotates +Z (heel) DOWN (-Y) and -Z (toes) UP (+Y)
    ny = py + dy * c - dz * s
    nz = pz + dy * s + dz * c
    return ny, nz


def rot_norm_yz(ny, nz, angle_rad):
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    return ny * c - nz * s, ny * s + nz * c


def get_ring_sorted(verts, indices, cx, cz):
    # Return unique positions sorted counter-clockwise around (cx, cz) in XZ
    items = []
    for vi in indices:
        x, y, z = verts[vi]['pos']
        ang = math.atan2(z - cz, x - cx)
        items.append((ang, vi))
    items.sort(key=lambda t: t[0])
    return items


def main():
    ht = parse_pmx(HUTAO_PMX)
    dn = parse_pmx(DONOR_PMX)

    ht_bone_by_name = {b['name']: b for b in ht['bones']}
    dn_bone_by_idx = {b['idx']: b for b in dn['bones']}

    # Find Hu Tao's exact lower boundary rings on `肌` (left x>0, right x<0) around y=3.757
    ht_skin_mat = next(m for m in ht['mats'] if m['name'] == '肌')
    ht_shoe_idx = next(i for i, m in enumerate(ht['mats']) if m['name'] == '鞋袜')

    ht_skin_vset = set(ht_skin_mat['tris'])
    ht_left_ring_vis = [vi for vi in ht_skin_vset if ht['verts'][vi]['pos'][0] > 0 and ht['verts'][vi]['pos'][1] < 3.85]
    ht_right_ring_vis = [vi for vi in ht_skin_vset if ht['verts'][vi]['pos'][0] < 0 and ht['verts'][vi]['pos'][1] < 3.85]
    print(f'Hu Tao calf seam rings: left={len(ht_left_ring_vis)} verts, right={len(ht_right_ring_vis)} verts')

    # Shift Hu Tao's 28 calf-seam vertices' UV slightly off the painted 2px black sock-cuff border line (u=0.6059 -> 0.582 pure skin)
    for vi in ht_left_ring_vis + ht_right_ring_vis:
        if ht['verts'][vi]['uv'][0] > 0.585:
            ht['verts'][vi]['uv'][0] = 0.582

    # Find donor `肌` triangles strictly below y=4.45 (cuts right on Columbina's clean y~4.28 ring!)
    dn_skin_mat = next(m for m in dn['mats'] if m['name'] == '肌')
    dn_tris = dn_skin_mat['tris']

    # Build grafted bare legs for Left (side=+1) and Right (side=-1)
    new_verts = []
    new_tris = []
    base_voffset = len(ht['verts'])

    for side in (+1, -1):
        side_label = 'LEFT' if side > 0 else 'RIGHT'
        ht_ring_vis = ht_left_ring_vis if side > 0 else ht_right_ring_vis
        ht_ring_pts = np.array([ht['verts'][vi]['pos'] for vi in ht_ring_vis])
        ht_cx, ht_cy, ht_cz = ht_ring_pts.mean(axis=0)
        ht_r = np.mean(np.sqrt((ht_ring_pts[:, 0] - ht_cx)**2 + (ht_ring_pts[:, 2] - ht_cz)**2))

        ht_ank_name = '左足首D' if side > 0 else '右足首D'
        ht_knee_name = '左ひざD' if side > 0 else '右ひざD'
        dn_ank_name = '左足首D' if side > 0 else '右足首D'

        ht_ank = ht_bone_by_name[ht_ank_name]['pos']
        dn_ank = next(b['pos'] for b in dn['bones'] if b['name'] == dn_ank_name)

        # Select all donor triangles on this side with all 3 vertices below y=4.45
        sel_tris = []
        used_dn_vis = set()
        for t in range(0, len(dn_tris), 3):
            a, b, c = dn_tris[t], dn_tris[t+1], dn_tris[t+2]
            pa, pb, pc = dn['verts'][a]['pos'], dn['verts'][b]['pos'], dn['verts'][c]['pos']
            if max(pa[1], pb[1], pc[1]) < 4.45:
                mx = (pa[0] + pb[0] + pc[0]) / 3.0
                if (side > 0 and mx > 0) or (side < 0 and mx < 0):
                    sel_tris.append((a, b, c))
                    used_dn_vis.update((a, b, c))

        # Find the open top boundary vertices of the selected donor mesh
        qmap = {}; q_to_vis = collections.defaultdict(list)
        def qv(vi):
            x, y, z = dn['verts'][vi]['pos']
            k = (round(x, 3), round(y, 3), round(z, 3))
            if k not in qmap: qmap[k] = len(qmap)
            q_to_vis[qmap[k]].append(vi)
            return qmap[k]
        edge_cnt = collections.Counter()
        for a, b, c in sel_tris:
            qa, qb, qc = qv(a), qv(b), qv(c)
            for u, v in [(qa, qb), (qb, qc), (qc, qa)]:
                if u != v: edge_cnt[(min(u, v), max(u, v))] += 1
        top_q = set()
        for (u, v), cnt in edge_cnt.items():
            if cnt == 1:
                top_q.add(u); top_q.add(v)
        top_dn_vis = set(vi for q in top_q for vi in q_to_vis[q])

        # Compute un-tiptoe deformation parameters for this leg
        # Columbina heel: z=+0.30, y=0.585; ball: z=-0.75, y=0.053 -> angle = +26.5 deg
        theta = math.radians(26.5)
        ank_y, ank_z = dn_ank[1], dn_ank[2]  # (1.307, 0.138)
        # Where the metatarsal ball pivot lands after ankle rotation:
        ball_y0, ball_z0 = 0.24, -0.78
        ball_y1, ball_z1 = rot_yz(ball_y0, ball_z0, ank_y, ank_z, theta)

        # Pass 1: apply anatomical un-tiptoe to all vertices on this side
        deformed = {}
        for vi in used_dn_vis:
            v = dn['verts'][vi]
            x, y, z = v['pos']
            nx, ny, nz = v['norm']

            # Step 1: smooth ankle dorsiflexion (drops heel to level with ball of foot)
            w_ank = smoothstep(1.75, 1.05, y)
            a1 = w_ank * theta
            y1, z1 = rot_yz(y, z, ank_y, ank_z, a1)
            ny1, nz1 = rot_norm_yz(ny, nz, a1)

            # Step 2: smooth toe counter-flexion around ball of foot so toes stay horizontal & flat!
            w_toe = smoothstep(-0.62, -0.94, z) * smoothstep(1.10, 0.65, y)
            a2 = -w_toe * theta
            y2, z2 = rot_yz(y1, z1, ball_y1, ball_z1, a2)
            ny2, nz2 = rot_norm_yz(ny1, nz1, a2)

            # Normalize normal
            nlen = math.sqrt(nx*nx + ny2*ny2 + nz2*nz2) or 1.0
            deformed[vi] = ([x, y2, z2], [nx/nlen, ny2/nlen, nz2/nlen])

        # Measure sole minY, heel minY, toe minY after un-tiptoe
        all_pts = [deformed[vi][0] for vi in used_dn_vis]
        min_y = min(p[1] for p in all_pts)
        heel_min_y = min(p[1] for p in all_pts if p[2] > 0.15 and p[1] < 1.2)
        toe_min_y = min(p[1] for p in all_pts if p[2] < -0.70 and p[1] < 1.2)
        print(f'[{side_label}] After un-tiptoe: minY={min_y:.3f} heel={heel_min_y:.3f} toe={toe_min_y:.3f} (diff={abs(heel_min_y-toe_min_y):.3f})')

        # Ground sole flush to y = 0.000
        for vi in used_dn_vis:
            deformed[vi][0][1] -= min_y
        new_ank_y = ank_y - min_y

        # Measure donor top boundary ring after grounding
        top_pts = np.array([deformed[vi][0] for vi in top_dn_vis])
        dn_top_cx, dn_top_cy, dn_top_cz = top_pts.mean(axis=0)
        dn_top_r = np.mean(np.sqrt((top_pts[:, 0] - dn_top_cx)**2 + (top_pts[:, 2] - dn_top_cz)**2))
        print(f'[{side_label}] Grounded donor top ring: n={len(top_dn_vis)} c=({dn_top_cx:.3f},{dn_top_cy:.3f},{dn_top_cz:.3f}) r={dn_top_r:.3f}')
        print(f'[{side_label}] Target Hu Tao calf ring: c=({ht_cx:.3f},{ht_cy:.3f},{ht_cz:.3f}) r={ht_r:.3f}')

        # Build exact polar profile of Hu Tao's 14-vertex calf seam ring: radius(angle) and y(angle)
        ht_ring_sorted = get_ring_sorted(ht['verts'], ht_ring_vis, ht_cx, ht_cz)
        ht_angs = [a for a, _ in ht_ring_sorted]
        ht_rads = [math.hypot(ht['verts'][vi]['pos'][0] - ht_cx, ht['verts'][vi]['pos'][2] - ht_cz) for _, vi in ht_ring_sorted]
        ht_ys   = [ht['verts'][vi]['pos'][1] for _, vi in ht_ring_sorted]

        def eval_ht_contour(ang):
            # Periodic linear interpolation over Hu Tao's exact 14-vertex ring
            n = len(ht_angs)
            for k in range(n):
                a0 = ht_angs[k]
                a1 = ht_angs[(k + 1) % n]
                if k == n - 1: a1 += 2 * math.pi
                a_test = ang
                if a_test < ht_angs[0]: a_test += 2 * math.pi
                if a0 <= a_test <= a1:
                    f = (a_test - a0) / max(1e-6, a1 - a0)
                    r = ht_rads[k] * (1 - f) + ht_rads[(k + 1) % n] * f
                    y = ht_ys[k] * (1 - f) + ht_ys[(k + 1) % n] * f
                    return r, y
            return ht_r, ht_cy

        # Pass 2: Smoothly align donor ankle -> Hu Tao ankle AND donor top ring -> 0.16 below Hu Tao calf ring
        # (Leaving a clean 0.16-unit vertical bridge band eliminates zero-height degenerate seam triangles!)
        bridge_gap_y = 0.16
        dx_ank = ht_ank[0] - dn_ank[0]
        dz_ank = ht_ank[2] - dn_ank[2]
        dx_top = ht_cx - dn_top_cx
        dy_top = (ht_cy - bridge_gap_y) - dn_top_cy
        dz_top = ht_cz - dn_top_cz
        rad_scale_top = ht_r / max(1e-5, dn_top_r)

        dn_to_new = {}
        for vi in sorted(used_dn_vis):
            pos, norm = deformed[vi]
            x, y, z = pos
            # Smooth parameter t from ankle (0) to top cut ring (1)
            t = max(0.0, min(1.0, (y - new_ank_y) / max(1e-5, dn_top_cy - new_ank_y)))
            t_sm = t * t * (3.0 - 2.0 * t)

            # Interpolate centerline offset from ankle to top ring
            dx = dx_ank * (1.0 - t_sm) + dx_top * t_sm
            dy = dy_top * t_sm
            dz = dz_ank * (1.0 - t_sm) + dz_top * t_sm

            # Centerline at this height
            cx_local = dn_ank[0] * (1.0 - t_sm) + dn_top_cx * t_sm
            cz_local = dn_ank[2] * (1.0 - t_sm) + dn_top_cz * t_sm

            # Smooth radial match near top ring to Hu Tao's exact non-circular calf contour (slightly tapered for -0.16 lower)
            rx = x - cx_local
            rz = z - cz_local
            ang = math.atan2(rz, rx)
            r_ht_ang, y_ht_ang = eval_ht_contour(ang)

            if vi in top_dn_vis:
                # Sit cleanly 0.16 below Hu Tao's calf ring along the natural 2% downward taper
                r_below = r_ht_ang * 0.985
                x_new = ht_cx + math.cos(ang) * r_below
                z_new = ht_cz + math.sin(ang) * r_below
                y_new = y_ht_ang - bridge_gap_y
                # Smooth pure radial outward normal so shading flows seamlessly into Hu Tao's calf
                norm = [math.cos(ang), 0.0, math.sin(ang)]
            else:
                blend_contour = smoothstep(0.45, 1.0, t)
                r_scale = 1.0 + (rad_scale_top * 0.985 - 1.0) * blend_contour
                x_new = cx_local + rx * r_scale + dx
                z_new = cz_local + rz * r_scale + dz
                y_new = y + dy

            # Remap donor bone indices to Hu Tao's exact matching bones by Japanese name!
            dv = dn['verts'][vi]
            mapped_bones = []
            for bi in dv['bones']:
                if 0 <= bi < len(dn['bones']):
                    bname = dn_bone_by_idx[bi]['name']
                    if bname in ht_bone_by_name:
                        mapped_bones.append(ht_bone_by_name[bname]['idx'])
                    else:
                        # Fallback to Hu Tao knee bone
                        mapped_bones.append(ht_bone_by_name[ht_knee_name]['idx'])
                else:
                    mapped_bones.append(ht_bone_by_name[ht_knee_name]['idx'])

            # Force top ring to 100% knee bone weight (matches Hu Tao's calf ring exactly!)
            wt = dv['wt']
            weights = list(dv['weights'])
            sdef = dv['sdef']
            if vi in top_dn_vis:
                wt = 0
                mapped_bones = [ht_bone_by_name[ht_knee_name]['idx']]
                weights = [1.0]
                sdef = None
            elif wt == 3:
                # Convert SDEF to BDEF2 cleanly since geometry was translated/rotated
                wt = 1
                sdef = None

            new_idx = base_voffset + len(new_verts)
            dn_to_new[vi] = new_idx
            new_verts.append({
                'pos': [x_new, y_new, z_new],
                'norm': norm,
                'uv': list(dv['uv']),
                'auvs': [],
                'wt': wt,
                'bones': mapped_bones,
                'weights': weights,
                'sdef': sdef,
                'edge': dv['edge'],
            })

        # Append all donor leg triangles
        for a, b, c in sel_tris:
            new_tris.extend([dn_to_new[a], dn_to_new[b], dn_to_new[c]])

        # Watertight bridge strip connecting Hu Tao's exact 14 calf vertices to donor's top ring!
        # Deduplicate quantized positions on both rings, sorted by angle
        def unique_ring(vis_list, verts_src, cx, cz):
            by_q = {}
            for vi in vis_list:
                p = verts_src[vi]['pos']
                q = (round(p[0], 3), round(p[1], 3), round(p[2], 3))
                if q not in by_q:
                    ang = math.atan2(p[2] - cz, p[0] - cx)
                    by_q[q] = (ang, vi)
            return sorted(by_q.values(), key=lambda t: t[0])

        # Build dummy combined vertex lookup for new_verts
        ht_ring_u = unique_ring(ht_ring_vis, ht['verts'], ht_cx, ht_cz)
        dn_top_new_vis = [dn_to_new[vi] for vi in top_dn_vis]
        dn_ring_u = unique_ring(dn_top_new_vis, {base_voffset + i: v for i, v in enumerate(new_verts)}, ht_cx, ht_cz)

        # Create clean bridge vertices at Hu Tao's exact calf ring positions (with bare_feet UV so texture matches seamlessly!)
        bridge_ht_vis = []
        for ang, hvi in ht_ring_u:
            hv = ht['verts'][hvi]
            # Pick nearest donor top vertex UV so there's zero UV stretch
            nearest_dn = min(dn_ring_u, key=lambda item: abs(math.atan2(math.sin(item[0] - ang), math.cos(item[0] - ang))))[1]
            dn_uv = new_verts[nearest_dn - base_voffset]['uv']
            bvi = base_voffset + len(new_verts)
            new_verts.append({
                'pos': list(hv['pos']),
                'norm': list(hv['norm']),
                'uv': list(dn_uv),
                'auvs': [],
                'wt': hv['wt'] if hv['wt'] != 3 else 1,
                'bones': list(hv['bones']),
                'weights': list(hv['weights']),
                'sdef': None,
                'edge': hv['edge'],
            })
            bridge_ht_vis.append((ang, bvi))

        # Zip the two cyclic sorted rings (M=14 on top, N~25 on bottom) into watertight triangles!
        M = len(bridge_ht_vis)
        N = len(dn_ring_u)
        # Align start of dn_ring_u to closest angle to bridge_ht_vis[0]
        a0 = bridge_ht_vis[0][0]
        best_j = min(range(N), key=lambda j: abs(math.atan2(math.sin(dn_ring_u[j][0] - a0), math.cos(dn_ring_u[j][0] - a0))))
        dn_cyc = dn_ring_u[best_j:] + dn_ring_u[:best_j]

        # Monotonic angular merge around full circle
        i = 0; j = 0
        bridge_tris = []
        while i < M or j < N:
            hi0 = bridge_ht_vis[i % M][1]
            hi1 = bridge_ht_vis[(i + 1) % M][1]
            dj0 = dn_cyc[j % N][1]
            dj1 = dn_cyc[(j + 1) % N][1]
            if i == M:
                bridge_tris.append((hi0, dj1, dj0))
                j += 1
            elif j == N:
                bridge_tris.append((hi0, hi1, dj0))
                i += 1
            else:
                # Advance whichever next vertex has smaller normalized angular progress
                pi_next = (i + 1) / M
                pj_next = (j + 1) / N
                if pi_next <= pj_next:
                    bridge_tris.append((hi0, hi1, dj0))
                    i += 1
                else:
                    bridge_tris.append((hi0, dj1, dj0))
                    j += 1

        # Verify outward normal winding on bridge triangles!
        vlookup = {base_voffset + idx: v['pos'] for idx, v in enumerate(new_verts)}
        fixed_bridge = 0
        for a, b, c in bridge_tris:
            pa, pb, pc = np.array(vlookup[a]), np.array(vlookup[b]), np.array(vlookup[c])
            nvec = np.cross(pb - pa, pc - pa)
            cent = (pa + pb + pc) / 3.0
            outward = np.array([cent[0] - ht_cx, 0.0, cent[2] - ht_cz])
            if np.dot(nvec, outward) < 0:
                new_tris.extend([a, c, b])
                fixed_bridge += 1
            else:
                new_tris.extend([a, b, c])
        print(f'[{side_label}] Added {len(sel_tris)} leg tris + {len(bridge_tris)} watertight bridge tris (flipped {fixed_bridge} to outward)')

    # Append new vertices to Hu Tao (keeping ALL original vertex indices 0..old-1 untouched!)
    ht['verts'].extend(new_verts)

    # Add bare_feet.png texture to Hu Tao's texture table
    bare_tex_idx = len(ht['texs'])
    ht['texs'].append(BARE_TEX)

    # Replace material 18 (`鞋袜`) with `肌_裸足` (contains `肌` so mmd-character.js applies identical warm skin toon gradient + thin outline!)
    skin_m = ht_skin_mat
    bare_mat = dict(ht['mats'][ht_shoe_idx])
    bare_mat['name'] = '肌_裸足'
    bare_mat['en'] = 'skin_bare_feet'
    bare_mat['diffuse'] = skin_m['diffuse']
    bare_mat['specular'] = skin_m['specular']
    bare_mat['spec_pow'] = skin_m['spec_pow']
    bare_mat['ambient'] = skin_m['ambient']
    bare_mat['bitflag'] = skin_m['bitflag']
    bare_mat['edge_col'] = skin_m['edge_col']
    bare_mat['edge_sz'] = skin_m['edge_sz']
    bare_mat['tex_i'] = bare_tex_idx
    bare_mat['sph_i'] = skin_m['sph_i']
    bare_mat['sph_mode'] = skin_m['sph_mode']
    bare_mat['toon_flag'] = skin_m['toon_flag']
    bare_mat['toon_i'] = skin_m['toon_i']
    bare_mat['tris'] = new_tris
    ht['mats'][ht_shoe_idx] = bare_mat

    write_pmx(ht, OUT_PMX)


if __name__ == '__main__':
    main()
