#!/usr/bin/env python3
"""Toro's body with Sora's head, tail and collar, as a new TORO.DVS.

  dvs_build.py TORO.DVS "Sora over Toro.glb" --face sora_faceatlas.png
               --collar sora_collar.png -o NEW.DVS

* Arms and legs: Toro's own geometry and weights, repainted.
* Torso: Toro's, in plain blue.
* Head: Sora's shape (reduced).  --faces sora keeps Sora's UVs for her face
  atlas; --faces toro projects UVs like Toro's for the original face textures.
* Collar: Sora's, complete, joined to the torso, in vertex colours.
  Tail: as in the GLB.
Node order is unchanged so the DAK animations still apply.
Needs numpy, Pillow and bpy (pip install bpy) for the polygon reduction.
"""
import argparse
import json
import struct

import numpy as np
from PIL import Image

import os
import re
import dvs_tool as T

U = struct.unpack_from
BLUE = np.array([175, 224, 255])
CREAM = np.array([253, 253, 245])
ORANGE = np.array([250, 219, 170])
# Toro's front-of-head UVs as a function of position (fitted to TORO.DVS)
U_OF_X, V_OF_Z = (0.002389, 0.5064), (-0.002665, 2.0868)


# -------------------------------------------------------------------- GLB ----
def load_glb(path):
    """{node index: (attributes in DVS space, triangles)} for partNN nodes."""
    d = open(path, 'rb').read()
    n = U('<I', d, 12)[0]
    g, blob = json.loads(d[20:20+n]), d[28+n:]

    def acc(i):
        a = g['accessors'][i]
        bv = g['bufferViews'][a['bufferView']]
        dt = {5126: '<f4', 5123: '<u2', 5125: '<u4', 5121: 'u1'}[a['componentType']]
        c = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[a['type']]
        off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        step = bv.get('byteStride', 0) or np.dtype(dt).itemsize*c
        return np.array([np.frombuffer(blob, dt, c, off+k*step) for k in range(a['count'])], float)

    parent = {c: i for i, nd in enumerate(g['nodes']) for c in nd.get('children', [])}

    def world(i):
        nd = g['nodes'][i]
        M = np.eye(4)
        x, y, z, w = nd.get('rotation', [0, 0, 0, 1])
        M[:3, :3] = T.quat_matrix((x, y, z, w)) * np.array(nd.get('scale', [1, 1, 1]))
        M[:3, 3] = nd.get('translation', [0, 0, 0])
        return world(parent[i]) @ M if i in parent else M

    conv = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
    out = {}
    for i, nd in enumerate(g['nodes']):
        if 'mesh' not in nd or not nd.get('name', '').startswith('part'):
            continue
        pr, = g['meshes'][nd['mesh']]['primitives']
        A = {k: acc(v) for k, v in pr['attributes'].items()}
        M = world(i)
        A['POSITION'] = (A['POSITION'] @ M[:3, :3].T + M[:3, 3]) @ conv.T * 100
        N = A['NORMAL'] @ M[:3, :3].T @ conv.T
        A['NORMAL'] = N / np.linalg.norm(N, axis=1)[:, None]
        out[int(nd['name'][4:6])] = (A, acc(pr['indices']).astype(int).reshape(-1, 3))
    return out


def reduce_mesh(P, F, target, keep=None, symmetric=True, corner_uv=None):
    """Weld and collapse-decimate with Blender.  keep: vertex mask to protect.
    Returns positions, triangles and per-corner normals (hard edges > 50 deg)."""
    import bpy
    import bmesh
    weld, ids = {}, []
    for p in np.round(P, 2):
        ids.append(weld.setdefault(tuple(p), len(weld)))
    V = np.array(list(weld))
    good = [k for k, f in enumerate(F) if len({ids[i] for i in f}) == 3]
    faces = [[ids[i] for i in F[k]] for k in good]
    me = bpy.data.meshes.new('m')
    me.from_pydata((V/100).tolist(), [], faces)
    if corner_uv is not None:          # carried through the reduction
        layer = me.uv_layers.new()
        layer.data.foreach_set('uv', corner_uv[good].astype('f').ravel())
    me.validate()
    ob = bpy.data.objects.new('m', me)
    bpy.context.scene.collection.objects.link(ob)
    mod = ob.modifiers.new('d', 'DECIMATE')
    mod.ratio = min(1.0, target/len(faces))
    mod.use_collapse_triangulate = True
    if symmetric:
        mod.use_symmetry, mod.symmetry_axis = True, 'X'
    if keep is not None:
        vg = ob.vertex_groups.new(name='free')
        for p, i in weld.items():
            v = i
            if not keep(np.array(p)):
                vg.add([v], 1.0, 'REPLACE')
        mod.vertex_group = 'free'
    res = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bm = bmesh.new()
    bm.from_mesh(res)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(res)
    for p in res.polygons:
        p.use_smooth = True
    res.set_sharp_from_angle(angle=np.radians(50))
    V = np.array([v.co for v in res.vertices])*100
    F = np.array([list(p.vertices) for p in res.polygons])
    N = np.array([c.vector for c in res.corner_normals]).reshape(-1, 3, 3)
    bpy.data.objects.remove(ob)
    if corner_uv is None:
        return V, F, N
    UV = np.array([x.uv for x in res.uv_layers[0].data]).reshape(-1, 3, 2)
    return V, F, N, UV


# ------------------------------------------------------------- colouring ----
def mix(a, b, t):
    w = {k: a[3].get(k, 0)*(1-t) + b[3].get(k, 0)*t for k in set(a[3]) | set(b[3])}
    n = a[1]*(1-t) + b[1]*t
    return (a[0]*(1-t) + b[0]*t, n/np.linalg.norm(n), a[2]*(1-t) + b[2]*t, w)


def cut(tris, field):
    """Split triangles where field(corner) changes sign.
    Returns (triangle, is_positive) pairs."""
    out = []
    for tri in tris:
        vals = [field(c) for c in tri]
        for sign in (1, -1):
            poly = []
            for i in range(3):
                a, b = tri[i], tri[(i+1) % 3]
                da, db = vals[i]*sign, vals[(i+1) % 3]*sign
                if da >= 0:
                    poly.append(a)
                if da*db < 0:
                    lo, hi = 0.0, 1.0       # bisect: the field need not be linear
                    for _ in range(12):
                        m = (lo+hi)/2
                        if field(mix(a, b, m))*sign*da > 0:
                            lo = m
                        else:
                            hi = m
                    poly.append(mix(a, b, (lo+hi)/2))
            for i in range(1, len(poly)-1):
                out.append(([poly[0], poly[i], poly[i+1]], sign > 0))
    return out


def head_boundary(path):
    """For each column of the face cell, the lowest row that is blue."""
    a = np.array(Image.open(path).convert('RGB'), int)
    n = a.shape[0]//4
    blue = np.zeros((n, n), bool)
    for k in range(16):
        cell = a[k//4*n:(k//4+1)*n, k % 4*n:(k % 4+1)*n]
        blue |= np.abs(cell - BLUE).sum(2) < 40
    return np.array([(np.nonzero(blue[:, x])[0].max()+1)/n for x in range(n)])


def closest(points, P, F, values):
    """Interpolated per-vertex values at the closest point of a mesh."""
    return closest_uv(points, P, F, values)


def flat_colours(tris, path):
    """One colour per triangle: the median of samples taken inside its UVs."""
    im = np.array(Image.open(path).convert('RGB'))
    h, w = im.shape[:2]
    bary = [(a, b, 6-a-b) for a in range(1, 5) for b in range(1, 6-a)]
    out = []
    for tri in tris:
        uv = [sum(k/6*c[2] for k, c in zip(b, tri)) for b in bary]
        s = np.array([im[int(np.clip(v, 0, .999)*h), int(np.clip(u, 0, .999)*w)] for u, v in uv])
        med = np.median(s, 0)
        out.append((tri, tuple(s[np.abs(s-med).sum(1).argmin()])))
    return out


def closest_uv(points, P, F, UV):
    """UV at the closest point of a triangle mesh, for each query point."""
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    ab, ac = b-a, c-a
    d00, d01, d11 = (ab*ab).sum(1), (ab*ac).sum(1), (ac*ac).sum(1)
    den = np.maximum(d00*d11 - d01*d01, 1e-9)
    out = []
    for p in points:
        ap = p-a
        d20, d21 = (ap*ab).sum(1), (ap*ac).sum(1)
        v, w = (d11*d20 - d01*d21)/den, (d00*d21 - d01*d20)/den
        cands = [(v, w, (v >= 0) & (w >= 0) & (v+w <= 1))]
        t = np.clip(d20/np.maximum(d00, 1e-9), 0, 1)
        cands.append((t, 0*t, True))
        t = np.clip(d21/np.maximum(d11, 1e-9), 0, 1)
        cands.append((0*t, t, True))
        bc = c-b
        t = np.clip(((p-b)*bc).sum(1)/np.maximum((bc*bc).sum(1), 1e-9), 0, 1)
        cands.append((1-t, t, True))
        best, res = np.inf, None
        for v, w, ok in cands:
            q = a + ab*v[:, None] + ac*w[:, None]
            d = np.where(ok, ((p-q)**2).sum(1), np.inf)
            i = d.argmin()
            if d[i] < best:
                best = d[i]
                res = UV[F[i, 0]]*(1-v[i]-w[i]) + UV[F[i, 1]]*v[i] + UV[F[i, 2]]*w[i]
        out.append(res)
    return np.array(out)


# --------------------------------------------------------------- topology ----
def stripify(tris, n):
    """Greedy triangle strips; lone triangles are gathered into list runs."""
    half = {}
    for i, (a, b, c) in enumerate(tris):
        for e, o in (((a, b), c), ((b, c), a), ((c, a), b)):
            half.setdefault(e, []).append((i, o))
    used, strips, loose = [False]*len(tris), [], []

    def grow(first, rot):
        a, b, c = tris[first][rot:] + tris[first][:rot]
        s, taken = [a, b, c], {first}
        while len(s) < 255:
            # triangle number len(s)-2 is (p,q,x) if even, (q,p,x) if odd
            p, q = s[-2], s[-1]
            e = (p, q) if (len(s)-2) % 2 == 0 else (q, p)
            nxt = next(((i, o) for i, o in half.get(e, ()) if not used[i] and i not in taken), None)
            if not nxt:
                break
            s.append(nxt[1])
            taken.add(nxt[0])
        return s, taken

    for i in range(len(tris)):
        if used[i]:
            continue
        s, taken = max((grow(i, r) for r in range(3)), key=lambda x: len(x[0]))
        for k in taken:
            used[k] = True
        if len(s) > 3:
            strips.append((0, s))
        else:
            loose.extend(s)
    for i in range(0, len(loose), 255):
        strips.append((2, loose[i:i+255]))
    return strips


def line_strips(edges):
    adj = {}
    for a, b in edges:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    out = []
    while any(adj.values()):
        odd = [v for v, s in adj.items() if len(s) % 2]
        v = odd[0] if odd else next(v for v, s in adj.items() if s)
        path = [v]
        while adj[v] and len(path) < 255:
            w = min(adj[v], key=lambda x: len(adj[x]))
            adj[v].remove(w)
            adj[w].remove(v)
            path.append(w)
            v = w
        out.append((8, path))
    return out


def group(strips):
    body = struct.pack('<H', len(strips))
    for kind, s in strips:
        body += struct.pack(f'<BB{len(s)}H', len(s), kind, *s)
    body += b'\0' * (-len(body) % 4)
    return struct.pack('<I', len(body)//4) + body


def outline_data(pos, tris):
    """Face list, edge adjacency and the three strip groups."""
    weld = {}
    canon = [weld.setdefault(tuple(p), i) for i, p in enumerate(pos.tolist())]
    cross = np.cross(pos[tris[:, 1]]-pos[tris[:, 0]], pos[tris[:, 2]]-pos[tris[:, 0]])
    fn = cross / (np.linalg.norm(cross, axis=1)[:, None] + 1e-12)
    half = {}
    for f, t in enumerate(tris.tolist()):
        for k in range(3):
            a, b = canon[t[k]], canon[t[(k+1) % 3]]
            if a != b:
                half.setdefault((a, b), []).append(f)

    reps, rep_of = [], {}

    def rep(f):
        """Index into the face list of a face with (nearly) the same normal."""
        if f is None:
            return 0xFFFF
        if f not in rep_of:
            if reps:
                d = fn[reps] @ fn[f]
                i = int(d.argmax())
                if d[i] > np.cos(np.radians(8)):
                    rep_of[f] = i
                    return i
            rep_of[f] = len(reps)
            reps.append(f)
        return rep_of[f]

    soft, hard, done = [], [], set()
    for (a, b), fs in half.items():
        if frozenset((a, b)) in done:
            continue
        done.add(frozenset((a, b)))
        back = half.get((b, a), [])
        f0, f1 = fs[0], back[0] if back else None
        if f1 is None:
            hard.append((a, b, f0, None))
            continue
        ang = np.degrees(np.arccos(np.clip(fn[f0] @ fn[f1], -1, 1)))
        if ang >= 75:
            hard.append((a, b, f0, f1))
        elif ang >= 3:
            soft.append((a, b, f0, f1))
    records = [(a, b, rep(f0), rep(f1)) for a, b, f0, f1 in soft+hard]
    out = struct.pack('<I', len(reps))
    for f in reps:
        out += struct.pack('<4H', *tris[f], 0)
    out += struct.pack('<2H', len(soft), len(hard))
    for r in records:
        out += struct.pack('<4H', *r)
    out += group(stripify([tuple(t) for t in tris.tolist()], len(pos)))
    out += group(line_strips([r[:2] for r in soft]))
    out += group(line_strips([r[:2] for r in hard]))
    return out


# ------------------------------------------------------------- mesh chunk ----
def footer(pos):
    lo, hi = pos.min(0), pos.max(0)
    scale = float(np.float32(np.abs(pos).max()))
    out = struct.pack('<f', scale)
    for z in (lo[2], hi[2]):
        for y in (lo[1], hi[1]):
            for x in (lo[0], hi[0]):
                out += struct.pack('<3h', *np.clip(np.round(np.array([x, y, z])/scale*32767),
                                                   -32767, 32767).astype(int))
    return out + struct.pack('<4f', *((lo+hi)/2), 1.0)


def build_mesh(flags, material, corners, colours, textured, bone_list, to_local):
    """corners: [3 per triangle] (pos, nrm, uv, weights); colours: rgb per corner."""
    R, t = to_local[:3, :3], to_local[:3, 3]
    local = np.array([R @ c[0] + t for c in corners])
    scale = float(np.float32(np.abs(local).max()))
    index, verts, tris = {}, [], []
    for c, p, rgb in zip(corners, local, colours):
        rp = tuple(np.round(p/scale*32767).astype(int))
        rn = R @ c[1]
        rn = tuple(np.round(rn/np.linalg.norm(rn)*127).astype(int))
        uv = tuple(np.round(c[2], 5)) if textured else ()
        key = (rp, rn, uv, tuple(rgb))
        if key not in index:
            index[key] = len(verts)
            verts.append((rp, rn, uv, rgb, c[3]))
        tris.append(index[key])
    tris = np.array(tris).reshape(-1, 3)
    raw = np.array([v[0] for v in verts])
    pos = raw * scale / 32767.0
    keep = [i for i, t_ in enumerate(tris) if len({tuple(raw[k]) for k in t_}) == 3]
    tris = tris[keep]
    n = len(verts)
    pad = lambda b: b + b'\0' * (-len(b) % 4)
    out = struct.pack('<4Hf', 3, flags, material, n, scale)
    out += pad(raw.astype('<i2').tobytes())
    out += pad(np.array([v[1] for v in verts], 'i1').tobytes())
    out += np.array([[*v[3], 128] for v in verts], 'u1').tobytes()
    if textured:
        out += np.array([v[2] for v in verts], '<f4').tobytes()
    out += footer(pos)
    if flags & 4:
        out += struct.pack('<I', len(bone_list))
        for b in bone_list:
            out += struct.pack('<I16f', b, *np.eye(4).ravel())
        for v in verts:
            w = sorted(((v[4][b], bone_list.index(b)) for b in v[4] if v[4][b] > 1e-4),
                       reverse=True)[:4]
            total = sum(x for x, _ in w)
            slots = [i for _, i in w] + [-1]*(4-len(w))
            weights = [x/total for x, _ in w] + [0.0]*(4-len(w))
            out += struct.pack('<4h4f', *slots, *weights)
    out += outline_data(pos, tris)
    return out, n, len(tris)


def recolour_limb(chunk, m):
    """Toro's arm or leg exactly as it is (joints, weights, outlines), repainted.
    The part below the elbow or knee is cream; only the vertices on the colour
    edge are duplicated, so that the edge is sharp and bends like the original."""
    n = m.n
    pad4 = lambda x: (x+3) & ~3
    sizes = [pad4(n*6), pad4(n*3), n*4]                               # pos, nrm, rgba
    at = [12]
    for size in sizes:
        at.append(at[-1]+size)
    foot = chunk[at[3]:at[3]+68]
    p = at[3]+68
    nbones = U('<I', chunk, p)[0]
    head = chunk[p:p+4+68*nbones]
    p += len(head)
    skin = chunk[p:p+24*n]
    p += 24*n
    nreps = U('<I', chunk, p)[0]
    q = p+4+8*nreps
    na, nb = U('<2H', chunk, q)
    q += 4+8*(na+nb)
    adjacency = chunk[p:q]
    rest = q + 4 + 4*U('<I', chunk, q)[0]                       # after the surface strips

    lower = m.slots[:, 0] == 1
    cream = lower[m.tris].all(1)
    tris = m.tris.copy()
    source = list(range(n))
    colour = [BLUE]*n
    shared = set(tris[~cream].ravel().tolist())
    moved = {}
    for f in np.nonzero(cream)[0]:
        for k, v in enumerate(m.tris[f].tolist()):
            if v in shared:
                if v not in moved:
                    moved[v] = len(source)
                    source.append(v)
                    colour.append(CREAM)
                tris[f, k] = moved[v]
            else:
                colour[v] = CREAM

    def rows(start, stride):
        return pad(b''.join(chunk[start+v*stride:start+(v+1)*stride] for v in source))

    pad = lambda x: x + b'\0' * (-len(x) % 4)
    out = chunk[:6] + struct.pack('<H', len(source)) + chunk[8:12]
    out += rows(at[0], 6) + rows(at[1], 3)
    out += np.array([[*c, 128] for c in colour], 'u1').tobytes()
    out += foot + head + b''.join(skin[24*v:24*v+24] for v in source)

    # the face list must keep naming faces of the surface, so follow the new indices
    renamed = {}
    for old, new in zip(m.tris.tolist(), tris.tolist()):
        for r in range(3):
            renamed[tuple(old[r:]+old[:r])] = new[r:]+new[:r]
    reps = np.frombuffer(adjacency, '<u2', 4*nreps, 4).reshape(-1, 4).copy()
    for row in reps:
        row[:3] = renamed[tuple(row[:3].tolist())]
    out += adjacency[:4] + reps.tobytes() + adjacency[4+8*nreps:]
    out += group(stripify([tuple(t) for t in tris.tolist()], len(source)))
    return out + chunk[rest:], len(source), len(tris)


# ------------------------------------------------------------------ main ----
def toro_uv(corner_positions, facing_front):
    if not facing_front:
        return [np.array([.008, .008])]*3      # blank texel: no face on the back
    return [np.clip([U_OF_X[0]*p[0] + U_OF_X[1], V_OF_Z[0]*p[2] + V_OF_Z[1]], .008, .992)
            for p in corner_positions]


def make_head(A, F, atlas, target):
    P, UV = A['POSITION'], A['TEXCOORD_0']
    orange = (UV[:, 1] < .1) & (UV[:, 0] > .15) & (UV[:, 0] < .27)
    ear = F[orange[F].all(1)]                       # inner-ear triangles
    skin = F[~orange[F].all(1)]
    ear_points = {tuple(p) for p in np.round(P[np.unique(ear)], 1)}
    V, G, N = reduce_mesh(P, F, target,
                          keep=lambda p: tuple(np.round(p, 1)) in ear_points)
    centres = V[G].mean(1)
    ec = P[ear].mean(1)                             # which new faces are ear faces
    en = np.cross(P[ear[:, 1]]-P[ear[:, 0]], P[ear[:, 2]]-P[ear[:, 0]])
    en /= np.linalg.norm(en, axis=1)[:, None]
    boundary = head_boundary(atlas)
    uv_old = closest(V, P, skin, UV)                # Sora UV, only to find the colour edge

    def is_ear(c, n):
        for t in ear:
            a, b, d = P[t]
            e = np.cross(b-a, d-a)
            e /= np.linalg.norm(e)
            if abs((c-a) @ e) > 3 or n @ e < .7:
                continue
            m = np.array([b-a, d-a]).T
            x, y = np.linalg.lstsq(m, c-a, rcond=None)[0]
            if x > -.02 and y > -.02 and x+y < 1.02:
                return True
        return False

    tris, ears = [], []
    for f, t in enumerate(G):
        tri = [(V[v], N[f, k], uv_old[v], {}) for k, v in enumerate(t)]
        fn = np.cross(V[t[1]]-V[t[0]], V[t[2]]-V[t[0]])
        fn /= np.linalg.norm(fn) + 1e-12
        (ears if is_ear(centres[f], fn) else tris).append(tri)

    def blueness(c):
        u, v = c[2]
        return float(np.interp(u*len(boundary), np.arange(len(boundary))+.5, boundary) - v) + 1e-6

    out = []
    for tri, blue in cut(tris, blueness) + [(t, None) for t in ears]:
        rgb = ORANGE if blue is None else BLUE if blue else CREAM
        a, b, c = (x[0] for x in tri)
        n = np.cross(b-a, c-a)
        front = n[1] < -.15*np.linalg.norm(n)
        uv = toro_uv([a, b, c], front)
        for k, corner in enumerate(tri):            # 128 = 1.0 when modulating a texture
            out.append(((corner[0], corner[1], uv[k], {}), np.round(rgb*128/255).astype(int)))
    return out


def make_head_wrapped(A, F, target):
    """Sora's head with its own UVs, so the face art wraps all the way round."""
    P, UV = A['POSITION'], A['TEXCOORD_0']
    V, G, N, W = reduce_mesh(P, F, target, corner_uv=UV[F])
    return [((V[v], N[f, k], W[f, k], {}), np.array([128, 128, 128]))     # texture as drawn
            for f, t in enumerate(G) for k, v in enumerate(t)]


def make_collar(P, N, UV, F, path):
    """Sora's collar, every triangle of it, in flat vertex colours taken from
    its texture.  The body stays untextured: a textured torso did not render in
    the game."""
    faces = [[(P[i], N[i], UV[i], {9: 1.0}) for i in f] for f in F]
    return [(c, colour) for tri, colour in flat_colours(faces, path) for c in tri]


def build(a):
    dvs = T.DVS(open(a.template, 'rb').read())
    d = dvs.data
    chain = dvs._chain(dvs.table_offset, len(dvs.nodes))
    glb = load_glb(a.glb)

    def original(i):
        """Toro's triangles for node i as (corner, colour) pairs."""
        m = dvs.nodes[i].mesh
        M = dvs.bind_matrix(dvs.nodes[i])
        P, N = T.xform(M, m.pos), m.nrm @ M[:3, :3].T
        N = N/np.linalg.norm(N, axis=1)[:, None]
        w = [{m.bones[s]: float(x) for s, x in zip(m.slots[v], m.weights[v]) if x > 0}
             if m.bones else {} for v in range(m.n)]
        return [((P[v], N[v], np.zeros(2), w[v]), BLUE) for t in m.tris for v in t]

    limbs = (0, 1, 5, 6)                        # arms and legs: repaint only
    per_node = {4: original(4)}

    A, F = glb[4]                                               # collar = faces not on Toro
    black = A['COLOR_0'][:, :3].sum(1) < .01
    F = F[black[F].all(1)]
    per_node[4] += make_collar(A['POSITION'], A['NORMAL'], A['TEXCOORD_2'], F, a.collar)

    A, F = glb[8]
    P, N, UV = A['POSITION'], A['NORMAL'], A['TEXCOORD_0']
    tail = [[(P[v], N[v], UV[v], {}) for v in t] for t in F]
    edge = 195/256                                              # body texture's blue/cream row
    per_node[8] = [(c, BLUE if blue else CREAM)
                   for t, blue in cut(tail, lambda c: edge - c[2][1]) for c in t]

    per_node[17] = (make_head(*glb[17], a.face, a.head_tris) if a.faces == 'toro'
                    else make_head_wrapped(*glb[17], a.head_tris))

    out = bytearray(d[:dvs.table_offset])
    everything = []
    for i, (off, nxt) in enumerate(chain):
        nd = dvs.nodes[i]
        start = len(out)
        if i in limbs:
            body = off + 16 + (128 if U('<H', d, off+6)[0] else 64)
            chunk, nv, nt = recolour_limb(d[body:nxt], nd.mesh)
            out += d[off:body] + chunk
            print(f'node {i:2d}: {nv:4d} vertices {nt:4d} triangles (Toro\'s own limb)')
            M = dvs.bind_matrix(nd)
            everything += list(T.xform(M, nd.mesh.pos))
        elif i in per_node:
            corners = [c for c, _ in per_node[i]]
            colours = [col for _, col in per_node[i]]
            m = nd.mesh
            body = off + 16 + (128 if U('<H', d, off+6)[0] else 64)
            to_local = np.eye(4) if m.bones else np.linalg.inv(nd.world @ nd.geom)
            bones = list(m.bones)
            for c in corners:
                bones += [b for b in c[3] if b not in bones and m.bones]
            chunk, nv, nt = build_mesh(m.flags, m.material, corners, colours, m.uv is not None,
                                       bones, to_local)
            out += d[off:body] + chunk
            print(f'node {i:2d}: {nv:4d} vertices {nt:4d} triangles (Toro had {m.n}, {len(m.tris)})')
            everything += [c[0] for c in corners]
        else:
            out += d[off:nxt]
        struct.pack_into('<I', out, start, len(out)//4)
    f = footer(np.array(everything))                            # whole-model bounding box
    out[dvs.table_offset-12-len(f):dvs.table_offset-12] = f
    T.DVS(bytes(out))
    open(a.output, 'wb').write(out)
    print(f'wrote {a.output}: {len(out)} bytes (Toro: {len(d)})')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument('template')
    ap.add_argument('glb')
    ap.add_argument('--face', required=True)
    ap.add_argument('--faces', choices=('sora', 'toro'), default='sora',
                    help="sora: Sora's face art; toro: the game's original face textures")
    ap.add_argument('--collar', required=True)
    ap.add_argument('--head-tris', type=int, default=640)
    ap.add_argument('-o', '--output', required=True)
    build(ap.parse_args())
