#!/usr/bin/env python3
"""Turn TORO.DVS into the kitten of Koneko.blend.

  kitten_build.py Koneko.blend TORO.DVS TORO01.GIM TORO06.GIM OUTDIR

Writes OUTDIR/TORO.DVS and OUTDIR/GIM/TORO01-16.GIM.  Every part comes from
the blend file, smoothed to about Toro's triangle counts, with its joints moved
slightly on to Toro's and one bone per vertex, so elbows and knees bend as in
the game.  The
original TORO01 and TORO06 GIMs give the exact file
layout (64x64 faces, TORO06 128x128).
Needs numpy, Pillow and bpy, with dvs_tool.py, dvs_build.py and gim.py
beside it.
"""
import io
import os
import struct
import sys

import bpy
import numpy as np
from PIL import Image

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import dvs_tool as T
from dvs_build import build_mesh, footer

SCALE = 150000                       # blend units to DVS units (Toro's size)
# TORO number -> cell of the 4x4 face atlas, matched by expression.  In the
# atlas a face's open-mouth version is the cell below it.
FACES = {1: 0, 2: 4,      # normal
         3: 1, 4: 5,      # eyes closed, content
         5: 2, 6: 2,      # shocked (the cell below is empty)
         7: 10, 8: 14,    # worried
         9: 8, 10: 12,    # unimpressed
         11: 9, 12: 13,   # > <
         13: 3, 14: 7,    # upset
         15: 11, 16: 15}  # wide awake
PINK = np.array([240, 210, 210])     # the Ears material
WHITE = np.array([255, 255, 255])


def read_blend(path):
    """Triangles per object: (corner, material) with corner = (pos, nrm, uv, weights)."""
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(path), load_ui=False, use_scripts=False)
    out = {}
    for ob in bpy.data.objects:
        if ob.type != 'MESH':
            continue
        me, world = ob.data, ob.matrix_world
        turn = world.to_3x3().inverted().transposed()
        me.calc_loop_triangles()
        uv = me.uv_layers.active.data
        names = [g.name.replace('koneko ', '') for g in ob.vertex_groups]
        weights = [{names[g.group]: g.weight for g in v.groups if g.weight > 0}
                   for v in me.vertices]
        tris = []
        for t in me.loop_triangles:
            corners = []
            for v, loop in zip(t.vertices, t.loops):
                n = (turn @ me.corner_normals[loop].vector).normalized()
                corners.append((np.array(world @ me.vertices[v].co)*SCALE, np.array(n),
                                np.array(uv[loop].uv), weights[v]))
            tris.append((corners, me.materials[t.material_index].name))
        out[ob.name] = tris
    image = bpy.data.images['face01.png']
    return out, Image.open(io.BytesIO(image.packed_file.data)).convert('RGB')


def refine(tris, groups, targets, crease):
    """Split edges until every group has its target number of triangles.
    New points lie on the curve given by the normals at the two ends (as in PN
    triangles), so shapes get rounder without shrinking; normals, UVs and
    weights are interpolated.  Folds over `crease` degrees stay sharp.  tris:
    [(corners, material)]; groups: the node each triangle belongs to."""
    def unit(n):
        return n/(np.linalg.norm(n) + 1e-12)

    index, P, W, faces = {}, [], [], []
    for (corners, material), group in zip(tris, groups):
        ids = []
        for pos, _, _, weights in corners:
            key = tuple(np.round(pos, 1))
            if key not in index:
                index[key] = len(P)
                P.append(pos)
                W.append(weights)
            ids.append(index[key])
        faces.append([ids, [c[2] for c in corners], None, material, group])

    # smooth normals: faces around a vertex, weighted by the angle they take there
    flat = [unit(np.cross(P[f[0][1]]-P[f[0][0]], P[f[0][2]]-P[f[0][0]])) for f in faces]
    around = [[] for _ in P]
    for f, face in enumerate(faces):
        for k, v in enumerate(face[0]):
            a, b = (unit(P[face[0][(k+d) % 3]]-P[v]) for d in (1, 2))
            around[v].append((f, np.arccos(np.clip(a @ b, -1, 1))))
    limit = np.cos(np.radians(crease))
    for f, face in enumerate(faces):
        face[2] = [unit(sum(flat[g]*angle for g, angle in around[v] if flat[g] @ flat[f] > limit))
                   for v in face[0]]

    while True:
        count = {g: 0 for g in targets}
        edges = {}
        for f, face in enumerate(faces):
            count[face[4]] += 1
            for k in range(3):
                edges.setdefault(frozenset((face[0][k], face[0][(k+1) % 3])), []).append(f)
        best, choice = 0, None
        for edge, fs in edges.items():
            if not any(count[faces[f][4]] < targets[faces[f][4]] for f in fs):
                continue
            a, b = sorted(edge)
            na = [faces[f][2][faces[f][0].index(a)] for f in fs]
            nb = [faces[f][2][faces[f][0].index(b)] for f in fs]
            smooth = min(na[0] @ na[-1], nb[0] @ nb[-1]) > .995
            turn = np.arccos(np.clip(unit(sum(na)) @ unit(sum(nb)), -1, 1))
            score = np.linalg.norm(P[a]-P[b]) * (.2 + turn)         # curved first
            if score > best + 1e-6:
                best, choice = score, (a, b, fs, smooth, unit(sum(na)), unit(sum(nb)))
        if choice is None:
            break
        a, b, fs, smooth, na, nb = choice
        mid = (P[a]+P[b])/2
        if smooth and len(fs) == 2:
            mid = mid - (((P[b]-P[a]) @ na)*na + ((P[a]-P[b]) @ nb)*nb)/8
        m = len(P)
        P.append(mid)
        W.append({j: (W[a].get(j, 0)+W[b].get(j, 0))/2 for j in set(W[a]) | set(W[b])})
        for f in fs:
            ids, uvs, ns, material, group = faces[f]
            k = next(k for k in range(3) if {ids[k], ids[(k+1) % 3]} == {a, b})
            i, j, o = k, (k+1) % 3, (k+2) % 3
            uv, n = (uvs[i]+uvs[j])/2, unit(ns[i]+ns[j])
            faces[f] = [[ids[i], m, ids[o]], [uvs[i], uv, uvs[o]], [ns[i], n, ns[o]],
                        material, group]
            faces.append([[m, ids[j], ids[o]], [uv, uvs[j], uvs[o]], [n, ns[j], ns[o]],
                          material, group])

    out = {g: [] for g in targets}
    for ids, uvs, ns, material, group in faces:
        out[group].append(([(P[v], n, uv, W[v]) for v, n, uv in zip(ids, ns, uvs)], material))
    return out


def corners_of(tris, node):
    """Flatten to (corner, colour), with the head's UVs."""
    out = []
    for corners, material in tris:
        for pos, nrm, uv, weights in corners:
            colour = PINK if material == 'Ears' else WHITE
            if node == 17:
                # the face uses the atlas's first cell; everything else
                # samples a blank corner of the same texture
                uv = np.array([uv[0]*4, (1-uv[1])*4]) if material == 'Face' \
                    else np.array([.04, .04])
                colour = np.round(colour*128/255).astype(int)      # 128 = 1.0
            out.append(((pos, nrm, uv, {} if node in (8, 17) else weights), colour))
    return out


# Koneko's joints are a little off Toro's, which the animations and the game
# use.  These maps move them on to Toro's: heights (feet, knees, hips, arms,
# neck) for the whole kitten, and reach along the arms (shoulder, elbow, wrist).
HEIGHT = ([0, 84, 181, 382, 445, 1000], [0, 87, 187, 401.5, 460, 1015])
REACH = ([0, 36, 53, 184, 299, 400], [0, 36, 55, 190, 305, 406])
# limb node -> (axis, side, joint position, bone before it, bone after it)
LIMBS = {0: (2, -1, 87, 10, 15), 1: (2, -1, 87, 11, 16),
         6: (0, 1, 190, 13, 18), 5: (0, -1, -190, 14, 19)}
BEND = 13                            # half the gap bridged at an elbow or knee


def torso_bone(weights):
    """Pelvis, chest or neck; corners where a limb meets the torso included."""
    name = max(weights, key=weights.get)
    if 'Head' in name:
        return 12
    return 2 if any(k in name for k in ('Pelvis', 'Thigh', 'Calf')) else 9


def part_of(corners):
    """Which Toro node a triangle of the kitten's body belongs to.  None: the
    flared piece between torso and arm, which is rebuilt as a shoulder."""
    names = [max(c[3], key=c[3].get) for c in corners]
    left = sum(c[0][0] for c in corners) > 0
    if sum('Thigh' in n or 'Calf' in n for n in names) >= 2:
        return 0 if left else 1
    arm = sum('Arm' in n for n in names)
    if arm == 3:
        return 6 if left else 5
    return None if arm else 4


def move(corner, arm):
    pos = corner[0].copy()
    if arm:
        pos[0] = np.sign(pos[0])*np.interp(abs(pos[0]), *REACH)
    pos[2] = np.interp(pos[2], *HEIGHT) if pos[2] > 0 else pos[2]
    return (pos, *corner[1:])


def lerp(a, b, t):
    n = a[1]+(b[1]-a[1])*t
    return (a[0]+(b[0]-a[0])*t, n/np.linalg.norm(n), a[2]+(b[2]-a[2])*t, a[3])


def cut(poly, distance, at, keep):
    """The part of a polygon on one side of distance(corner) == at."""
    out = []
    for i, p in enumerate(poly):
        q = poly[(i+1) % len(poly)]
        dp, dq = (distance(p)-at)*keep, (distance(q)-at)*keep
        if dp >= 0:
            out.append(p)
        if dp*dq < 0:
            out.append(lerp(p, q, dp/(dp-dq)))
    return out


def bend(tris, node):
    """One bone per vertex, as Toro has: a ring of vertices each side of the
    elbow or knee, joined by the triangles that stretch when it bends."""
    axis, side, joint, upper, lower = LIMBS[node]
    far = lambda c: c[0][axis]*side                  # increases along the limb
    lo, hi = joint*side-BEND, joint*side+BEND

    def weigh(c):
        pos = c[0].copy()
        d = far(c)
        if lo < d < hi:                              # no vertices inside the gap
            pos[axis] = (lo if d <= joint*side else hi)*side
        return (pos, c[1], c[2], {upper if pos[axis]*side <= lo+.01 else lower: 1.0})

    out = []
    for corners, material in tris:
        for poly in (cut(corners, far, lo, -1),
                     cut(cut(corners, far, lo, 1), far, hi, -1),
                     cut(corners, far, hi, 1)):
            for i in range(1, len(poly)-1):
                t = [weigh(c) for c in (poly[0], poly[i], poly[i+1])]
                if np.linalg.norm(np.cross(t[1][0]-t[0][0], t[2][0]-t[0][0])) > 1:
                    out.append((t, material))
    return out


def openings(tris):
    """Directed edges with no neighbour: the rims of a part's holes."""
    key = lambda c: tuple(np.round(c[0], 1))
    edges = {(key(t[k]), key(t[(k+1) % 3])): (t[k], t[(k+1) % 3], m)
             for t, m in tris for k in range(3)}
    return [e for (a, b), e in edges.items() if (b, a) not in edges]


def toward(n):
    return n/(np.linalg.norm(n)+1e-12)


def close_joins(new):
    """Keep limbs and torso joined however they swing."""
    key = lambda c: tuple(np.round(c[0], 1))
    # arms: run each on to its shoulder joint and round it off there, so that
    # turning about the joint never pulls it away from the torso
    for node, side in ((6, 1), (5, -1)):
        joint = np.array([side*55., 19., 401.5])
        rim = [e for e in openings(new[node]) if abs(e[0][0][0]) < 150]
        ring = np.mean([a[0] for a, _, _ in rim], axis=0)

        def section(c, size, along):
            off = (c[0]-ring)*[0, size, size]
            pos = joint+off+[side*along, 0, 0]
            return (pos, toward(pos-joint), c[2], c[3])

        for a, b, material in rim:
            a1, b1 = section(a, 1, 0), section(b, 1, 0)
            a2, b2 = section(a, .7, -13), section(b, .7, -13)
            tip = (joint-[side*19, 0, 0], np.array([-side*1., 0, 0]), a[2], a[3])
            new[node] += [(t, material) for t in (
                [b, a, a1], [b, a1, b1], [b1, a1, a2], [b1, a2, b2], [b2, a2, tip])]
    # lid the torso's openings at the shoulders, and at the hips where the legs
    # run on a little way inside
    legs = {(key(t[k]), key(t[(k+1) % 3]))
            for n in (0, 1) for t, _ in new[n] for k in range(3)}
    rims = openings(new[4])
    for group in (lambda p: p[0] > 30 and p[2] > 320, lambda p: p[0] < -30 and p[2] > 320,
                  lambda p: p[0] >= 0 and p[2] < 260, lambda p: p[0] < 0 and p[2] < 260):
        edges = [e for e in rims if group(e[0][0]) and group(e[1][0])]
        if not edges:
            continue
        middle = np.mean([a[0] for a, _, _ in edges], axis=0)
        for a, b, material in edges:
            n = toward(np.cross(a[0]-b[0], middle-b[0]))
            new[4].append(([(p, n, a[2], a[3]) for p in (b[0], a[0], middle)], material))
    for node, x in ((0, 48), (1, -48)):
        centre = np.array([x, 10, 0])

        def inside(c):
            off = c[0]-centre
            off[2] = 0
            return (c[0]-off*.15+[0, 0, 22], *c[1:])

        for a, b, material in openings(new[node]):
            if (key(b), key(a)) in {(q, p) for p, q in legs} and a[0][2] > 140:
                new[node] += [([b, a, inside(a)], material), ([b, inside(a), inside(b)], material)]


def build_model(objects, template):
    """Every part is the kitten's own, smoothed to about Toro's triangle counts,
    on Toro's skeleton."""
    dvs = T.DVS(open(template, 'rb').read())
    d = dvs.data
    body = objects['koneko_body']
    groups = [part_of(c) for c, _ in body]
    body = [([move(c, True) for c in corners], m)
            for (corners, m), g in zip(body, groups) if g is not None]
    groups = [g for g in groups if g is not None]
    targets = {g: len(dvs.nodes[g].mesh.tris) for g in (0, 1, 4, 5, 6)}
    new = refine(body, groups, targets, 70)
    close_joins(new)
    for node in LIMBS:
        new[node] = bend(new[node], node)
    for node, (*_, upper, lower) in LIMBS.items():
        used = {j for corners, _ in new[node] for c in corners for j in c[3]}
        assert used == {upper, lower}, f'node {node} does not bend: only bones {used}'
    new[4] = [([(*c[:3], {torso_bone(c[3]): 1.0}) for c in corners], m)
              for corners, m in new[4]]
    # the head keeps a tighter limit so that the ears stay pointed
    for node, name, crease in ((8, 'koneko_tail', 110), (17, 'koneko_head', 65)):
        tris = [([move(c, False) for c in corners], m) for corners, m in objects[name]]
        new.update(refine(tris, [node]*len(tris), {node: len(dvs.nodes[node].mesh.tris)}, crease))

    out = bytearray(d[:dvs.table_offset])
    everything = []
    for i, (off, nxt) in enumerate(dvs._chain(dvs.table_offset, len(dvs.nodes))):
        nd, start = dvs.nodes[i], len(out)
        m = nd.mesh
        if i in new:
            pairs = corners_of(new[i], i)
            corners, colours = [c for c, _ in pairs], [c for _, c in pairs]
            head = off + 16 + (128 if struct.unpack_from('<H', d, off+6)[0] else 64)
            to_local = np.eye(4) if m.bones else np.linalg.inv(nd.world @ nd.geom)
            chunk, nv, nt = build_mesh(m.flags, m.material, corners, colours, m.uv is not None,
                                       list(m.bones), to_local)
            out += d[off:head] + chunk
            everything += [c[0] for c in corners]
            print(f'node {i:2d}: {nv:4d} vertices {nt:4d} triangles (Toro {len(m.tris)})')
        else:
            assert m is None, f'node {i} left with Toro geometry'
            out += d[off:nxt]
        struct.pack_into('<I', out, start, len(out)//4)
    f = footer(np.array(everything))
    out[dvs.table_offset-12-len(f):dvs.table_offset-12] = f
    T.DVS(bytes(out))
    return bytes(out)


def replace_picture(data, picture):
    """A GIM with a new picture and everything else, size included, unchanged."""
    d = bytearray(data)
    found, p = {}, 0x10
    while p+16 <= len(d):
        ident, _, _, step = struct.unpack_from('<HHII', d, p)
        if ident in (4, 5):                                      # pixels, palette
            head = p+16
            fmt, order, width, height = struct.unpack_from('<4H', d, head+4)
            assert (ident, fmt, order) in ((4, 4, 0), (5, 3, 0)), 'unexpected GIM layout'
            found[ident] = head + struct.unpack_from('<I', d, head+0x1c)[0], (width, height)
        if not step:
            break
        p += step
    pixels, size = found[4]
    palette = found[5][0]
    picture = picture.resize(size, Image.Resampling.LANCZOS)
    q = picture.quantize(16, method=Image.Quantize.MAXCOVERAGE, dither=Image.Dither.NONE)
    index = np.array(q, 'u1')
    rgb = np.array(q.getpalette()[:48], 'u1')
    rgb = np.pad(rgb, (0, 48-len(rgb))).reshape(16, 3)
    d[palette:palette+64] = np.column_stack([rgb, np.full(16, 255, 'u1')]).tobytes()
    d[pixels:pixels+size[0]*size[1]//2] = (index[:, 0::2] | index[:, 1::2] << 4).tobytes()
    return bytes(d)


def face(atlas, cell):
    n = atlas.width//4
    x, y = cell % 4*n, cell//4*n
    inner = atlas.crop((x+2, y+2, x+n-2, y+n-2))        # drop the atlas grid lines
    out = Image.new('RGB', (n, n), 'white')
    out.paste(inner, (2, 2))
    return out


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    blend, template, gim64, gim128, outdir = sys.argv[1:]
    objects, atlas = read_blend(blend)
    os.makedirs(os.path.join(outdir, 'GIM'), exist_ok=True)
    model = build_model(objects, template)
    with open(os.path.join(outdir, 'TORO.DVS'), 'wb') as f:
        f.write(model)
    layouts = {False: open(gim64, 'rb').read(), True: open(gim128, 'rb').read()}
    for number, cell in FACES.items():
        with open(os.path.join(outdir, 'GIM', f'TORO{number:02d}.GIM'), 'wb') as f:
            f.write(replace_picture(layouts[number == 6], face(atlas, cell)))
    print(f'wrote {outdir}/TORO.DVS ({len(model)} bytes) and {len(FACES)} face textures')


if __name__ == '__main__':
    main()
