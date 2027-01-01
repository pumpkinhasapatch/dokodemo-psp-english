#!/usr/bin/env python3
"""dvs_tool.py - 3D model and texture converter, including the "DVS" format of
e.g. TORO.DVS and the PSP "GIM" textures that go with it.

Reverse engineered from sample files, so treat unexplained fields with care.
Needs Python 3.8+, numpy and Pillow (bpy only to read .blend / .fbx).

  dvs_tool.py convert IN OUT            any of these to any other:
      read : .dvs .glb .gltf .obj .ply .stl .dae .blend .fbx
      write: .dvs .glb .obj .ply .stl          (and .gim <-> .png etc.)

  dvs_tool.py convert TORO.DVS toro.glb --textures NEKO/GIM
  dvs_tool.py convert model.fbx model.obj
  dvs_tool.py convert kitten.blend NEKO/TORO.DVS --template TORO.DVS
  dvs_tool.py convert face.png TORO01.GIM --like original/TORO01.GIM

Writing a DVS needs --template: its skeleton, animation targets and material
table are kept and the mesh is replaced.  Textures are written to GIM/ beside
the new DVS, matching the size of originals found in --textures.
  --texture NAME=file.png   picture for one material, e.g. TORO06=angry.png
  --part OBJECT=N           send a named object to mesh part N (see info)
  --scale S                 file units per DVS unit (default: fit the template)
  --up z                    the input file is Z-up

Editing a game model in place (same vertices and faces, lossless):
  dvs_tool.py info   TORO.DVS
  dvs_tool.py export TORO.DVS toro.glb
  dvs_tool.py import TORO.DVS edited.glb NEW.DVS
                     ^template ^your edit ^result

FILE LAYOUT (little endian)
material table, u32 count at 0x14 (kept verbatim)
  ....   root bounding box, then u32 node_count
  nodes  u32 next_node_offset/4
         u16 kind (1 = mesh, 3 = joint), u16 has_parent
         s16 parent_index, s16 -1, u32 0x000000FF
         transform: translation, rest quat, pose quat, scale (4 floats each)
                    + 4x4 geometry offset matrix if has_parent
         [mesh chunk, when kind == 1]
  mesh   u16 3, u16 flags, u16 material (low byte = index), u16 nverts
           flags 0x6000 always, 0x1000 = per-vertex colours, 0x0008 always,
           0x0004 = skinned, 0x0001/0x0002 = unknown
         f32 scale
         s16 position[n][3]     value * scale / 32767    (pad to 4)
         s8  normal[n][3]                                (pad to 4)
         u8  rgba[n][4]  or a single rgba for the mesh if no 0x1000 flag
                                alpha 0x80 = opaque; on textured meshes rgb
                                0x80 = full brightness (PS2 style)
         f32 uv[n][2]           optional, detected from where the next block starts
         f32 scale, s16 bbox_corner[8][3], f32 centre[3], f32 1.0
         skinned only: u32 nbones, {u32 node_index, f32 inverse_bind[16]},
                       then per vertex {s16 bone_slot[4], f32 weight[4]}
         u32 ntris, {u16 a, b, c, 0}     a subset of the faces
         edge / outline lists            (not fully understood, kept verbatim)
         strip groups: u32 ?, u16 nstrips, {u8 count, u8 type, u16 index[count]}
           type 0 = triangle strip, 2 = triangle list, 8 = unidentified;
           the largest type 0/2 group is the complete surface

IMPORT (unlike convert) keeps the template's topology: move/reshape vertices, edit normals,
colours, UVs and weights freely, but do not add or delete vertices or faces.
"""
import argparse, base64, io, json, os, re, struct, sys, tempfile
import xml.etree.ElementTree as ET
from urllib.parse import unquote

import numpy as np
from PIL import Image

U = struct.unpack_from


def quat_matrix(q):
    x, y, z, w = np.array(q, float) / np.linalg.norm(q)
    return np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


class Mesh:
    def __init__(self, d, off, end):
        # self.material is the u16 after the flags; it looks like a material
        # index and does NOT say whether UVs are present.
        tag, self.flags, self.material, n = U('<4H', d, off)
        if tag != 3 or self.flags & 0xEFF0 != 0x6000 or not self.flags & 8:
            raise ValueError(f'unsupported mesh chunk at {off:#x}: {tag:#x} {self.flags:#x}')
        self.off, self.n = off, n
        self.scale = U('<f', d, off+8)[0]
        p = off + 12
        self.o_pos = p
        self.raw_pos = np.frombuffer(d, '<i2', n*3, p).reshape(n, 3).astype(int)
        p = (p + n*6 + 3) & ~3
        self.o_nrm = p
        self.raw_nrm = np.frombuffer(d, 'i1', n*3, p).reshape(n, 3).astype(int)
        p = (p + n*3 + 3) & ~3
        self.o_col = p
        self.per_vertex_col = bool(self.flags & 0x1000)
        ncol = n if self.per_vertex_col else 1
        col = np.frombuffer(d, 'u1', ncol*4, p).reshape(ncol, 4).astype(int)
        self.col = col if self.per_vertex_col else np.repeat(col, n, axis=0)
        p += ncol*4
        # UVs have no reliable flag: the block that follows the vertex data
        # starts by repeating the scale, which tells us where the data ends.
        self.o_uv, self.uv = None, None
        scale_bytes = d[off+8:off+12]
        if d[p:p+4] != scale_bytes:
            if d[p+n*8:p+n*8+4] != scale_bytes:
                raise ValueError(f'cannot locate end of vertex data for mesh at {off:#x}')
            self.o_uv = p
            self.uv = np.frombuffer(d, '<f4', n*2, p).reshape(n, 2).astype(float)
            p += n*8
        self.o_foot = p
        p += 4 + 48 + 16
        self.bones, self.slots, self.weights, self.o_skin = [], None, None, None
        if self.flags & 4:
            nb = U('<I', d, p)[0]
            p += 4
            for _ in range(nb):
                self.bones.append(U('<I', d, p)[0])
                p += 68
            self.o_skin = p
            rec = np.frombuffer(d, np.dtype([('j', '<i2', 4), ('w', '<f4', 4)]), n, p)
            self.slots, self.weights = rec['j'].astype(int), rec['w'].astype(float)
            # unused slots (-1) can hold denormal junk instead of exact zero
            self.weights[(self.slots < 0) | (self.weights < 1e-6)] = 0
            p += n*24
        nt = U('<I', d, p)[0]
        subset = np.frombuffer(d, '<u2', nt*4, p+4).reshape(nt, 4)[:, :3]
        # multiplier from stored rgb to ordinary 0..255 colour
        self.gain = np.array([255/128]*3 + [1.0]) if self.uv is not None else np.ones(4)
        self.pos = self.raw_pos * self.scale / 32767.0
        self.nrm = self.raw_nrm / np.maximum(np.linalg.norm(self.raw_nrm, axis=1), 1)[:, None]
        self.tris = self._find_surface(d, p+4+nt*8, end, subset)

    def rgb(self):
        return np.minimum(self.col[:, :3]*self.gain[:3], 255)

    def _group(self, d, o, end):
        k = U('<H', d, o+4)[0]
        if not 0 < k < 512:
            return None
        p, tris = o+6, []
        for _ in range(k):
            if p+2 > end:
                return None
            count, kind = d[p], d[p+1]
            if count < 2 or kind not in (0, 2) or p+2+2*count > end:
                return None
            if kind == 2 and count % 3:
                return None
            s = U(f'<{count}H', d, p+2)
            if max(s) >= self.n:
                return None
            if kind == 2:       # plain triangle list
                faces = [s[i:i+3] for i in range(0, count, 3)]
            else:               # triangle strip
                faces = [(s[i], s[i+1], s[i+2]) if i % 2 == 0 else (s[i+1], s[i], s[i+2])
                         for i in range(count-2)]
            for t in faces:
                if len(set(t)) == 3:
                    tris.append(t)
            p += 2+2*count
        return tris

    def _find_surface(self, d, start, end, subset):
        """Locate the complete surface group. It must contain every face of the
        explicit triangle list AND wind the same way as the vertex normals;
        both checks are needed to reject other data that happens to parse.
        (A mirrored model winds consistently the other way, which is fine.)"""
        need = {frozenset(map(int, t)) for t in subset}
        best = []
        for o in range(start, end-8, 2):
            t = self._group(d, o, end)
            if (t and len(t) > len(best) and need <= {frozenset(x) for x in t}
                    and max(self._facing(t), 1-self._facing(t)) >= 0.85):
                best = t
        if not best:
            raise ValueError(f'no surface strips found for mesh at {self.off:#x}')
        return np.array(best)

    def _facing(self, tris):
        t = np.array(tris)
        a, b, c = (self.pos[t[:, k]] for k in range(3))
        dot = (np.cross(b-a, c-a) * self.nrm[t].sum(1)).sum(1)
        return (dot > 0).sum() / max(1, (dot != 0).sum())


class Node:
    pass


class DVS:
    def __init__(self, data):
        self.data = bytes(data)
        d = self.data
        if d[:4] != b'DVS\0':
            raise ValueError('not a DVS file')
        # the node table is the first header followed by a chain reaching EOF
        for start in range(8, len(d)-16, 4):
            count = U('<I', d, start-12)[0]
            if 0 < count < 4096 and d[start+12:start+16] == b'\xff\0\0\0' and self._chain(start, count):
                break
        else:
            raise ValueError('node table not found')
        self.table_offset = start
        self.nodes = []
        for i, (off, nxt) in enumerate(self._chain(start, count)):
            nd = Node()
            nd.index = i
            nd.kind, has_parent, nd.parent = U('<HHh', d, off+4)
            f = np.array(U('<16f', d, off+16)).reshape(4, 4)
            nd.t, nd.q, nd.pose_q, nd.s = f[0, :3], f[1], f[2], f[3, :3]
            local = np.eye(4)
            # the game turns the opposite way to quat_matrix: conjugate (checked
            # against where Pierre's own hands sit on his mesh)
            local[:3, :3] = quat_matrix(nd.q).T
            local[:3, 3] = nd.t
            nd.local = local
            nd.world = local if nd.parent < 0 else self.nodes[nd.parent].world @ local
            # nodes with a parent carry a second matrix (row-vector order): an
            # offset for this node's own geometry, not inherited by children
            nd.geom = np.array(U('<16f', d, off+80)).reshape(4, 4).T if has_parent else np.eye(4)
            body = off+16+(128 if has_parent else 64)
            # some kind-1 nodes carry only an 8-byte stub and no geometry
            nd.mesh = Mesh(d, body, nxt) if nd.kind == 1 and nxt-body > 8 else None
            self.nodes.append(nd)

    def _chain(self, p, count):
        out = []
        for _ in range(count):
            if p+16 > len(self.data):
                return None
            nxt = U('<I', self.data, p)[0]*4
            if not p < nxt <= len(self.data):
                return None
            out.append((p, nxt))
            p = nxt
        return out if p == len(self.data) else None

    def parts(self):
        return [n for n in self.nodes if n.mesh]

    def bind_matrix(self, node):
        """Mesh-space -> model space. Skinned vertices are already in model space."""
        return np.eye(4) if node.mesh.bones else node.world @ node.geom


# ---------------------------------------------------------------- common space
# Exchange files are assembled, Y-up and multiplied by `scale`.
ZUP_TO_YUP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], float)


def xform(m, p):
    return p @ m[:3, :3].T + m[:3, 3]


# ---------------------------------------------------------------- GIM textures
# PSP "MIG.00.1PSP": blocks {u16 id, u16, u32 size, u32 next, u32 data}; id 4
# is the picture, 5 its palette.  Both start with a small header giving format
# (0-2 = 16-bit colour, 3 = RGBA8888, 4/5 = 4/8-bit indexed), swizzle and size.
def _gim_blocks(d):
    if d[:8] != b'MIG.00.1':
        raise ValueError('not a little-endian GIM file')
    found, p = {}, 0x10
    while p+16 <= len(d):
        ident, _, _, step = struct.unpack_from('<HHII', d, p)
        if ident in (4, 5) and ident not in found:
            head = p+16
            fmt, order, w, h = U('<4H', d, head+4)
            found[ident] = dict(fmt=fmt, order=order, w=w, h=h,
                                at=head+U('<I', d, head+0x1c)[0])
        if not step:
            break
        p += step
    if 4 not in found:
        raise ValueError('GIM has no picture block')
    return found


def _gim_layout(b):
    """(bits per pixel, bytes per row, stored rows)"""
    bpp = {0: 16, 1: 16, 2: 16, 3: 32, 4: 4, 5: 8}.get(b['fmt'])
    if not bpp:
        raise ValueError(f"GIM pixel format {b['fmt']} is not supported")
    pitch = ((b['w']*bpp+7)//8 + 15) & ~15
    return bpp, pitch, (b['h']+7) & ~7 if b['order'] else b['h']


def _swizzle(rows, pitch, height, undo=False):
    """PSP swizzling stores the picture as tiles of 16 bytes x 8 rows."""
    a = np.frombuffer(rows, 'u1', pitch*height)
    if undo:
        return a.reshape(height//8, pitch//16, 8, 16).swapaxes(1, 2).tobytes()
    return a.reshape(height//8, 8, pitch//16, 16).swapaxes(1, 2).tobytes()


def _colours(d, at, n, fmt):
    if fmt == 3:
        return np.frombuffer(d, 'u1', n*4, at).reshape(n, 4).copy()
    v = np.frombuffer(d, '<u2', n, at).astype(int)
    widths = {0: (5, 6, 5, 0), 1: (5, 5, 5, 1), 2: (4, 4, 4, 4)}[fmt]
    out, shift = [], 0
    for bits in widths:
        top = (1 << bits)-1
        out.append((v >> shift & top)*255//top if bits else np.full(n, 255))
        shift += bits
    return np.stack(out, 1).astype('u1')


def gim_to_image(path):
    d = open(path, 'rb').read()
    blocks = _gim_blocks(d)
    im = blocks[4]
    bpp, pitch, rows = _gim_layout(im)
    w, h = im['w'], im['h']
    data = d[im['at']:im['at']+pitch*rows]
    if im['order']:
        data = _swizzle(data, pitch, rows, undo=True)
    lines = np.frombuffer(data, 'u1').reshape(rows, pitch)[:h]
    if bpp <= 8:
        if 5 not in blocks:
            raise ValueError('indexed GIM without a palette')
        pal = blocks[5]
        colours = np.zeros((256, 4), 'u1')
        found = _colours(d, pal['at'], min(pal['w']*pal['h'], 256), pal['fmt'])
        colours[:len(found)] = found
        if bpp == 4:                        # first pixel in the low nibble
            index = np.stack([lines & 15, lines >> 4], 2).reshape(h, -1)[:, :w]
        else:
            index = lines[:, :w]
        rgba = colours[index]
    else:
        rgba = _colours(lines.tobytes(), 0, h*pitch*8//bpp, im['fmt'])
        rgba = rgba.reshape(h, -1, 4)[:, :w]
    return Image.fromarray(np.ascontiguousarray(rgba), 'RGBA')


def _gim_pixels(img, colours):
    """Palette (colours x RGBA) and per-pixel index for an image."""
    img = img.convert('RGBA')
    if img.getextrema()[3][0] == 255:
        q = img.convert('RGB').quantize(colours, method=Image.Quantize.MEDIANCUT,
                                        kmeans=4, dither=Image.Dither.NONE)
        rgb = np.array(q.getpalette()[:colours*3], 'u1').reshape(-1, 3)
        pal = np.c_[rgb, np.full(len(rgb), 255, 'u1')]
    else:
        q = img.quantize(colours, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        pal = np.frombuffer(bytes(q.getpalette('RGBA')), 'u1').reshape(-1, 4)
    out = np.zeros((colours, 4), 'u1')
    out[:, 3] = 255
    out[:len(pal[:colours])] = pal[:colours]
    return out, np.array(q, 'u1')


def _pack_rows(index, bpp, pitch, rows):
    if bpp == 4:
        index = np.pad(index, ((0, 0), (0, index.shape[1] % 2)))
        index = index[:, 0::2] | index[:, 1::2] << 4
    out = np.zeros((rows, pitch), 'u1')
    out[:index.shape[0], :index.shape[1]] = index
    return out.tobytes()


def image_to_gim(img, path, like=None, bpp=4):
    """Write an indexed GIM.  like: an existing GIM whose size, depth and layout
    are kept exactly (only pixels and palette change).  Otherwise a new one:
    bpp 4 = 16 colours, unswizzled, as the game's faces; 8 = 256, swizzled."""
    if like:
        d = bytearray(open(like, 'rb').read())
        blocks = _gim_blocks(d)
        im, pal = blocks[4], blocks.get(5)
        bits, pitch, rows = _gim_layout(im)
        if bits <= 8 and pal and pal['fmt'] == 3:
            n = pal['w']*pal['h']
            img = img.convert('RGBA').resize((im['w'], im['h']), Image.Resampling.LANCZOS)
            colours, index = _gim_pixels(img, min(n, 1 << bits))
            data = _pack_rows(index, bits, pitch, rows)
            if im['order']:
                data = _swizzle(data, pitch, rows)
            d[im['at']:im['at']+len(data)] = data
            d[pal['at']:pal['at']+colours.size] = colours.tobytes()
            open(path, 'wb').write(d)
            return
        img = img.resize((im['w'], im['h']), Image.Resampling.LANCZOS)
        bpp = 8 if bits > 4 else 4
    colours, index = _gim_pixels(img, 1 << bpp)
    w, h = img.size
    order = int(bpp == 8)
    b = dict(fmt=4 if bpp == 4 else 5, order=order, w=w, h=h)
    _, pitch, rows = _gim_layout(b)
    data = _pack_rows(index, bpp, pitch, rows)
    if order:
        data = _swizzle(data, pitch, rows)

    def block(ident, payload):
        n = 16+len(payload)
        return struct.pack('<HHIII', ident, 0x10, n, n, 16) + payload

    def picture(ident, fmt, order, w, h, depth, data):
        head = struct.pack('<12HIIII4HI', 0x30, 0, fmt, order, w, h, depth, 16,
                           8 if order else 1, 2, 0, 0, 0x30, 0x40, 0x40+len(data), 0,
                           1 if ident == 4 else 2, 1, 3, 1, 0x40)
        return block(ident, head.ljust(0x40, b'\0') + data)

    both = (picture(4, b['fmt'], order, w, h, bpp, data)
            + picture(5, 3, 0, 1 << bpp, 1, 32, colours.tobytes()))
    inner = struct.pack('<HHIII', 3, 0x10, 16+len(both), 16, 16) + both
    root = struct.pack('<HHIII', 2, 0x10, 16+len(inner), 16, 16) + inner
    open(path, 'wb').write(b'MIG.00.1PSP\0\0\0\0\0' + root)


def _material_texture(head, k):
    """The texture reference of material k, or None if it has none.  Records
    start at 24: 36 bytes untextured, 72 with a texture (tag, name...)."""
    p = 24
    for i in range(U('<I', head, 20)[0]):
        ntex = U('<I', head, p)[0]
        if ntex > 1:
            break                               # a layout not understood
        if i == k:
            return head[p+40:p+72] if ntex else None
        p += 72 if ntex else 36
    starts = [m.end() for m in re.finditer(rb'\x80\x00\x01\x03', head)]
    return head[starts[k-1]:starts[k-1]+32] if 0 < k <= len(starts) else None


def texture_names(dvs, mesh):
    """Candidate file stems for a textured mesh.  Material records follow the
    untextured material 0 in order: the material name (TORO01...) and, for
    face textures, a second name (toro_face08...)."""
    head = dvs.data[:dvs.table_offset]
    k = mesh.material & 255
    rec = _material_texture(head, k)
    if rec is None:
        return [f'material{k:02d}']
    names = [rec[:16].split(b'\0')[0].decode('latin1')]
    second = re.match(rb'[a-z]+_face\d+', rec[16:])
    if second:
        names.append(second.group().decode())
    return names


def find_texture(dvs, mesh):
    """(name, PNG bytes or None).  Looks for <name>.png, then <name>.gim."""
    names = texture_names(dvs, mesh)
    folder = dvs.textures or '.'
    files = {f.lower(): f for f in os.listdir(folder)}
    for ext in ('.png', '.gim'):
        for name in names:
            f = files.get(name.lower() + ext)
            if not f:
                continue
            path = os.path.join(folder, f)
            if ext == '.png':
                return name, open(path, 'rb').read()
            buf = io.BytesIO()
            gim_to_image(path).save(buf, 'PNG')
            return name, buf.getvalue()
    return names[0], None


def save_texture(dvs, mesh, out_path):
    """Write <name>.png beside an exported model; returns the file name."""
    name, png = find_texture(dvs, mesh)
    dst = os.path.join(os.path.dirname(os.path.abspath(out_path)), name + '.png')
    if png:
        with open(dst, 'wb') as f:
            f.write(png)
    else:
        print(f'note: no {name}.png/.gim found; the export refers to {name}.png')
    return name + '.png'


def exchange_parts(dvs, scale):
    for nd in dvs.parts():
        m = nd.mesh
        M = ZUP_TO_YUP @ dvs.bind_matrix(nd)
        yield (f'part{nd.index:02d}', nd, xform(M, m.pos)*scale, m.nrm @ M[:3, :3].T)


def write_obj(dvs, path, scale):
    mtl = os.path.splitext(path)[0] + '.mtl'
    mats = {}
    for nd in dvs.parts():
        if nd.mesh.uv is not None:
            png = save_texture(dvs, nd.mesh, path)
            mats[nd.index] = os.path.splitext(png)[0]
    with open(mtl, 'w') as f:
        f.write('newmtl body\nKd 1 1 1\n')
        for name in sorted(set(mats.values())):
            f.write(f'\nnewmtl {name}\nKd 1 1 1\nmap_Kd {name}.png\n')
    base, tbase = 1, 1
    with open(path, 'w') as f:
        f.write(f'mtllib {os.path.basename(mtl)}\n')
        for name, nd, P, N in exchange_parts(dvs, scale):
            m = nd.mesh
            f.write(f'o {name}\n')
            for p, c in zip(P, m.rgb()/255):
                f.write('v %.6f %.6f %.6f %.6f %.6f %.6f\n' % (*p, *c))
            for n in N:
                f.write('vn %.6f %.6f %.6f\n' % tuple(n))
            if m.uv is not None:
                for u, v in m.uv:
                    f.write('vt %.8f %.8f\n' % (u, 1-v))
            f.write(f"usemtl {mats.get(nd.index, 'body')}\n")
            for t in m.tris:
                if m.uv is not None:
                    f.write('f ' + ' '.join(f'{base+i}/{tbase+i}/{base+i}' for i in t) + '\n')
                else:
                    f.write('f ' + ' '.join(f'{base+i}//{base+i}' for i in t) + '\n')
            base += m.n
            tbase += m.n if m.uv is not None else 0


def write_ply(dvs, path, scale):
    V, F, base = [], [], 0
    textures = list(dict.fromkeys(save_texture(dvs, nd.mesh, path)
                                  for nd in dvs.parts() if nd.mesh.uv is not None))
    for _, nd, P, N in exchange_parts(dvs, scale):
        m = nd.mesh
        uv = m.uv if m.uv is not None else np.zeros((m.n, 2))
        for i in range(m.n):
            V.append('%.6f %.6f %.6f %.6f %.6f %.6f %d %d %d %d %.8f %.8f' %
                     (*P[i], *N[i], *np.rint(m.rgb()[i]).astype(int), min(255, m.col[i, 3]*2), uv[i, 0], 1-uv[i, 1]))
        F += ['3 %d %d %d' % tuple(t+base) for t in m.tris]
        base += m.n
    props = [f'float {k}' for k in 'x y z nx ny nz'.split()] + \
            [f'uchar {k}' for k in 'red green blue alpha'.split()] + ['float s', 'float t']
    with open(path, 'w') as f:
        f.write('\n'.join(['ply', 'format ascii 1.0',
                           *[f'comment TextureFile {t}' for t in textures], f'element vertex {len(V)}',
                           *[f'property {p}' for p in props], f'element face {len(F)}',
                           'property list uchar int vertex_indices', 'end_header', *V, *F]) + '\n')


def write_stl(dvs, path, scale):
    out = []
    for _, nd, P, _ in exchange_parts(dvs, scale):
        for t in nd.mesh.tris:
            a, b, c = P[t]
            n = np.cross(b-a, c-a)
            n = n/(np.linalg.norm(n) or 1)
            out.append(struct.pack('<12fH', *n, *a, *b, *c, 0))
    with open(path, 'wb') as f:
        f.write(b'DVS export'.ljust(80, b'\0') + struct.pack('<I', len(out)) + b''.join(out))


# ---------------------------------------------------------------- glTF
def srgb_to_linear(c):
    return np.where(c <= 0.04045, c/12.92, ((c+0.055)/1.055)**2.4)


def linear_to_srgb(c):
    return np.where(c <= 0.0031308, c*12.92, 1.055*np.power(np.maximum(c, 0), 1/2.4)-0.055)


def write_glb(dvs, path, scale):
    blob = bytearray()
    g = {'asset': {'version': '2.0', 'generator': 'dvs_tool'}, 'scene': 0,
         'scenes': [{'nodes': []}], 'nodes': [], 'meshes': [], 'skins': [],
         'accessors': [], 'bufferViews': [],
         'materials': [{'name': 'body', 'doubleSided': False,
                        'pbrMetallicRoughness': {'metallicFactor': 0, 'roughnessFactor': 1}}]}

    def acc(arr, ctype, kind, minmax=False):
        arr = np.ascontiguousarray(arr, {5126: '<f4', 5123: '<u2', 5125: '<u4'}[ctype])
        while len(blob) % 4:
            blob.append(0)
        g['bufferViews'].append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': arr.nbytes})
        blob.extend(arr.tobytes())
        a = {'bufferView': len(g['bufferViews'])-1, 'componentType': ctype,
             'count': len(arr), 'type': kind}
        if minmax:
            a['min'], a['max'] = arr.min(0).tolist(), arr.max(0).tolist()
        g['accessors'].append(a)
        return len(g['accessors'])-1

    def world_y(nd):
        w = ZUP_TO_YUP @ nd.world @ ZUP_TO_YUP.T
        w[:3, 3] *= scale
        return w

    made = {}

    def textured(mesh):
        name, png = find_texture(dvs, mesh)
        if name not in made:
            mat = {'name': name, 'doubleSided': False,
                   'pbrMetallicRoughness': {'metallicFactor': 0, 'roughnessFactor': 1}}
            if png:
                while len(blob) % 4:
                    blob.append(0)
                g['bufferViews'].append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(png)})
                blob.extend(png)
                images = g.setdefault('images', [])
                images.append({'name': name, 'mimeType': 'image/png', 'bufferView': len(g['bufferViews'])-1})
                g.setdefault('textures', []).append({'source': len(images)-1})
                mat['pbrMetallicRoughness']['baseColorTexture'] = {'index': len(g['textures'])-1}
            else:
                print(f'note: no {name}.png/.gim found; material {name} has no image')
            made[name] = len(g['materials'])
            g['materials'].append(mat)
        return made[name]

    used = {b for n in dvs.parts() for b in n.mesh.bones}
    used |= {n.index for n in dvs.parts() if not n.mesh.bones}
    for b in list(used):
        while b >= 0:
            used.add(b)
            b = dvs.nodes[b].parent
    node_of = {}
    for i in sorted(used):
        nd = dvs.nodes[i]
        W = world_y(nd)
        L = W if nd.parent < 0 else np.linalg.inv(world_y(dvs.nodes[nd.parent])) @ W
        node_of[i] = len(g['nodes'])
        g['nodes'].append({'name': f'joint{i:02d}', 'matrix': L.T.ravel().tolist(),
                           'extras': {'pose_quat': nd.pose_q.tolist()}})
        if nd.parent < 0:
            g['scenes'][0]['nodes'].append(node_of[i])
        else:
            g['nodes'][node_of[nd.parent]].setdefault('children', []).append(node_of[i])

    for name, nd, P, N in exchange_parts(dvs, scale):
        m = nd.mesh
        col = np.c_[srgb_to_linear(m.rgb()/255), np.minimum(m.col[:, 3]/128, 1)]
        ids = np.c_[np.arange(m.n), np.zeros(m.n)]
        attr = {}
        node = {'name': name}
        if not m.bones:     # rigid part: keep local vertices, hang it on its joint
            inv = np.linalg.inv(world_y(nd))
            P = xform(inv, P)
            N = N @ inv[:3, :3].T
        attr['POSITION'] = acc(P, 5126, 'VEC3', True)
        attr['NORMAL'] = acc(N, 5126, 'VEC3')
        attr['COLOR_0'] = acc(col, 5126, 'VEC4')
        attr['TEXCOORD_0'] = acc(m.uv if m.uv is not None else np.zeros((m.n, 2)), 5126, 'VEC2')
        attr['TEXCOORD_1'] = acc(ids, 5126, 'VEC2')     # original vertex numbers
        if m.bones:
            joints = np.where(m.weights > 0, m.slots, 0)
            attr['JOINTS_0'] = acc(joints, 5123, 'VEC4')
            attr['WEIGHTS_0'] = acc(m.weights, 5126, 'VEC4')
            ibm = [np.linalg.inv(world_y(dvs.nodes[b])).T.ravel() for b in m.bones]
            g['skins'].append({'joints': [node_of[b] for b in m.bones],
                               'inverseBindMatrices': acc(np.array(ibm), 5126, 'MAT4')})
            node['skin'] = len(g['skins'])-1
        g['meshes'].append({'name': name, 'primitives': [{
            'attributes': attr, 'indices': acc(m.tris.ravel(), 5123, 'SCALAR'),
            'material': textured(m) if m.uv is not None else 0}]})
        node['mesh'] = len(g['meshes'])-1
        g['nodes'].append(node)
        if m.bones:
            g['scenes'][0]['nodes'].append(len(g['nodes'])-1)
        else:
            g['nodes'][node_of[nd.index]] \
                .setdefault('children', []).append(len(g['nodes'])-1)

    while len(blob) % 4:
        blob.append(0)
    g['buffers'] = [{'byteLength': len(blob)}]
    js = json.dumps(g, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 28+len(js)+len(blob)))
        f.write(struct.pack('<I4s', len(js), b'JSON') + js)
        f.write(struct.pack('<I4s', len(blob), b'BIN\0') + bytes(blob))


# ---------------------------------------------------------------- readers
# Each returns {part_name: dict(pos, nrm, col, uv, weights)} indexed by the
# ORIGINAL vertex number; values are None when the file does not carry them.
def _blank(m):
    return dict(pos=np.full((m.n, 3), np.nan), nrm=None, col=None, uv=None, skin=None)


def _put(rec, key, ids, values, n):
    if rec[key] is None:
        rec[key] = np.full((n, values.shape[1]), np.nan)
    rec[key][ids] = values


def read_glb(dvs, path, scale):
    raw = open(path, 'rb').read()
    if raw[:4] == b'glTF':
        jl = U('<I', raw, 12)[0]
        g = json.loads(raw[20:20+jl])
        buffers = [raw[28+jl:]]
    else:
        g = json.loads(raw)
        import base64
        buffers = [base64.b64decode(b['uri'].split(',', 1)[1]) if b['uri'].startswith('data:')
                   else open(os.path.join(os.path.dirname(path), b['uri']), 'rb').read()
                   for b in g['buffers']]

    def get(i):
        a = g['accessors'][i]
        bv = g['bufferViews'][a['bufferView']]
        dt = np.dtype({5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4',
                       5126: '<f4'}[a['componentType']])
        nc = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]
        off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        stride = bv.get('byteStride', dt.itemsize*nc)
        arr = np.array([np.frombuffer(buffers[bv['buffer']], dt, nc, off+k*stride)
                        for k in range(a['count'])]).astype(float)
        if a.get('normalized'):
            arr /= np.iinfo(dt).max
        return arr

    def local(n):
        if 'matrix' in n:
            return np.array(n['matrix']).reshape(4, 4).T
        M = np.eye(4)
        M[:3, :3] = quat_matrix(n.get('rotation', [0, 0, 0, 1])) * np.array(n.get('scale', [1, 1, 1]))
        M[:3, 3] = n.get('translation', [0, 0, 0])
        return M

    parent = {c: i for i, n in enumerate(g['nodes']) for c in n.get('children', [])}

    def world(i):
        M = local(g['nodes'][i])
        return world(parent[i]) @ M if i in parent else M

    byname = {f'part{n.index:02d}': n for n in dvs.parts()}
    out = {}
    for i, node in enumerate(g['nodes']):
        if 'mesh' not in node:
            continue
        mo = re.search(r'part\d\d', node.get('name', '') + ' ' + g['meshes'][node['mesh']].get('name', ''))
        if not mo or mo.group() not in byname:
            continue
        nd = byname[mo.group()]
        m = nd.mesh
        rec = out.setdefault(mo.group(), _blank(m))
        W = np.eye(4) if 'skin' in node else world(i)
        for prim in g['meshes'][node['mesh']]['primitives']:
            at = prim['attributes']
            if 'TEXCOORD_1' not in at:
                raise ValueError('TEXCOORD_1 (vertex ids) is missing: export every UV map')
            ids = np.rint(get(at['TEXCOORD_1'])[:, 0]).astype(int)
            if ids.min() < 0 or ids.max() >= m.n:
                raise ValueError(f'{mo.group()}: vertex id out of range (second UV map edited?)')
            _put(rec, 'pos', ids, xform(W, get(at['POSITION'])), m.n)
            if 'NORMAL' in at:
                _put(rec, 'nrm', ids, get(at['NORMAL']) @ np.linalg.inv(W[:3, :3]), m.n)
            if 'COLOR_0' in at:
                c = get(at['COLOR_0'])
                rgb = linear_to_srgb(c[:, :3])*255
                a = c[:, 3]*128 if c.shape[1] == 4 else np.full(len(c), 128)
                _put(rec, 'col', ids, np.c_[rgb, a], m.n)
            if 'TEXCOORD_0' in at and m.uv is not None:
                _put(rec, 'uv', ids, get(at['TEXCOORD_0']), m.n)
            if 'skin' in node and m.bones and 'WEIGHTS_0' in at:
                skin = g['skins'][node['skin']]
                names = [g['nodes'][j].get('name', '') for j in skin['joints']]
                J, Wt = get(at['JOINTS_0']).astype(int), get(at['WEIGHTS_0'])
                full = np.zeros((len(ids), len(m.bones)))
                for k in range(J.shape[1]):
                    for v in np.nonzero(Wt[:, k] > 1e-5)[0]:
                        jm = re.search(r'joint(\d+)', names[J[v, k]])
                        if not jm or int(jm.group(1)) not in m.bones:
                            raise ValueError(f'{mo.group()}: weighted to {names[J[v, k]]}, '
                                             'which is not in this part\'s bone list')
                        full[v, m.bones.index(int(jm.group(1)))] += Wt[v, k]
                _put(rec, 'skin', ids, full, m.n)
    return out


def read_obj(dvs, path, scale):
    V, C, VT, VN, objs, cur = [], [], [], [], {}, None
    for line in open(path):
        t = line.split()
        if not t:
            continue
        if t[0] == 'v':
            V.append([float(x) for x in t[1:4]])
            C.append([float(x) for x in t[4:7]] if len(t) >= 7 else None)
            if cur:
                cur['v'].append(len(V)-1)
        elif t[0] == 'vt':
            VT.append([float(x) for x in t[1:3]])
        elif t[0] == 'vn':
            VN.append([float(x) for x in t[1:4]])
        elif t[0] in ('o', 'g'):
            mo = re.search(r'part\d\d', line)
            if mo:
                cur = objs.setdefault(mo.group(), {'v': [], 'f': []})
        elif t[0] == 'f' and cur:
            cur['f'] += [c.split('/') for c in t[1:]]
    out = {}
    for nd in dvs.parts():
        name, m = f'part{nd.index:02d}', nd.mesh
        if name not in objs:
            continue
        o = objs[name]
        if len(o['v']) != m.n:
            raise ValueError(f"{name}: {len(o['v'])} vertices, template has {m.n}. "
                             'Keep vertex count and order, or use .glb.')
        rec = out[name] = _blank(m)
        rec['pos'] = np.array([V[i] for i in o['v']])
        if all(C[i] for i in o['v']):
            rec['col'] = np.c_[np.array([C[i] for i in o['v']])*255, np.full(m.n, np.nan)]
        local = {g: k for k, g in enumerate(o['v'])}
        for c in o['f']:
            vi = int(c[0])
            k = local[vi-1 if vi > 0 else len(V)+vi]
            if len(c) > 1 and c[1] and m.uv is not None:
                u, v = VT[int(c[1])-1]
                _put(rec, 'uv', [k], np.array([[u, 1-v]]), m.n)
            if len(c) > 2 and c[2]:
                _put(rec, 'nrm', [k], np.array([VN[int(c[2])-1]]), m.n)
    return out


def read_ply(dvs, path, scale):
    with open(path, 'rb') as f:
        if f.readline().strip() != b'ply' or b'ascii' not in f.readline():
            raise ValueError('only ASCII PLY is supported')
        nv, props, element = 0, [], None
        for line in f:
            t = line.decode().split()
            if t[0] == 'element':
                element = t[1]
                nv = int(t[2]) if element == 'vertex' else nv
            elif t[0] == 'property' and element == 'vertex':
                props.append(t[-1])
            elif t[0] == 'end_header':
                break
        rows = np.array([f.readline().split() for _ in range(nv)], float)
    total = sum(n.mesh.n for n in dvs.parts())
    if nv != total:
        raise ValueError(f'PLY has {nv} vertices, template has {total}; keep count and order')
    col = lambda *k: rows[:, [props.index(x) for x in k]]
    out, base = {}, 0
    for nd in dvs.parts():
        m = nd.mesh
        s = slice(base, base+m.n)
        base += m.n
        rec = out[f'part{nd.index:02d}'] = _blank(m)
        rec['pos'] = col('x', 'y', 'z')[s]
        if 'nx' in props:
            rec['nrm'] = col('nx', 'ny', 'nz')[s]
        if 'red' in props:
            a = col('alpha')[s]/2 if 'alpha' in props else np.full((m.n, 1), np.nan)
            rec['col'] = np.c_[col('red', 'green', 'blue')[s], a]
        if m.uv is not None and 's' in props:
            uv = col('s', 't')[s]
            rec['uv'] = np.c_[uv[:, 0], 1-uv[:, 1]]
    return out


def read_stl(dvs, path, scale):
    raw = open(path, 'rb').read()
    if len(raw) >= 84 and len(raw) == 84+50*U('<I', raw, 80)[0]:
        T = np.array([U('<9f', raw, 96+50*i) for i in range(U('<I', raw, 80)[0])]).reshape(-1, 3, 3)
    else:
        T = np.array([line.split()[1:4] for line in raw.decode().splitlines()
                      if line.strip().startswith('vertex')], float).reshape(-1, 3, 3)
    total = sum(len(n.mesh.tris) for n in dvs.parts())
    if len(T) != total:
        raise ValueError(f'STL has {len(T)} triangles, template has {total}; keep count and order')
    out, k = {}, 0
    for nd in dvs.parts():
        rec = out[f'part{nd.index:02d}'] = _blank(nd.mesh)
        for t in nd.mesh.tris:
            rec['pos'][t] = T[k]
            k += 1
    return out


# ---------------------------------------------------------------- DVS writer
def patch(dvs, edits, scale):
    """Write edits into a copy of the template. Values that only differ by
    quantisation noise are left alone, so an untouched export re-imports
    byte-for-byte identical."""
    buf = bytearray(dvs.data)
    report = []
    for nd in dvs.parts():
        name, m = f'part{nd.index:02d}', nd.mesh
        e = edits.get(name)
        if e is None:
            report.append(f'{name}: not in input, left unchanged')
            continue
        M = ZUP_TO_YUP @ dvs.bind_matrix(nd)
        changed = []

        have = ~np.isnan(e['pos']).any(1)
        if not have.all():
            report.append(f'{name}: {int((~have).sum())} vertices absent from input, kept')
        new = m.pos.copy()
        new[have] = xform(np.linalg.inv(M), e['pos'][have]/scale)
        step = m.scale/32767
        moved = np.abs(new - m.pos).max(1) > max(step*0.75, 2e-3)
        if moved.any():
            new[~moved] = m.pos[~moved]
            s = m.scale
            peak = float(np.abs(new).max())
            if peak > s:                      # grow the quantisation range
                s = peak
                q = np.rint(new/s*32767)
            else:
                q = m.raw_pos.copy()
                q[moved] = np.rint(new[moved]/s*32767)
            q = q.astype('<i2')
            buf[m.o_pos:m.o_pos+m.n*6] = q.tobytes()
            real = q*np.float32(s)/32767
            lo, hi = real.min(0), real.max(0)
            corners = [[(hi if i >> a & 1 else lo)[a] for a in range(3)] for i in range(8)]
            struct.pack_into('<f', buf, m.off+8, s)
            struct.pack_into('<f', buf, m.o_foot, s)
            buf[m.o_foot+4:m.o_foot+52] = np.rint(np.array(corners)/s*32767).astype('<i2').tobytes()
            struct.pack_into('<3f', buf, m.o_foot+52, *((lo+hi)/2))
            changed.append(f'{int(moved.sum())} positions')

        if e['nrm'] is not None:
            n = e['nrm'] @ M[:3, :3]          # inverse rotation
            ln = np.linalg.norm(n, axis=1)
            ok = ~np.isnan(ln) & (ln > 1e-6)
            n[ok] /= ln[ok, None]
            diff = ok.copy()
            diff[ok] = (n[ok]*m.nrm[ok]).sum(1) < np.cos(np.radians(1.5))
            if diff.any():
                q = m.raw_nrm.copy()
                q[diff] = np.rint(n[diff]*126)
                buf[m.o_nrm:m.o_nrm+m.n*3] = q.astype('i1').tobytes()
                changed.append(f'{int(diff.sum())} normals')

        if e['col'] is not None:
            shown = np.c_[m.rgb(), m.col[:, 3]]
            # rgb arrives as displayed colour, alpha already in file units
            c = np.where(np.isnan(e['col']), shown, np.clip(e['col'], 0, 255))
            tol = np.abs(c - shown)
            tol[:, 3] = np.where((c[:, 3] >= 128) & (m.col[:, 3] >= 128), 0, tol[:, 3])
            diff = (tol > 1.5).any(1)
            if diff.any():
                q = m.col.copy()
                q[diff] = np.clip(np.rint(c[diff]/m.gain), 0, 255)
                if m.per_vertex_col:
                    buf[m.o_col:m.o_col+m.n*4] = q.astype('u1').tobytes()
                    changed.append(f'{int(diff.sum())} colours')
                elif (q == q[diff][0]).all():
                    buf[m.o_col:m.o_col+4] = q[0].astype('u1').tobytes()
                    changed.append('mesh colour')
                else:
                    report.append(f'{name}: has ONE colour for the whole mesh; '
                                  'mixed vertex colours ignored')

        if e['uv'] is not None and m.uv is not None:
            diff = (~np.isnan(e['uv']).any(1)) & (np.abs(e['uv']-m.uv).max(1) > 1e-5)
            if diff.any():
                q = m.uv.astype('<f4')
                q[diff] = e['uv'][diff]
                buf[m.o_uv:m.o_uv+m.n*8] = q.tobytes()
                changed.append(f'{int(diff.sum())} UVs')

        if e['skin'] is not None:
            old = np.zeros((m.n, len(m.bones)))
            for k in range(4):
                sel = m.weights[:, k] > 0
                old[np.nonzero(sel)[0], m.slots[sel, k]] += m.weights[sel, k]
            w = e['skin']
            ok = ~np.isnan(w).any(1) & (np.nan_to_num(w).sum(1) > 0)
            diff = ok.copy()
            diff[ok] = np.abs(w[ok]/w[ok].sum(1)[:, None] - old[ok]).max(1) > 1e-3
            for v in np.nonzero(diff)[0]:
                top = np.argsort(-w[v])[:4]
                top = top[w[v, top] > 0]
                vals = w[v, top]/w[v, top].sum()
                pad = 4-len(top)
                struct.pack_into('<4h4f', buf, m.o_skin+24*v,
                                 *top, *[-1]*pad, *vals, *[0.0]*pad)
            if diff.any():
                changed.append(f'{int(diff.sum())} skin weights')

        report.append(f"{name}: {', '.join(changed) if changed else 'unchanged'}")
    # never hand back a file that reads differently from the template
    out = bytes(buf)
    try:
        same = all(np.array_equal(a.mesh.tris, b.mesh.tris)
                   for a, b in zip(dvs.parts(), DVS(out).parts()))
    except ValueError:
        same = False
    if not same:
        raise ValueError('edited normals/positions disagree too much with each other; '
                         'recalculate normals and export again')
    return out, report


# ---------------------------------------------------------------- any model
# A model from any exchange format becomes a list of surfaces in glTF space
# (Y up, front +Z): pos, nrm, uv (v down) or None, col (sRGB rgba 0..255,
# one per vertex), tris, image (PIL or None), material name, object name.
def surface(name, pos, tris, nrm=None, uv=None, col=None, image=None,
            material='body', joints=None):
    pos = np.asarray(pos, float)
    tris = np.asarray(tris, int).reshape(-1, 3)
    if col is None:
        col = np.full((len(pos), 4), 255.0)
    col = np.array(col, float)
    return dict(name=name, pos=pos, tris=tris, nrm=nrm, uv=uv, col=col, image=image,
                material=material, joints=joints)


def smooth_normals(pos, tris, crease=60):
    """Corner normals (ntris, 3, 3), sharp where faces fold past `crease`."""
    cross = np.cross(pos[tris[:, 1]]-pos[tris[:, 0]], pos[tris[:, 2]]-pos[tris[:, 0]])
    flat = cross/(np.linalg.norm(cross, axis=1)[:, None]+1e-20)
    _, weld = np.unique(np.round(pos, 6), axis=0, return_inverse=True)
    weld = weld.ravel()
    around = {}
    for f, t in enumerate(weld[tris].tolist()):
        for v in t:
            around.setdefault(v, []).append(f)
    out = np.zeros((len(tris), 3, 3))
    limit = np.cos(np.radians(crease))
    for f, t in enumerate(weld[tris].tolist()):
        for k, v in enumerate(t):
            fs = [g for g in around[v] if flat[g] @ flat[f] > limit] or [f]
            n = cross[fs].sum(0)
            out[f, k] = n/(np.linalg.norm(n)+1e-20)
    return out


def _image(source):
    try:
        im = Image.open(source)
        im.load()
        return im.convert('RGBA')
    except (OSError, ValueError) as err:
        print(f'note: texture not loaded ({err})')
        return None


def _open_texture(path):
    if not os.path.isfile(path):
        print(f'note: texture {path} not found')
        return None
    return gim_to_image(path) if path.lower().endswith('.gim') else _image(path)


def load_gltf(path):
    raw = open(path, 'rb').read()
    folder = os.path.dirname(os.path.abspath(path))
    if raw[:4] == b'glTF':
        jl = U('<I', raw, 12)[0]
        g, binary = json.loads(raw[20:20+jl]), raw[28+jl:]
    else:
        g, binary = json.loads(raw), None

    def resource(uri):
        if uri.startswith('data:'):
            return base64.b64decode(uri.split(',', 1)[1])
        return open(os.path.join(folder, unquote(uri)), 'rb').read()

    buffers = [resource(b['uri']) if 'uri' in b else binary for b in g.get('buffers', [])]
    if any('KHR_draco' in x or 'meshopt' in x for x in g.get('extensionsRequired', [])):
        raise ValueError('compressed glTF is not supported; export without Draco/meshopt')

    def get(i):
        a = g['accessors'][i]
        dt = np.dtype({5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4',
                       5126: '<f4'}[a['componentType']])
        nc = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]
        bv = g['bufferViews'][a['bufferView']]
        off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        stride = bv.get('byteStride', dt.itemsize*nc)
        data = buffers[bv['buffer']]
        arr = np.array([np.frombuffer(data, dt, nc, off+k*stride)
                        for k in range(a['count'])]).astype(float)
        if a.get('normalized'):
            arr /= np.iinfo(dt).max
        return arr

    def local(n):
        if 'matrix' in n:
            return np.array(n['matrix']).reshape(4, 4).T
        M = np.eye(4)
        M[:3, :3] = quat_matrix(n.get('rotation', [0, 0, 0, 1])) * np.array(n.get('scale', [1, 1, 1]))
        M[:3, 3] = n.get('translation', [0, 0, 0])
        return M

    parent = {c: i for i, n in enumerate(g['nodes']) for c in n.get('children', [])}

    def world(i):
        M = local(g['nodes'][i])
        return world(parent[i]) @ M if i in parent else M

    images = {}

    def image(i):
        if i not in images:
            im = g['images'][i]
            if 'bufferView' in im:
                bv = g['bufferViews'][im['bufferView']]
                s = bv.get('byteOffset', 0)
                data = buffers[bv['buffer']][s:s+bv['byteLength']]
            else:
                data = resource(im['uri'])
            images[i] = _image(io.BytesIO(data))
        return images[i]

    out = []
    for i, node in enumerate(g.get('nodes', [])):
        if 'mesh' not in node:
            continue
        mesh = g['meshes'][node['mesh']]
        name = node.get('name') or mesh.get('name') or f'mesh{i}'
        for prim in mesh['primitives']:
            at = prim['attributes']
            if prim.get('mode', 4) != 4:
                print(f'note: {name}: only triangle primitives are read')
                continue
            P = get(at['POSITION'])
            N = get(at['NORMAL']) if 'NORMAL' in at else None
            joints = None
            if 'skin' in node and 'JOINTS_0' in at:           # pose at rest
                skin = g['skins'][node['skin']]
                ibm = (get(skin['inverseBindMatrices']).reshape(-1, 4, 4).swapaxes(1, 2)
                       if 'inverseBindMatrices' in skin else [np.eye(4)]*len(skin['joints']))
                mats = np.array([world(j) @ ibm[k] for k, j in enumerate(skin['joints'])])
                J, W = get(at['JOINTS_0']).astype(int), get(at['WEIGHTS_0'])
                W = W/np.maximum(W.sum(1), 1e-9)[:, None]
                M = np.einsum('vk,vkij->vij', W, mats[J])
                P = np.einsum('vij,vj->vi', M[:, :3, :3], P) + M[:, :3, 3]
                if N is not None:
                    N = np.einsum('vij,vj->vi', M[:, :3, :3], N)
                names = [g['nodes'][j].get('name', '') for j in skin['joints']]
                joints = [{names[j]: float(w) for j, w in zip(J[v], W[v]) if w > 1e-5}
                          for v in range(len(P))]
            else:
                M = world(i)
                P = xform(M, P)
                if N is not None:
                    N = N @ np.linalg.inv(M[:3, :3])
                if np.linalg.det(M[:3, :3]) < 0:
                    prim = dict(prim, flipped=True)
            if N is not None:
                N = N/(np.linalg.norm(N, axis=1)[:, None]+1e-20)
            tris = (get(prim['indices']).ravel().astype(int) if 'indices' in prim
                    else np.arange(len(P))).reshape(-1, 3)
            if prim.get('flipped'):
                tris = tris[:, ::-1]
            mat = g['materials'][prim['material']] if 'material' in prim else {}
            pbr = mat.get('pbrMetallicRoughness', {})
            factor = np.array(pbr.get('baseColorFactor', [1, 1, 1, 1]), float)
            col = np.tile(factor, (len(P), 1))
            if 'COLOR_0' in at:
                c = get(at['COLOR_0'])
                col[:, :c.shape[1]] *= c
            col = np.c_[linear_to_srgb(np.clip(col[:, :3], 0, 1)), col[:, 3]]*255
            tex = pbr.get('baseColorTexture')
            img, uv = None, None
            if tex is not None:
                img = image(g['textures'][tex['index']]['source'])
                key = f"TEXCOORD_{tex.get('texCoord', 0)}"
                uv = get(at[key]) if img is not None and key in at else None
            out.append(surface(name, P, tris, N, uv, col, img if uv is not None else None,
                               mat.get('name', 'body'), joints))
    return out


def load_obj(path):
    folder = os.path.dirname(os.path.abspath(path))
    materials, V, C, VT, VN, groups = {}, [], [], [], [], {}
    name, material = 'mesh', 'body'
    for line in open(path, encoding='utf-8', errors='replace'):
        t = line.split()
        if not t or t[0].startswith('#'):
            continue
        key, rest = t[0], line.strip()[len(t[0]):].strip()
        if key == 'mtllib':
            lib, current = os.path.join(folder, rest), None
            if os.path.isfile(lib):
                for row in open(lib, encoding='utf-8', errors='replace'):
                    r = row.split()
                    if not r:
                        continue
                    if r[0] == 'newmtl':
                        current = materials.setdefault(' '.join(r[1:]), {})
                    elif current is not None and r[0] == 'Kd':
                        current['kd'] = [float(x) for x in r[1:4]]
                    elif current is not None and r[0] == 'map_Kd':
                        file = row.strip()[6:].strip()
                        if file.startswith('-'):
                            file = r[-1]
                        current['map'] = os.path.join(folder, file.replace('\\', '/'))
        elif key == 'v':
            V.append([float(x) for x in t[1:4]])
            C.append([float(x) for x in t[4:7]] if len(t) >= 7 else None)
        elif key == 'vt':
            VT.append([float(t[1]), 1-float(t[2]) if len(t) > 2 else 1.0])
        elif key == 'vn':
            VN.append([float(x) for x in t[1:4]])
        elif key in ('o', 'g'):
            name = rest or 'mesh'
        elif key == 'usemtl':
            material = rest
        elif key == 'f':
            corners = []
            for c in t[1:]:
                i = (c.split('/') + ['', ''])[:3]
                corners.append(tuple(None if not x else (int(x)-1 if int(x) > 0 else n+int(x))
                                     for x, n in zip(i, (len(V), len(VT), len(VN)))))
            faces = groups.setdefault((name, material), [])
            faces += [(corners[0], corners[k], corners[k+1]) for k in range(1, len(corners)-1)]
    out, images = [], {}
    for (name, material), faces in groups.items():
        index = {}
        tris = [[index.setdefault(c, len(index)) for c in f] for f in faces]
        keys = list(index)
        info = materials.get(material, {})
        if info.get('map') and info['map'] not in images:
            images[info['map']] = _open_texture(info['map'])
        img = images.get(info.get('map'))
        has_uv = all(k[1] is not None for k in keys)
        # a textured material's Kd is only a tint: most exporters leave it grey
        kd = np.array(info.get('kd', [1, 1, 1]) if img is None else [1, 1, 1])
        col = np.array([(np.array(C[k[0]]) if C[k[0]] else kd)*255 for k in keys])
        out.append(surface(
            name, [V[k[0]] for k in keys], tris,
            np.array([VN[k[2]] for k in keys]) if all(k[2] is not None for k in keys) else None,
            np.array([VT[k[1]] for k in keys]) if img is not None and has_uv else None,
            np.c_[col, np.full(len(keys), 255)], img if has_uv else None, material))
    return out


def load_ply(path):
    types = {'char': 'i1', 'uchar': 'u1', 'short': 'i2', 'ushort': 'u2', 'int': 'i4',
             'uint': 'u4', 'float': 'f4', 'double': 'f8', 'int8': 'i1', 'uint8': 'u1',
             'int16': 'i2', 'uint16': 'u2', 'int32': 'i4', 'uint32': 'u4',
             'float32': 'f4', 'float64': 'f8'}
    with open(path, 'rb') as f:
        if f.readline().strip() != b'ply':
            raise ValueError('not a PLY file')
        fmt, elements, texture = 'ascii', [], None
        for line in f:
            t = line.decode('latin1').split()
            if not t:
                continue
            if t[0] == 'format':
                fmt = t[1]
            elif t[0] == 'comment' and len(t) > 2 and t[1] == 'TextureFile':
                texture = texture or ' '.join(t[2:])
            elif t[0] == 'element':
                elements.append((t[1], int(t[2]), []))
            elif t[0] == 'property':
                elements[-1][2].append(t[1:])
            elif t[0] == 'end_header':
                break
        body = f.read()
    order = '>' if 'big' in fmt else '<'
    tokens, pos, data = body.split() if fmt == 'ascii' else None, 0, {}

    def take(kind, n=1):
        nonlocal pos
        if tokens is not None:
            v = [float(x) for x in tokens[pos:pos+n]]
            pos += n
            return v
        v = np.frombuffer(body, order+types[kind], n, pos)
        pos += v.nbytes
        return v.tolist()

    for name, count, props in elements:
        rows = data[name] = []
        for _ in range(count):
            row = {}
            for p in props:
                if p[0] == 'list':
                    n = int(take(p[1])[0])
                    row[p[3]] = take(p[2], n)
                else:
                    row[p[1]] = take(p[0])[0]
            rows.append(row)
    V = data['vertex']
    col = lambda *k: np.array([[r[x] for x in k] for r in V], float)
    tris = []
    for r in data.get('face', []):
        f = [int(i) for i in (r.get('vertex_indices') or r.get('vertex_index'))]
        tris += [(f[0], f[k], f[k+1]) for k in range(1, len(f)-1)]
    keys = V[0].keys()
    rgba = np.full((len(V), 4), 255.0)
    if 'red' in keys:
        rgba[:, :3] = col('red', 'green', 'blue')
    if 'alpha' in keys:
        rgba[:, 3] = col('alpha')[:, 0]
    img, uv = None, None
    for pair in (('s', 't'), ('u', 'v'), ('texture_u', 'texture_v')):
        if texture and pair[0] in keys:
            img = _open_texture(os.path.join(os.path.dirname(os.path.abspath(path)), texture))
            if img is not None:
                uv = col(*pair)*[1, -1] + [0, 1]
            break
    return [surface('mesh', col('x', 'y', 'z'), tris, col('nx', 'ny', 'nz') if 'nx' in keys else None,
                    uv, rgba, img)]


def load_stl(path):
    raw = open(path, 'rb').read()
    if len(raw) >= 84 and len(raw) == 84+50*U('<I', raw, 80)[0]:
        P = np.array([U('<9f', raw, 96+50*i) for i in range(U('<I', raw, 80)[0])]).reshape(-1, 3)
    else:
        P = np.array([line.split()[1:4] for line in raw.decode('latin1').splitlines()
                      if line.strip().startswith('vertex')], float)
    return [surface('mesh', P, np.arange(len(P)).reshape(-1, 3))]


def load_dae(path):
    """COLLADA geometry, materials and textures (no skin weights)."""
    root = ET.parse(path).getroot()
    for e in root.iter():
        e.tag = e.tag.split('}')[-1]
    ids = {e.get('id'): e for e in root.iter() if e.get('id')}
    folder = os.path.dirname(os.path.abspath(path))
    ref = lambda s: ids[s.lstrip('#')]

    def source(i):
        s = ref(i)
        if s.tag == 'vertices':
            return source(s.find("input[@semantic='POSITION']").get('source'))
        a = s.find('.//accessor')
        stride = int(a.get('stride', 1))
        return np.array(s.find('float_array').text.split(), float).reshape(-1, stride)

    unit = root.find('asset/unit')
    meter = float(unit.get('meter', 1)) if unit is not None else 1.0
    up = (root.findtext('asset/up_axis') or 'Y_UP').strip()
    base = np.eye(4)*meter
    base[3, 3] = 1
    if up == 'Z_UP':
        base = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]]) @ base
    images = {}

    def material(i):
        """(name, rgb 0..1, image or None)"""
        m = ref(i)
        effect = ref(m.find('instance_effect').get('url'))
        shade = effect.find('.//diffuse')
        rgb, img = [1, 1, 1], None
        if shade is not None and shade.find('color') is not None:
            rgb = [float(x) for x in shade.find('color').text.split()[:3]]
        tex = shade.find('texture') if shade is not None else None
        if tex is not None:
            key = tex.get('texture')
            params = {p.get('sid'): p for p in effect.iter('newparam')}
            if key in params:
                key = params[key].findtext('.//source')
                key = params[key].findtext('.//init_from') if key in params else key
            file = ids[key].find('init_from') if key in ids else None
            if file is not None:
                name = unquote((file.findtext('ref') or file.text).strip())
                name = re.sub(r'^file:/*(?=[A-Za-z]:)|^file://', '', name).replace('\\', '/')
                full = os.path.join(folder, name)
                if not os.path.isfile(full):
                    full = os.path.join(folder, os.path.basename(name))
                if full not in images:
                    images[full] = _open_texture(full)
                img = images[full]
        return m.get('name') or m.get('id'), rgb, img

    def matrix(node):
        M = np.eye(4)
        for e in node:
            v = np.array((e.text or '').split(), float) if e.tag in (
                'matrix', 'translate', 'rotate', 'scale') else None
            if v is None:
                continue
            T = np.eye(4)
            if e.tag == 'matrix':
                T = v.reshape(4, 4)
            elif e.tag == 'translate':
                T[:3, 3] = v
            elif e.tag == 'scale':
                T[:3, :3] = np.diag(v)
            else:
                axis, a = v[:3]/np.linalg.norm(v[:3]), np.radians(v[3])/2
                T[:3, :3] = quat_matrix([*(axis*np.sin(a)), np.cos(a)])
            M = M @ T
        return M

    out = []

    def emit(name, geometry, bindings, M):
        for prim in geometry.find('mesh'):
            if prim.tag not in ('triangles', 'polylist', 'polygons'):
                continue
            inputs = [(i.get('semantic'), i.get('source'), int(i.get('offset')), int(i.get('set', 0)))
                      for i in prim.findall('input')]
            step = max(i[2] for i in inputs)+1
            if prim.tag == 'polygons':
                polys = [np.array(p.text.split(), int).reshape(-1, step) for p in prim.findall('p')]
            else:
                p = np.array((prim.findtext('p') or '').split(), int).reshape(-1, step)
                counts = ([int(x) for x in prim.findtext('vcount').split()]
                          if prim.tag == 'polylist' else [3]*(len(p)//3))
                polys = np.split(p, np.cumsum(counts)[:-1])
            corners = [tuple(poly[k]) for poly in polys for t in range(1, len(poly)-1)
                       for k in (0, t, t+1)]
            if not corners:
                continue
            index = {}
            tris = [index.setdefault(c, len(index)) for c in corners]
            keys = np.array(list(index))
            data = {}
            for sem, src, off, _ in sorted(inputs, key=lambda i: -i[3]):
                if sem == 'VERTEX':
                    vertices = ref(src)
                    for i in vertices.findall('input'):
                        key = 'VERTEX' if i.get('semantic') == 'POSITION' else i.get('semantic')
                        data[key] = source(i.get('source'))[keys[:, off]]
                else:
                    data[sem] = source(src)[keys[:, off]]
            symbol = prim.get('material')
            mname, rgb, img = material(bindings[symbol]) if symbol in bindings else ('body', [1, 1, 1], None)
            col = np.tile(np.r_[rgb if img is None else [1, 1, 1], 1]*255, (len(keys), 1))
            if 'COLOR' in data:
                c = data['COLOR']
                col[:, :c.shape[1]] *= c
            uv = data['TEXCOORD'][:, :2]*[1, -1] + [0, 1] if img is not None and 'TEXCOORD' in data else None
            N = data.get('NORMAL')
            if N is not None:
                N = N[:, :3] @ np.linalg.inv(M[:3, :3])
                N /= np.linalg.norm(N, axis=1)[:, None]+1e-20
            out.append(surface(name, xform(M, data['VERTEX'][:, :3]), tris, N, uv, col,
                               img if uv is not None else None, mname))

    def walk(node, M):
        M = M @ matrix(node)
        name = node.get('name') or node.get('id') or 'mesh'
        for inst in node:
            if inst.tag not in ('instance_geometry', 'instance_controller', 'instance_node'):
                continue
            target, W = ref(inst.get('url')), M
            if inst.tag == 'instance_node':
                walk(target, M)
                continue
            if inst.tag == 'instance_controller':
                skin = target.find('skin')
                bind = skin.findtext('bind_shape_matrix')
                if bind:
                    W = base @ np.array(bind.split(), float).reshape(4, 4)
                target = ref(skin.get('source'))
            bindings = {b.get('symbol'): b.get('target') for b in inst.iter('instance_material')}
            emit(name, target, bindings, W)
        for child in node.findall('node'):
            walk(child, M)

    for node in ref(root.find('scene/instance_visual_scene').get('url')).findall('node'):
        walk(node, base)
    return out


def load_blender(path):
    """.blend and .fbx, through Blender's Python module (pip install bpy)."""
    try:
        import bpy
    except ImportError:
        raise ValueError('.blend and .fbx need Blender\'s module: pip install bpy')
    if path.lower().endswith('.blend'):
        bpy.ops.wm.open_mainfile(filepath=os.path.abspath(path), load_ui=False, use_scripts=False)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        try:                                        # newer, sturdier importer
            bpy.ops.wm.fbx_import(filepath=os.path.abspath(path))
        except AttributeError:
            bpy.ops.import_scene.fbx(filepath=os.path.abspath(path))
    with tempfile.TemporaryDirectory() as tmp:
        glb = os.path.join(tmp, 'model.glb')
        bpy.ops.export_scene.gltf(filepath=glb, export_format='GLB', export_animations=False)
        return load_gltf(glb)


LOADERS = {'.glb': load_gltf, '.gltf': load_gltf, '.obj': load_obj, '.ply': load_ply,
           '.stl': load_stl, '.dae': load_dae, '.blend': load_blender, '.fbx': load_blender}


def load_model(path, up=None):
    ext = os.path.splitext(path)[1].lower()
    if ext not in LOADERS:
        raise ValueError(f'cannot read {ext}; choose from {" ".join(LOADERS)}')
    surfaces = [s for s in LOADERS[ext](path) if len(s['tris'])]
    if not surfaces:
        raise ValueError(f'no triangles found in {path}')
    if up == 'z':                               # Z-up file -> glTF's Y-up
        for s in surfaces:
            s['pos'] = xform(ZUP_TO_YUP, s['pos'])
            if s['nrm'] is not None:
                s['nrm'] = s['nrm'] @ ZUP_TO_YUP[:3, :3].T
    return surfaces


def sample(image, uv):
    """Nearest texel (RGBA) at each uv; the texture repeats."""
    a = np.array(image, float)
    h, w = a.shape[:2]
    uv = np.where((uv < 0) | (uv > 1), uv % 1, uv)
    return a[np.clip((uv[:, 1]*h).astype(int), 0, h-1), np.clip((uv[:, 0]*w).astype(int), 0, w-1)]


# ---------------------------------------------------------------- writers for any model
def _png(image):
    buf = io.BytesIO()
    image.save(buf, 'PNG')
    return buf.getvalue()


def _materials(surfaces):
    """One (name, image) per distinct material/texture, and each surface's index."""
    out, index, which = [], {}, []
    for s in surfaces:
        key = (s['material'], id(s['image']))
        if key not in index:
            name = re.sub(r'[^\w.-]+', '_', s['material']) or 'body'
            taken = [n for n, _ in out]
            unique, k = name, 1
            while unique in taken:
                k += 1
                unique = f'{name}_{k}'
            index[key] = len(out)
            out.append((unique, s['image']))
        which.append(index[key])
    return out, which


def save_glb(surfaces, path):
    blob = bytearray()
    g = {'asset': {'version': '2.0', 'generator': 'dvs_tool'}, 'scene': 0,
         'scenes': [{'nodes': []}], 'nodes': [], 'meshes': [], 'materials': [],
         'accessors': [], 'bufferViews': []}

    def view(data):
        while len(blob) % 4:
            blob.append(0)
        g['bufferViews'].append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(data)})
        blob.extend(data)
        return len(g['bufferViews'])-1

    def acc(arr, ctype, kind, minmax=False):
        arr = np.ascontiguousarray(arr, '<f4' if ctype == 5126 else '<u4')
        a = {'bufferView': view(arr.tobytes()), 'componentType': ctype,
             'count': len(arr), 'type': kind}
        if minmax:
            a['min'], a['max'] = arr.min(0).tolist(), arr.max(0).tolist()
        g['accessors'].append(a)
        return len(g['accessors'])-1

    mats, which = _materials(surfaces)
    for name, image in mats:
        m = {'name': name, 'pbrMetallicRoughness': {'metallicFactor': 0, 'roughnessFactor': 1}}
        if image is not None:
            g.setdefault('images', []).append({'mimeType': 'image/png', 'bufferView': view(_png(image))})
            g.setdefault('textures', []).append({'source': len(g['images'])-1})
            m['pbrMetallicRoughness']['baseColorTexture'] = {'index': len(g['textures'])-1}
        g['materials'].append(m)
    for s, k in zip(surfaces, which):
        at = {'POSITION': acc(s['pos'], 5126, 'VEC3', True),
              'COLOR_0': acc(np.c_[srgb_to_linear(s['col'][:, :3]/255), s['col'][:, 3]/255], 5126, 'VEC4')}
        if s['nrm'] is not None:
            at['NORMAL'] = acc(s['nrm'], 5126, 'VEC3')
        if s['uv'] is not None:
            at['TEXCOORD_0'] = acc(s['uv'], 5126, 'VEC2')
        g['meshes'].append({'name': s['name'], 'primitives': [{
            'attributes': at, 'indices': acc(s['tris'].ravel(), 5125, 'SCALAR'), 'material': k}]})
        g['scenes'][0]['nodes'].append(len(g['nodes']))
        g['nodes'].append({'name': s['name'], 'mesh': len(g['meshes'])-1})
    while len(blob) % 4:
        blob.append(0)
    g['buffers'] = [{'byteLength': len(blob)}]
    js = json.dumps(g, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 28+len(js)+len(blob)))
        f.write(struct.pack('<I4s', len(js), b'JSON') + js)
        f.write(struct.pack('<I4s', len(blob), b'BIN\0') + bytes(blob))


def save_obj(surfaces, path):
    mtl = os.path.splitext(path)[0] + '.mtl'
    mats, which = _materials(surfaces)
    with open(mtl, 'w') as f:
        for name, image in mats:
            f.write(f'newmtl {name}\nKd 1 1 1\n')
            if image is not None:
                image.save(os.path.join(os.path.dirname(os.path.abspath(path)), name + '.png'))
                f.write(f'map_Kd {name}.png\n')
    base, tbase, nbase = 1, 1, 1
    with open(path, 'w') as f:
        f.write(f'mtllib {os.path.basename(mtl)}\n')
        for s, k in zip(surfaces, which):
            f.write(f"o {s['name']}\nusemtl {mats[k][0]}\n")
            for p, c in zip(s['pos'], s['col'][:, :3]/255):
                f.write('v %.6f %.6f %.6f %.6f %.6f %.6f\n' % (*p, *c))
            for u, v in (s['uv'] if s['uv'] is not None else []):
                f.write('vt %.8f %.8f\n' % (u, 1-v))
            for n in (s['nrm'] if s['nrm'] is not None else []):
                f.write('vn %.6f %.6f %.6f\n' % tuple(n))
            for t in s['tris']:
                f.write('f ' + ' '.join(
                    '/'.join([str(base+i), str(tbase+i) if s['uv'] is not None else '',
                              str(nbase+i) if s['nrm'] is not None else '']).rstrip('/')
                    for i in t) + '\n')
            base += len(s['pos'])
            tbase += len(s['pos']) if s['uv'] is not None else 0
            nbase += len(s['pos']) if s['nrm'] is not None else 0


def save_ply(surfaces, path):
    images = {id(s['image']): s['image'] for s in surfaces if s['image'] is not None}
    texture = None
    if len(images) == 1:                    # PLY can name one texture
        texture = os.path.splitext(os.path.basename(path))[0] + '.png'
        next(iter(images.values())).save(os.path.join(os.path.dirname(os.path.abspath(path)), texture))
    V, F, base = [], [], 0
    for s in surfaces:
        col = s['col'].copy()
        if s['image'] is not None and not texture:
            col *= sample(s['image'], s['uv'])/255
        uv = s['uv'] if s['uv'] is not None else np.zeros((len(s['pos']), 2))
        nrm = s['nrm'] if s['nrm'] is not None else np.zeros((len(s['pos']), 3))
        for p, n, c, (u, v) in zip(s['pos'], nrm, np.rint(col).astype(int), uv):
            V.append('%.6f %.6f %.6f %.6f %.6f %.6f %d %d %d %d %.8f %.8f' % (*p, *n, *c, u, 1-v))
        F += ['3 %d %d %d' % tuple(t+base) for t in s['tris']]
        base += len(s['pos'])
    props = [f'float {k}' for k in 'x y z nx ny nz'.split()] + \
            [f'uchar {k}' for k in 'red green blue alpha'.split()] + ['float s', 'float t']
    with open(path, 'w') as f:
        f.write('\n'.join(['ply', 'format ascii 1.0',
                           *([f'comment TextureFile {texture}'] if texture else []),
                           f'element vertex {len(V)}', *[f'property {p}' for p in props],
                           f'element face {len(F)}', 'property list uchar int vertex_indices',
                           'end_header', *V, *F]) + '\n')


def save_stl(surfaces, path):
    out = []
    for s in surfaces:
        for a, b, c in s['pos'][s['tris']]:
            n = np.cross(b-a, c-a)
            out.append(struct.pack('<12fH', *(n/(np.linalg.norm(n) or 1)), *a, *b, *c, 0))
    with open(path, 'wb') as f:
        f.write(b'dvs_tool export'.ljust(80, b'\0') + struct.pack('<I', len(out)) + b''.join(out))


SAVERS = {'.glb': save_glb, '.obj': save_obj, '.ply': save_ply, '.stl': save_stl}


# ---------------------------------------------------------------- new meshes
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


# ---------------------------------------------------------------- any model -> DVS
def material_names(dvs):
    """Every face texture name in the template, e.g. TORO01..TORO16 for one
    whose head switches between them."""
    head = dvs.data[:dvs.table_offset]
    found = re.findall(rb'\x80\x00\x01\x03([A-Za-z][A-Za-z0-9_]{2,15})\x00', head)
    return list(dict.fromkeys(x.decode() for x in found))


def nearest(points, targets):
    """Index of the closest target for each point."""
    out = np.zeros(len(points), int)
    for i in range(0, len(points), 512):
        d = ((points[i:i+512, None] - targets[None])**2).sum(2)
        out[i:i+512] = d.argmin(1)
    return out


def _power_of_two(n, top=512):
    return min(top, max(16, 1 << int(round(np.log2(max(n, 1))))))


def _atlas(images, plain, size):
    """Tiles for several textures (and white, for untextured faces).  Returns the
    picture and a function mapping (tile, uv) to atlas uv."""
    tiles = list(images) + ([None] if plain else [])
    side = int(np.ceil(np.sqrt(len(tiles))))
    cell = _power_of_two(size or 64*side, 512)//side
    sheet = Image.new('RGBA', (cell*side, cell*side), 'white')
    for k, image in enumerate(tiles):
        if image is not None:
            sheet.paste(image.resize((cell, cell), Image.Resampling.LANCZOS),
                        (k % side*cell, k//side*cell))

    def place(k, uv):
        if k == len(images):                                    # the white tile
            uv = np.full_like(uv, .5)
        else:
            uv = np.clip(np.where((uv < 0) | (uv > 1), uv % 1, uv), .5/cell, 1-.5/cell)
        return (uv + [k % side, k//side])/side

    return sheet, place


def _crop(image, uvs):
    """Cut a texture down to the region the mesh uses (e.g. one face out of a
    sheet of expressions).  Returns (image, function remapping uv)."""
    uv = np.vstack(uvs)
    lo, hi = uv.min(0), uv.max(0)
    if (lo < 0).any() or (hi > 1).any() or np.prod(hi-lo) >= .5:
        return image, lambda x: x
    size = np.array(image.size)
    a = np.maximum(np.floor(lo*size)-1, 0).astype(int)
    b = np.minimum(np.ceil(hi*size)+1, size).astype(int)
    b = np.maximum(b, a+1)
    return image.crop((*a, *b)), lambda x: (x*size - a)/(b-a)


def _blank_spot(image):
    """uv of a plain white patch in the texture, or None."""
    a = np.array(image.convert('RGBA').resize((64, 64), Image.Resampling.BOX))
    white = (a >= 250).all(2)
    for y in (0, 58, *range(6, 58, 6)):
        for x in (0, 58, *range(6, 58, 6)):
            if white[y:y+6, x:x+6].all():
                return (np.array([x, y])+3)/64
    return None


def build_dvs(surfaces, dvs, scale=None, parts=None):
    """A new DVS with the template's skeleton, animations hooks and materials,
    holding the given model.  Each triangle goes to the template part it names
    (partNN) or is closest to; bone weights come from joints named jointNN, else
    from the nearest template vertex.  scale: DVS units per file unit, or None
    to fit the template's height and footing.  Returns (bytes, {name: image})."""
    d = dvs.data
    template = {n.index: n for n in dvs.parts()}
    bind = {i: xform(dvs.bind_matrix(n), n.mesh.pos) for i, n in template.items()}
    Y2Z = ZUP_TO_YUP[:3, :3].T
    pos = [s['pos'] @ Y2Z.T for s in surfaces]
    everything = np.vstack([p[np.unique(s['tris'])] for p, s in zip(pos, surfaces)])
    lo, hi = everything.min(0), everything.max(0)
    old = np.vstack(list(bind.values()))
    if scale is None:
        scale = (old[:, 2].max()-old[:, 2].min()) / max(hi[2]-lo[2], 1e-9)
        shift = (old.min(0)+old.max(0))/2 - (lo+hi)/2*scale
        shift[2] = old[:, 2].min() - lo[2]*scale
        print(f'fitted: 1 file unit = {scale:.4g} DVS units')
    else:
        shift = np.zeros(3)
    pos = [p*scale + shift for p in pos]

    # sample the template's surfaces to decide which part each triangle is
    bary = np.array([(a, b, 6-a-b) for a in range(7) for b in range(7-a)])/6
    cloud, owner = [], []
    for i, n in template.items():
        pts = np.einsum('kc,tcx->tkx', bary, bind[i][n.mesh.tris]).reshape(-1, 3)
        pts = np.unique(np.round(pts, 1), axis=0)
        cloud.append(pts)
        owner += [i]*len(pts)
    cloud, owner = np.vstack(cloud), np.array(owner)

    faces = {i: [] for i in template}           # part -> (surface, triangle)
    for k, s in enumerate(surfaces):
        named = re.search(r'part(\d\d)', s['name'])
        if parts and s['name'] in parts:
            where = np.full(len(s['tris']), parts[s['name']])
        elif named and int(named.group(1)) in template:
            where = np.full(len(s['tris']), int(named.group(1)))
        else:
            where = owner[nearest(pos[k][s['tris']].mean(1), cloud)]
        for f, i in enumerate(where):
            if i not in template:
                raise ValueError(f'the template has no mesh part {i}; it has {sorted(template)}')
            faces[i].append((k, f))

    normals = []
    for p, s in zip(pos, surfaces):
        if s['nrm'] is None:
            normals.append(smooth_normals(p, s['tris']))
        else:
            n = s['nrm'] @ Y2Z.T
            normals.append(n[s['tris']])

    textures, made = {}, {}
    for i, nd in template.items():
        m = nd.mesh
        used = sorted({k for k, _ in faces[i]})
        uv_of, tint = {}, {}
        if m.uv is None:                        # untextured part: bake into colours
            for k in used:
                s = surfaces[k]
                c = s['col'].copy()
                if s['image'] is not None:
                    c *= sample(s['image'], s['uv'])/255
                tint[k] = c[:, :3]
        else:
            images = list({id(surfaces[k]['image']): surfaces[k]['image'] for k in used
                           if surfaces[k]['image'] is not None}.values())
            plain = any(surfaces[k]['image'] is None for k in used)
            name = texture_names(dvs, m)[0]
            uvs = {k: surfaces[k]['uv'] for k in used if surfaces[k]['image'] is not None}
            blank = None
            if len(images) == 1:
                drawn = [surfaces[k]['uv'][surfaces[k]['tris'][f]].reshape(-1, 2)
                         for k, f in faces[i] if surfaces[k]['image'] is not None]
                images[0], move = _crop(images[0], drawn)
                uvs = {k: move(uv) for k, uv in uvs.items()}
                blank = _blank_spot(images[0]) if plain else None
            if len(images) == 1 and (not plain or blank is not None):
                sheet, place = images[0], None
            else:
                sheet, place = _atlas(images, plain or not images, None)
            textures[name] = sheet
            for k in used:
                s = surfaces[k]
                tile = next((t for t, im in enumerate(images)
                             if k in uvs and s['uv'] is not None), len(images))
                if len(images) > 1 and s['image'] is not None:
                    tile = next(t for t, im in enumerate(images) if im is s['image'])
                if k in uvs:
                    uv = uvs[k]
                else:
                    uv = np.tile(blank if blank is not None else (.5, .5), (len(s['pos']), 1))
                uv_of[k] = uv if place is None else place(tile, uv)
                tint[k] = s['col'][:, :3]*128/255

        joint_weights = {}
        if m.bones:
            verts = bind[i]
            own = [{m.bones[s]: float(w) for s, w in zip(m.slots[v], m.weights[v]) if w > 0}
                   for v in range(m.n)]
            for k in used:
                s = surfaces[k]
                wanted = np.unique([surfaces[k]['tris'][f] for kk, f in faces[i] if kk == k])
                near = nearest(pos[k][wanted], verts)
                table = {}
                for v, q in zip(wanted, near):
                    w = {}
                    for name, x in (s['joints'][v] if s['joints'] else {}).items():
                        j = re.search(r'joint(\d+)', name)
                        if j and int(j.group(1)) < len(dvs.nodes):
                            w[int(j.group(1))] = w.get(int(j.group(1)), 0)+x
                    # the game's models bind each vertex to one bone, out of the
                    # part's own; blends bend elbows and knees wrongly
                    w = {j: x for j, x in w.items() if j in m.bones} or own[q]
                    table[v] = {max(w, key=w.get): 1.0}
                joint_weights[k] = table

        corners, colours = [], []
        for k, f in faces[i]:
            for c, v in enumerate(surfaces[k]['tris'][f]):
                uv = uv_of[k][v] if k in uv_of else np.zeros(2)
                corners.append((pos[k][v], normals[k][f][c], uv,
                                joint_weights[k][v] if m.bones else {}))
                colours.append(np.clip(np.rint(tint[k][v]), 0, 255).astype(int))
        if not corners:                 # a part with nothing: hide one tiny triangle
            centre = bind[i].mean(0)
            w = ({m.bones[0]: 1.0}) if m.bones else {}
            for offset in ((0, 0, 0), (.3, 0, 0), (0, 0, .3)):
                corners.append((centre+offset, np.array([0, -1.0, 0]), np.zeros(2), w))
                colours.append(np.array([128, 128, 128]))
            print(f'note: part{i:02d} receives no geometry')
        bones = list(m.bones)
        if m.bones:
            for c in corners:
                bones += [b for b in c[3] if b not in bones]
        to_local = np.eye(4) if m.bones else np.linalg.inv(nd.world @ nd.geom)
        if len(corners) > 0 and len({tuple(np.round(c[0], 2)) for c in corners}) > 60000:
            raise ValueError(f'part{i:02d} has too many vertices for DVS; reduce the model first')
        made[i] = build_mesh(m.flags | 0x1000, m.material, corners, colours, m.uv is not None,
                             bones, to_local), corners

    out = bytearray(d[:dvs.table_offset])
    points = []
    for i, (off, nxt) in enumerate(dvs._chain(dvs.table_offset, len(dvs.nodes))):
        start = len(out)
        if i in made:
            (chunk, nv, nt), corners = made[i]
            body = off+16+(128 if U('<H', d, off+6)[0] else 64)
            out += d[off:body] + chunk
            points += [c[0] for c in corners]
            print(f'part{i:02d}: {nv} vertices, {nt} triangles '
                  f'(template {template[i].mesh.n}, {len(template[i].mesh.tris)})')
        else:
            out += d[off:nxt]
        struct.pack_into('<I', out, start, len(out)//4)
    f = footer(np.array(points))
    out[dvs.table_offset-12-len(f):dvs.table_offset-12] = f
    heavy = sum(len(v) for v in faces.values())
    usual = sum(len(n.mesh.tris) for n in template.values())
    if heavy > 2*usual:
        print(f'warning: {heavy} triangles, the template has {usual}; the game may not cope')
    DVS(bytes(out))                             # must read back
    return bytes(out), textures


def write_textures(dvs, textures, overrides, folder, originals, size, every_face):
    """Save GIMs, copying each original's size and layout where one exists."""
    names = material_names(dvs)
    if originals and os.path.isdir(originals):
        names += [os.path.splitext(f)[0] for f in os.listdir(originals)
                  if f.lower().endswith('.gim') and os.path.splitext(f)[0] not in names]
    if every_face:                      # faces the animations switch to
        for name, image in list(textures.items()):
            stem = re.sub(r'\d+$', '', name)
            for other in names:
                if stem != name and re.fullmatch(re.escape(stem)+r'\d+', other):
                    textures.setdefault(other, image)
    textures.update(overrides)
    if not textures:
        return []
    os.makedirs(folder, exist_ok=True)
    have = {}
    if originals and os.path.isdir(originals):
        have = {f.lower(): os.path.join(originals, f) for f in os.listdir(originals)}
    for name, image in textures.items():
        like = have.get(name.lower()+'.gim')
        if not like or size:
            side = size or _power_of_two(max(image.size), 256)
            image = image.resize((side, side), Image.Resampling.LANCZOS)
            like = None
        image_to_gim(image, os.path.join(folder, name.upper()+'.GIM'), like=like)
    return sorted(textures)


def convert(a):
    src, dst = a.input, a.output
    ext_in, ext_out = (os.path.splitext(x)[1].lower() for x in (src, dst))
    if ext_in == '.gim' or ext_out == '.gim':                   # pictures
        if ext_in == '.gim':
            gim_to_image(src).save(dst)
        else:
            like = a.like or (dst if os.path.isfile(dst) else None)
            image = Image.open(src)
            if a.size:
                image, like = image.resize((a.size, a.size), Image.Resampling.LANCZOS), None
            image_to_gim(image, dst, like=like)
        print('wrote', dst)
    elif ext_in == '.dvs' and ext_out != '.dvs':
        if ext_out not in WRITERS:
            raise ValueError(f'cannot write {ext_out}; choose from {" ".join(WRITERS)} .dvs')
        dvs = DVS(open(src, 'rb').read())
        dvs.textures = a.textures or os.path.dirname(os.path.abspath(src))
        WRITERS[ext_out](dvs, dst, a.scale or 0.01)
        print('wrote', dst)
    elif ext_out == '.dvs':
        if not a.template:
            raise ValueError('writing a DVS needs --template EXISTING.DVS for its skeleton '
                             'and materials')
        dvs = DVS(open(a.template, 'rb').read())
        surfaces = load_model(src, a.up)
        parts = {k: int(v) for k, v in (x.rsplit('=', 1) for x in a.part)}
        data, textures = build_dvs(surfaces, dvs, 1/a.scale if a.scale else None, parts)
        overrides = {}
        for item in a.texture:
            name, path = item.split('=', 1)
            image = _open_texture(path)
            if image is None:
                raise ValueError(f'cannot read {path}')
            overrides[name.upper()] = image
        folder = os.path.join(os.path.dirname(os.path.abspath(dst)), 'GIM')
        originals = a.textures
        if not originals:
            beside = os.path.dirname(os.path.abspath(a.template))
            originals = os.path.join(beside, 'GIM') if os.path.isdir(os.path.join(beside, 'GIM')) else beside
        written = write_textures(dvs, textures, overrides, folder, originals, a.size, not a.one_face)
        with open(dst, 'wb') as f:
            f.write(data)
        print('wrote', dst)
        if written:
            print(f'wrote {len(written)} textures in {folder}: {" ".join(written)}')
    else:
        if ext_out not in SAVERS:
            raise ValueError(f'cannot write {ext_out}; choose from {" ".join(SAVERS)} .dvs')
        surfaces = load_model(src, a.up)
        if a.scale:
            for s in surfaces:
                s['pos'] = s['pos']*a.scale
        SAVERS[ext_out](surfaces, dst)
        print('wrote', dst)


WRITERS = {'.obj': write_obj, '.ply': write_ply, '.stl': write_stl, '.glb': write_glb}
READERS = {'.obj': read_obj, '.ply': read_ply, '.stl': read_stl, '.glb': read_glb, '.gltf': read_glb}


def main():
    ap = argparse.ArgumentParser(description='DVS model converter')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('convert', help='any model or texture format to another')
    p.add_argument('input')
    p.add_argument('output')
    p.add_argument('--template', metavar='DVS', help='required to write a DVS')
    p.add_argument('--textures', metavar='DIR', help='folder with the original .gim/.png textures')
    p.add_argument('--texture', action='append', default=[], metavar='NAME=FILE')
    p.add_argument('--part', action='append', default=[], metavar='OBJECT=N')
    p.add_argument('--one-face', action='store_true',
                   help='write only the main face, not every face of the same series')
    p.add_argument('--size', type=int, help='side of written textures, in pixels')
    p.add_argument('--like', metavar='GIM', help='copy this GIM\'s size and layout')
    p.add_argument('--scale', type=float)
    p.add_argument('--up', choices=('y', 'z'))
    p = sub.add_parser('info')
    p.add_argument('dvs')
    p = sub.add_parser('export')
    p.add_argument('dvs')
    p.add_argument('out')
    p = sub.add_parser('import')
    p.add_argument('template')
    p.add_argument('model')
    p.add_argument('out')
    sub.choices['export'].add_argument('--textures', metavar='DIR',
                                       help='folder with the .gim/.png textures (default: beside the DVS)')
    for name in ('export', 'import'):
        sub.choices[name].add_argument('--scale', type=float, default=0.01,
                                       help='DVS units -> file units (default 0.01)')
    a = ap.parse_args()
    if a.cmd == 'convert':
        return convert(a)

    dvs = DVS(open(getattr(a, 'template', None) or a.dvs, 'rb').read())
    dvs.textures = getattr(a, 'textures', None) or os.path.dirname(os.path.abspath(
        getattr(a, 'template', None) or a.dvs))
    if a.cmd == 'info':
        print(f'{len(dvs.nodes)} nodes')
        for n in dvs.nodes:
            kind = 'mesh ' if n.mesh else 'empty' if n.kind == 1 else 'joint'
            line = f'{n.index:3d} {kind} parent={n.parent:3d} at {np.round(n.world[:3, 3], 1)}'
            if n.mesh:
                line += f'  verts={n.mesh.n} tris={len(n.mesh.tris)}'
                line += f' bones={n.mesh.bones}' if n.mesh.bones else ' rigid'
                line += f' material={n.mesh.material & 255}'
                line += ' uv' if n.mesh.uv is not None else ''
            print(line)
        # material table: count at 0x14; names are most likely the GIM textures
        head = dvs.data[:dvs.table_offset]
        found = re.findall(rb'\x00\x01[\x00-\x03]([A-Za-z][A-Za-z0-9_]{2,})\x00', head)
        found += re.findall(rb'[a-z]+_face\d+', head)
        names = list(dict.fromkeys(x.decode() for x in found))
        print(f"{U('<I', head, 0x14)[0]} materials; {len(names)} texture/material names")
        if names:
            print('  ' + ' '.join(names))
        return

    ext = os.path.splitext(a.out if a.cmd == 'export' else a.model)[1].lower()
    table = WRITERS if a.cmd == 'export' else READERS
    if ext not in table:
        sys.exit(f'unsupported format {ext}; choose from {" ".join(table)}')
    if a.cmd == 'export':
        table[ext](dvs, a.out, a.scale)
        print('wrote', a.out)
    else:
        data, report = patch(dvs, table[ext](dvs, a.model, a.scale), a.scale)
        open(a.out, 'wb').write(data)
        print('\n'.join(report))
        print('wrote', a.out)


if __name__ == '__main__':
    try:
        main()
    except BrokenPipeError:
        pass
    except (ValueError, OSError) as err:
        sys.exit(f'error: {err}')
