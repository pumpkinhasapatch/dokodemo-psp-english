#!/usr/bin/env python3
"""The purple robot, built on SUZUKI.DVS.   purple_robot.py SUZUKI.DVS ORIGINAL_GIM_DIR OUTDIR

SUZUKI's skeleton, head panels and torso are kept; arms, legs, claws, feet,
dish are new (the chest meter is painted
on the torso's texture), all low-polygon like the original.  Faces are SUZUKI's on purple.  Writes OUTDIR/SUZUKI.DVS and OUTDIR/GIM/*.GIM.
"""
import glob
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dvs_tool as T
from dvs_build import build_mesh, footer

PURPLE = (178, 136, 170)
CLAW = (192, 142, 184)
BLACK = (22, 20, 22)
SILVER = (188, 193, 204)
SILVER_BACK = (160, 164, 172)
SILVER_POINT = (236, 238, 244)
CLAW_INSIDE = (160, 112, 152)
DARK = (58, 36, 52)


# ---------------------------------------------------------------- shapes ----
# A shape is a list of triangles: (three points, three normals, colour).

def unit(v):
    return v/np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def tri(p, colour, n=None, out=None):
    """One triangle wound counter-clockwise around its outward direction."""
    p = np.array(p, float)
    face = np.cross(p[1]-p[0], p[2]-p[0])
    if n is None:
        n = np.tile(unit(face), (3, 1))
        if out is not None and face @ out < 0:
            n = -n
    n = np.array(n, float)
    if face @ n.sum(0) < 0:
        p, n = p[[0, 2, 1]], n[[0, 2, 1]]
    return p, n, colour


def quad(a, b, c, d, colour, out):
    return [tri([a, b, c], colour, out=out), tri([a, c, d], colour, out=out)]


def box(centre, size, colour):
    c, h = np.array(centre, float), np.array(size, float)/2
    out = []
    for axis in range(3):
        for sign in (-1, 1):
            u, v = [i for i in range(3) if i != axis]
            corners = []
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = c.copy()
                p[axis] += sign*h[axis]
                p[u] += su*h[u]
                p[v] += sv*h[v]
                corners.append(p)
            out += quad(*corners, colour, np.eye(3)[axis]*sign)
    return out


def rings(profile, a, b, sides, colour, smooth=True):
    """Surface of revolution about the line a->b.  profile: (t, radius)."""
    a, b = np.array(a, float), np.array(b, float)
    w = unit(b-a)
    u = unit(np.cross(w, [0, 1, 0] if abs(w[1]) < .9 else [1, 0, 0]))
    v = np.cross(w, u)
    length = np.linalg.norm(b-a)
    angles = np.arange(sides)*2*np.pi/sides
    radial = np.outer(np.cos(angles), u) + np.outer(np.sin(angles), v)
    out = []
    for (t0, r0), (t1, r1) in zip(profile, profile[1:]):
        slope = (r0-r1)/max((t1-t0)*length, 1e-6)
        for i in range(sides):
            j = (i+1) % sides
            p = [a+w*length*t0+radial[i]*r0, a+w*length*t0+radial[j]*r0,
                 a+w*length*t1+radial[j]*r1, a+w*length*t1+radial[i]*r1]
            n = [unit(radial[k]+w*slope) for k in (i, j, j, i)] if smooth else None
            faces = [(0, 1, 2)] if r1 == 0 else [(0, 2, 3)] if r0 == 0 else [(0, 1, 2), (0, 2, 3)]
            for f in faces:
                out.append(tri([p[k] for k in f], colour,
                               None if n is None else [n[k] for k in f], out=radial[i]+radial[j]))
    return out


def claw(centre, outward):
    """A round pincer: a squashed ball with a wedge bitten out of its far side."""
    centre = np.array(centre, float)
    half = np.radians(34)
    theta = np.linspace(half, 2*np.pi-half, 15)
    phi = np.linspace(-np.pi/2, np.pi/2, 9)
    radii = np.array([86., 60., 86.])

    def point(t, p):
        d = np.array([outward*np.cos(t)*np.cos(p), np.sin(p), np.sin(t)*np.cos(p)])
        return centre + d*radii, unit(d/radii)

    out = []
    for i in range(14):
        for j in range(8):
            c = [point(theta[i], phi[j]), point(theta[i+1], phi[j]),
                 point(theta[i+1], phi[j+1]), point(theta[i], phi[j+1])]
            faces = [(0, 1, 2)] if j == 7 else [(0, 2, 3)] if j == 0 else [(0, 1, 2), (0, 2, 3)]
            for f in faces:
                out.append(tri([c[k][0] for k in f], CLAW, [c[k][1] for k in f]))
    for t, side in ((theta[0], -1), (theta[-1], 1)):            # inside of the bite
        normal = side*np.array([-outward*np.sin(t), 0, np.cos(t)])   # into the gap
        for j in range(8):
            out.append(tri([centre, point(t, phi[j])[0], point(t, phi[j+1])[0]], CLAW_INSIDE, out=normal))
    return out


def foot(x):
    """A smooth half-ball, flat underneath."""
    angles = np.radians([0, 18, 36, 54, 72, 90])
    profile = [(float(np.sin(a)), float(58*np.cos(a)) if a < 1.5 else 0) for a in angles]
    return rings(profile, (x, -14, 0), (x, -14, 66), 12, PURPLE) + \
        rings([(0, 0), (1, 58)], (x, -14, 0), (x, -14, .5), 12, DARK, smooth=False)


def dish():
    """Rectangular silver dish, curved toward the front, with a point from its centre."""
    def at(x, z, back=0):
        return np.array([x, -26*(x/112)**2 + back, z])
    xs = (-112, -56, 0, 56, 112)
    low, high = 962, 1082
    out = []
    for a, b in zip(xs, xs[1:]):                    # front, then back
        out += quad(at(a, low), at(b, low), at(b, high), at(a, high), SILVER,
                    np.array([0, -1, 0]))
        out += quad(at(a, low, 9), at(b, low, 9), at(b, high, 9), at(a, high, 9), SILVER_BACK,
                    np.array([0, 1, 0]))
        for z, up in ((low, -1), (high, 1)):        # edges
            out += quad(at(a, z), at(b, z), at(b, z, 9), at(a, z, 9), SILVER_BACK,
                        np.array([0, 0, up]))
    for x in (-112, 112):
        out += quad(at(x, low), at(x, high), at(x, high, 9), at(x, low, 9), SILVER_BACK,
                    np.array([x, 0, 0]))
    return out + rings([(0, 12), (1, 0)], (0, -1, 1022), (0, -88, 1056), 6, SILVER_POINT)


# -------------------------------------------------------------- textures ----

def gim_blocks(data):
    """Offsets of the pixels and the palette in a 16-colour unswizzled GIM."""
    found = {}
    p = 0x10
    while p+16 <= len(data):
        ident, _, _, step = struct.unpack_from('<HHII', data, p)
        if ident in (4, 5):                         # image, palette
            head = p+16
            fmt, order, width, height = struct.unpack_from('<4H', data, head+4)
            assert (ident, fmt, order) in ((4, 4, 0), (5, 3, 0)), 'unexpected GIM layout'
            found[ident] = head + struct.unpack_from('<I', data, head+0x1c)[0], width, height
        if not step:
            break
        p += step
    return found[4], found[5]


def recolour_gim(data):
    """SUZUKI's face art with its pale background turned purple.  Only the
    palette changes, so size, layout and drawing stay exactly the game's."""
    d = bytearray(data)
    _, (start, count, _) = gim_blocks(d)
    pal = np.frombuffer(bytes(d[start:start+count*4]), 'u1').reshape(count, 4).copy()
    paper = pal[pal[:, :3].sum(1).argmax(), :3].astype(float)
    pal[:, :3] = np.round(np.clip(pal[:, :3]/paper, 0, 1)*PURPLE)
    d[start:start+count*4] = pal.tobytes()
    return bytes(d)


def chest_picture():
    """The meter, flat: outlined silver panel, black arrow from its bottom centre.
    The torso stretches the texture's edges, so those stay plain purple."""
    k = 8                                           # drawn large, then reduced
    im = Image.new('RGB', (64*k, 64*k), PURPLE)
    d = ImageDraw.Draw(im)
    d.rectangle([8*k, 8*k, 56*k-1, 56*k-1], fill=BLACK)         # outline
    d.rectangle([11*k, 11*k, 53*k-1, 53*k-1], fill=SILVER)
    base, tip = np.array([32, 51.])*k, np.array([44, 18.])*k
    along = unit(tip-base)
    side = np.array([-along[1], along[0]])
    neck = tip - along*10*k
    d.polygon([tuple(p) for p in (base-side*1.6*k, neck-side*1.6*k,
                                  neck+side*1.6*k, base+side*1.6*k)], fill=BLACK)
    d.polygon([tuple(p) for p in (neck-side*5*k, tip, neck+side*5*k)], fill=BLACK)
    return im.resize((64, 64), Image.Resampling.BOX)


def replace_picture(data, picture):
    """A GIM with a new picture and everything else, size included, unchanged."""
    d = bytearray(data)
    (pixels, width, height), (palette, count, _) = gim_blocks(d)
    assert picture.size == (width, height) and count == 16 and width % 32 == 0
    q = picture.quantize(16, method=Image.Quantize.MAXCOVERAGE, dither=Image.Dither.NONE)
    rgb = np.array(q.getpalette()[:48], 'u1')
    rgb = np.pad(rgb, (0, 48-len(rgb))).reshape(16, 3)
    d[palette:palette+64] = np.column_stack([rgb, np.full(16, 255, 'u1')]).tobytes()
    index = np.array(q, 'u1')
    d[pixels:pixels+width*height//2] = (index[:, 0::2] | index[:, 1::2] << 4).tobytes()
    return bytes(d)


def write_textures(originals, outdir):
    found = sorted(glob.glob(os.path.join(originals, '*SUZUKI[0-9][0-9].GIM')))
    for path in found:
        name = path[-len('SUZUKI00.GIM'):]
        with open(path, 'rb') as f:
            data = recolour_gim(f.read())
        with open(os.path.join(outdir, name), 'wb') as f:
            f.write(data)
    body, = glob.glob(os.path.join(originals, '*T2_SUZUKI_BODY.GIM'))
    with open(body, 'rb') as f:
        data = replace_picture(f.read(), chest_picture())
    with open(os.path.join(outdir, 'T2_SUZUKI_BODY.GIM'), 'wb') as f:
        f.write(data)
    return len(found)


# ----------------------------------------------------------------- build ----

def limb_weights(dvs, nodes, axis):
    """Bone of SUZUKI's original limb at a given height (legs) or reach (arms)."""
    where, bone = [], []
    for i in nodes:
        nd = dvs.nodes[i]
        m = nd.mesh
        P = T.xform(dvs.bind_matrix(nd), m.pos)
        where += list(np.abs(P[:, axis]))
        bone += [m.bones[s[np.argmax(w)]] for s, w in zip(m.slots, m.weights)]
    where, bone = np.array(where), np.array(bone)
    return (lambda x: {int(bone[np.argmin(np.abs(where-abs(x)))]): 1.0}), where, bone


def banded(joint, end, start, radius, sides, at, weight):
    """A straight tube of wide silver bands and thin black ones, with a ring of
    vertices at the joint.  Both colours share their ring positions and
    weights, so the tube stays closed when it bends."""
    wide, thin = 44, 22
    n = max(1, round((end-start+thin)/(wide+thin)))     # silver at both ends
    widths = [wide, thin]*(n-1) + [wide]
    cuts = start + (end-start)*np.cumsum([0]+widths)/sum(widths)
    bands = ([], [])
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        stops = [a, joint, b] if a+1 < joint < b-1 else [a, b]
        for c, d in zip(stops, stops[1:]):
            bands[i % 2].extend(rings([(0, radius), (1, radius)], at(c), at(d), sides,
                                      (SILVER, BLACK)[i % 2]))
    return [[(band, weight)] for band in bands]


def parts(dvs):
    """node -> list of (shape, weights)."""
    out = {}

    def blended(bone_at, joint, axis):
        def weight(p):
            x = abs(p[axis])
            if abs(x-joint) < 1:                    # the ring at the joint: half and half
                return {**{k: .5 for k in bone_at(joint-4)}, **{k: .5 for k in bone_at(joint+4)}}
            return bone_at(x)
        return weight

    for side, grey, black in ((1, 0, 8), (-1, 3, 10)):
        nd = dvs.nodes[black]
        P = T.xform(dvs.bind_matrix(nd), nd.mesh.pos)
        fit_x = np.polyfit(P[:, 2], P[:, 0], 1)

        def at(z, fit=fit_x):
            return np.array([np.polyval(fit, z), 0, z])
        weight = blended(limb_weights(dvs, (black,), 2)[0], 196, 2)
        out[grey], out[black] = banded(196, 334, 48, 24, 6, at, weight)
    for side, grey, black in ((1, 2, 9), (-1, 4, 11)):
        def at(x, side=side):
            return np.array([side*x, 0, 586])
        weight = blended(limb_weights(dvs, (grey, black), 0)[0], 370, 0)
        out[grey], out[black] = banded(370, 650, 72, 17, 6, at, weight)
    head = quad((-201, -200, 939), (201, -200, 939), (201, 202, 939), (-201, 202, 939),
                PURPLE, np.array([0, 0, 1])) + \
        quad((-201, -200, 665), (201, -200, 665), (201, 202, 665), (-201, 202, 665),
             PURPLE, np.array([0, 0, -1]))
    out[25] = [(head, {})]
    out[26] = [(dish(), {})]
    out[27] = [(rings([(0, 11), (1, 11)], (0, 4, 938), (0, 4, 964), 6, SILVER_BACK), {})]
    out[34] = [(foot(-66), {})]
    out[35] = [(foot(66), {})]
    out[37] = [(claw((718, 0, 586), 1), {})]
    out[38] = [(claw((-718, 0, 586), -1), {})]
    return out


def build(template, originals, outdir):
    dvs = T.DVS(open(template, 'rb').read())
    d = dvs.data
    chain = dvs._chain(dvs.table_offset, len(dvs.nodes))
    new = parts(dvs)
    out = bytearray(d[:dvs.table_offset])
    everything, total = [], 0
    for i, (off, nxt) in enumerate(chain):
        nd = dvs.nodes[i]
        start = len(out)
        if i in new:
            m = nd.mesh
            corners, colours = [], []
            for shape, weight in new[i]:
                for p, n, colour in shape:
                    for k in range(3):
                        w = weight(p[k]) if callable(weight) else weight
                        corners.append((p[k], n[k], np.zeros(2), w))
                        colours.append(colour)
            bones = list(m.bones)
            for c in corners:
                bones += [b for b in c[3] if m.bones and b not in bones]
            to_local = np.eye(4) if m.bones else np.linalg.inv(nd.world @ nd.geom)
            body = off + 16 + (128 if struct.unpack_from('<H', d, off+6)[0] else 64)
            # 0x1000: a colour per vertex; material 0: untextured
            chunk, nv, nt = build_mesh(m.flags | 0x1000, 0, corners, colours, False,
                                       bones, to_local)
            out += d[off:body] + chunk
            total += nt
            everything += [c[0] for c in corners]
        else:
            out += d[off:nxt]
            if nd.mesh:
                everything += list(T.xform(dvs.bind_matrix(nd), nd.mesh.pos))
                total += len(nd.mesh.tris)
        struct.pack_into('<I', out, start, len(out)//4)
    f = footer(np.array(everything))
    out[dvs.table_offset-12-len(f):dvs.table_offset-12] = f
    T.DVS(bytes(out))
    os.makedirs(os.path.join(outdir, 'GIM'), exist_ok=True)
    open(os.path.join(outdir, 'SUZUKI.DVS'), 'wb').write(out)
    n = write_textures(originals, os.path.join(outdir, 'GIM'))
    print(f'{n} face textures recoloured, chest texture painted')
    print(f'{len(out)} bytes (SUZUKI: {len(d)}), {total} triangles')


if __name__ == '__main__':
    build(*sys.argv[1:4])
