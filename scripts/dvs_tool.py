#!/usr/bin/env python3
"""dvs_tool.py - reader / converter for the "DVS" 3D model format (e.g. TORO.DVS).

Reverse engineered from sample files, so treat unexplained fields with care.
Needs Python 3.8+ and numpy.

  dvs_tool.py info   TORO.DVS
  dvs_tool.py export TORO.DVS toro.glb        (also .obj .ply .stl)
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

IMPORT keeps the template's topology: move/reshape vertices, edit normals,
colours, UVs and weights freely, but do not add or delete vertices or faces.
"""
import argparse, json, os, re, struct, sys
import numpy as np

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
            local[:3, :3] = quat_matrix(nd.q)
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


def exchange_parts(dvs, scale):
    for nd in dvs.parts():
        m = nd.mesh
        M = ZUP_TO_YUP @ dvs.bind_matrix(nd)
        yield (f'part{nd.index:02d}', nd, xform(M, m.pos)*scale, m.nrm @ M[:3, :3].T)


def write_obj(dvs, path, scale):
    mtl = os.path.splitext(path)[0] + '.mtl'
    with open(mtl, 'w') as f:
        f.write('newmtl body\nKd 1 1 1\n\nnewmtl face\nKd 1 1 1\n'
                '# add your texture here, e.g.: map_Kd face.png\n')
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
            f.write(f"usemtl {'face' if m.uv is not None else 'body'}\n")
            for t in m.tris:
                if m.uv is not None:
                    f.write('f ' + ' '.join(f'{base+i}/{tbase+i}/{base+i}' for i in t) + '\n')
                else:
                    f.write('f ' + ' '.join(f'{base+i}//{base+i}' for i in t) + '\n')
            base += m.n
            tbase += m.n if m.uv is not None else 0


def write_ply(dvs, path, scale):
    V, F, base = [], [], 0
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
        f.write('\n'.join(['ply', 'format ascii 1.0', f'element vertex {len(V)}',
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
         'materials': [{'name': n, 'doubleSided': False,
                        'pbrMetallicRoughness': {'metallicFactor': 0, 'roughnessFactor': 1}}
                       for n in ('body', 'face')]}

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
            'material': 1 if m.uv is not None else 0}]})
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


WRITERS = {'.obj': write_obj, '.ply': write_ply, '.stl': write_stl, '.glb': write_glb}
READERS = {'.obj': read_obj, '.ply': read_ply, '.stl': read_stl, '.glb': read_glb, '.gltf': read_glb}


def main():
    ap = argparse.ArgumentParser(description='DVS model converter')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('info')
    p.add_argument('dvs')
    p = sub.add_parser('export')
    p.add_argument('dvs')
    p.add_argument('out')
    p = sub.add_parser('import')
    p.add_argument('template')
    p.add_argument('model')
    p.add_argument('out')
    for name in ('export', 'import'):
        sub.choices[name].add_argument('--scale', type=float, default=0.01,
                                       help='DVS units -> file units (default 0.01)')
    a = ap.parse_args()

    dvs = DVS(open(getattr(a, 'template', None) or a.dvs, 'rb').read())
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
    except ValueError as err:
        sys.exit(f'error: {err}')
