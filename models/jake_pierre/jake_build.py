"""Rig Jake over PIERRE.DVS and paint his 16 faces.

usage: python3 -I jake_build.py jake.fbx PIERRE.DVS ORIGINAL_GIM_DIR OUTDIR
Keeps Pierre's skeleton and part layout (so his animations still apply), one
bone per vertex.  Needs dvs_tool.py beside it, plus bpy, numpy, PIL.
"""
import os, struct, sys
import numpy as np
from PIL import Image, ImageDraw

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import dvs_tool as T

YELLOW = np.array([252, 187, 16])
# head texture window in Jake units: x left..right, height bottom..top
WIN_X, WIN_Z = (-4.2, 4.2), (13.0, 21.4)
# number: (eyes, mouth, mouth width, mouth height, brows/extra), matched to what
# Pierre's original face of the same number shows.  He has no 06; it is a spare.
FACES = {1: ('normal', 'smile', 1.25, 1.25, None),    # neutral
         2: ('normal', 'laugh', 1.3, 1.0, None),      # happy
         3: ('closed', 'smile', 1.25, 1.25, None),    # content
         4: ('closed', 'laugh', 1.1, 1.25, None),
         5: ('small', 'open', 1.9, 1.3, None),        # shocked
         6: ('small', 'o', 1.8, 1.8, None),           # spare: surprised
         7: (None, 'open', 1.3, 1.4, 'out'),          # < > crying out
         8: (None, 'open', 1.6, .8, 'out'),
         9: (None, 'open', 1.5, .6, 'in'),            # > < straining
         10: (None, 'open', 1.9, 1.2, 'in'),
         11: (None, 'laugh', 1.2, 1.2, 'in'),         # > < laughing
         12: (None, 'laugh', 1.05, 1.6, 'in'),
         13: ('small', 'smile', 1.4, -1.6, 'worried'),  # sad (frown)
         14: ('small', 'open', 1.7, 1.1, 'worried'),
         15: ('normal', None, 1, 1, 'flat'),           # flat mouth
         16: ('normal', 'laugh', 1.4, .65, None)}      # slight smile
EYES = {'normal': 'eyesMesh', 'small': 'eyessmallMesh', 'closed': 'closedeyesMesh',
        'angry': 'eyesAngryMesh', 'love': 'eyesloveMesh'}
MOUTHS = {'smile': 'Mouth3Mesh', 'o': 'Mouth2Mesh', 'open': 'Mouth1Mesh'}
# the game's faces have 16 colours; chosen by hand so the small mouth keeps its
# red and pink: face, black, white, mouth, tongue and the edges between them
Y_, K_, W_, R_, P_ = (252, 187, 16), (12, 12, 14), (253, 253, 253), (139, 34, 18), (242, 128, 124)
mix = lambda a, b, t: tuple(int(round(x+(y-x)*t)) for x, y in zip(a, b))
PALETTE = [Y_, K_, W_, R_, P_, mix(Y_, K_, .25), mix(Y_, K_, .5), mix(Y_, K_, .75),
           mix(K_, W_, .33), mix(K_, W_, .67), mix(Y_, W_, .5), mix(Y_, W_, .8),
           mix(R_, K_, .5), mix(R_, P_, .5), mix(R_, Y_, .5), mix(P_, W_, .5)]


# ------------------------------------------------------------------- faces
def uv_of(x, z):
    return np.stack([(x-WIN_X[0])/(WIN_X[1]-WIN_X[0]),
                     (WIN_Z[1]-z)/(WIN_Z[1]-WIN_Z[0])], -1)


def paint(canvas, surface, keep=lambda p: True):
    """Draw a feature mesh, seen from the front, onto the canvas (flat shaded)."""
    size = canvas.shape[0]
    p = surface['pos']                               # glTF: x right, y up, z front
    s = uv_of(p[:, 0], p[:, 1])*size
    depth = np.full((size, size), -1e30)
    for t in surface['tris']:
        if not keep(p[t]):
            continue
        a, b, c = s[t]
        d = (b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1])
        if abs(d) < 1e-9:
            continue
        lo = np.maximum(np.floor(s[t].min(0)).astype(int), 0)
        hi = np.minimum(np.ceil(s[t].max(0)).astype(int), size-1)
        X, Y = np.meshgrid(np.arange(lo[0], hi[0]+1)+.5, np.arange(lo[1], hi[1]+1)+.5)
        w1 = ((X-a[0])*(c[1]-a[1])-(c[0]-a[0])*(Y-a[1]))/d
        w2 = ((b[0]-a[0])*(Y-a[1])-(X-a[0])*(b[1]-a[1]))/d
        w0 = 1-w1-w2
        z = w0*p[t[0], 2]+w1*p[t[1], 2]+w2*p[t[2], 2]
        box = depth[lo[1]:hi[1]+1, lo[0]:hi[0]+1]
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6) & (z > box)
        if not m.any():
            continue
        colour = surface['col'][t[0], :3]*np.ones((m.sum(), 1))
        if surface['image'] is not None:
            uv = surface['uv'][t]
            sample = T.sample(surface['image'],
                              w0[m, None]*uv[0]+w1[m, None]*uv[1]+w2[m, None]*uv[2])
            opaque = sample[:, 3] > 64
            m[m] = opaque
            colour = (colour[opaque]*sample[opaque, :3]/255)
        box[m] = z[m]
        canvas[lo[1]:hi[1]+1, lo[0]:hi[0]+1][m] = colour


def face(parts, number, size=64):
    eyes, mouth, gx, gy, extra = FACES[number]
    big = 512
    canvas = np.tile(YELLOW.astype(float), (big, big, 1))
    nose = lambda p: np.abs(p[:, 0]).max() < 1.1
    if eyes:
        paint(canvas, parts[EYES[eyes]], lambda p: not nose(p))
    paint(canvas, parts['eyesMesh'], nose)
    # resize the mouth about the middle of its top edge, so it clears the nose
    part = parts[MOUTHS.get(mouth, 'Mouth3Mesh')]
    lo, hi = part['pos'].min(0), part['pos'].max(0)
    anchor = np.array([(lo[0]+hi[0])/2, hi[1], 0])
    if gy < 0:                                      # upside down: keep the top
        anchor[1] = (lo[1]+hi[1]*-gy)/(1-gy)
    if mouth in MOUTHS:
        paint(canvas, dict(part, pos=anchor+(part['pos']-anchor)*[gx, gy, 1]))
    image = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(image)
    px = lambda x, z: tuple(uv_of(np.float64(x), np.float64(z))*big)
    ink, width = (12, 12, 14), 17
    for side in (-1, 1):
        line = lambda pts: draw.line([px(side*x, z) for x, z in pts], fill=ink,
                                     width=width, joint='curve')
        if extra == 'worried':          # inner ends raised
            line([(1.3, 20.55), (3.5, 19.85)])
        elif extra == 'in':             # > <
            line([(3.4, 19.0), (1.6, 18.0), (3.4, 17.0)])
        elif extra == 'out':            # < >
            line([(1.6, 19.0), (3.4, 18.0), (1.6, 17.0)])
    if mouth == 'laugh':                # his open mouth turned up: not in the model
        w, h = 1.05*gx, 1.15*gy
        ring = lambda wx, top, deep: [px(wx*np.cos(a), top-deep*np.sin(a))
                                      for a in np.linspace(0, np.pi, 40)]
        draw.polygon(ring(w, 16.15, h), fill=R_)
        draw.polygon(ring(w*.6, 16.15-h*.55, h*.4), fill=P_)
        outline = ring(w, 16.15, h)
        draw.line(outline+outline[:1], fill=ink, width=12, joint='curve')
    if extra == 'flat':
        draw.line([px(-1.1, 15.7), px(1.1, 15.7)], fill=ink, width=width)
    small = np.array(image.resize((size, size), Image.LANCZOS), float)
    pal = np.array(PALETTE, float)
    nearest = ((small[:, :, None]-pal)**2).sum(3).argmin(2)
    return Image.fromarray(pal[nearest].astype(np.uint8)).convert('RGBA')


# ------------------------------------------------------------------- smoothing
def smooth(surface, budget):
    """Round a mesh: split the edges where a curved surface (PN triangles) is
    furthest from the flat one, until there are `budget` triangles, then give it
    smooth normals.  Shared edges split together, so no cracks open."""
    _, weld = np.unique(np.round(surface['pos'], 3), axis=0, return_inverse=True)
    weld = weld.ravel()
    points = [None]*(weld.max()+1)
    for i, w in enumerate(weld):
        points[w] = surface['pos'][i].astype(float)
    colour = T.sample(surface['image'], surface['uv'])[:, :3] \
        if surface['image'] is not None else surface['col'][:, :3]
    # a triangle: 3 x (welded point, colour, joints)
    tris = [[(int(weld[v]), colour[v].astype(float), surface['joints'][v]) for v in t]
            for t in surface['tris'] if len(set(weld[t])) == 3]

    def normals():
        n = np.zeros((len(points), 3))
        face = []
        for t in tris:
            a, b, c = (points[k[0]] for k in t)
            f = np.cross(b-a, c-a)
            face.append(f/(np.linalg.norm(f)+1e-12))
            for k in t:
                n[k[0]] += f
        return n/(np.linalg.norm(n, axis=1)[:, None]+1e-12), face

    while len(tris) < budget:
        vn, fn = normals()
        edges = {}
        for i, t in enumerate(tris):
            for j in range(3):
                edges.setdefault(frozenset((t[j][0], t[(j+1) % 3][0])), []).append(i)
        ranked = []
        for e, users in edges.items():
            a, b = sorted(e)
            d = points[b]-points[a]
            bend = -(d.dot(vn[a])*vn[a]-d.dot(vn[b])*vn[b])/8
            if len(users) == 2 and fn[users[0]].dot(fn[users[1]]) < .2:
                bend = np.zeros(3)                       # a crease: keep it
            score = np.linalg.norm(bend)+.03*np.linalg.norm(d)
            ranked.append((score, a, b, (points[a]+points[b])/2+bend, users))
        ranked.sort(key=lambda r: -r[0])
        touched, grown = set(), len(tris)
        for _, a, b, mid, users in ranked:
            if grown >= budget:
                break
            if touched & set(users):
                continue
            touched |= set(users)
            m = len(points)
            points.append(mid)
            for i in users:
                t = tris[i]
                j = next(j for j in range(3) if {t[j][0], t[(j+1) % 3][0]} == {a, b})
                p, q, r = t[j], t[(j+1) % 3], t[(j+2) % 3]
                joints = {k: (p[2].get(k, 0)+q[2].get(k, 0))/2 for k in {**p[2], **q[2]}}
                half = (m, (p[1]+q[1])/2, joints)
                tris[i] = [p, half, r]
                tris.append([half, q, r])
                grown += 1
    vn, _ = normals()
    corners = [k for t in tris for k in t]
    return {'name': surface['name'], 'image': None, 'uv': None,
            'pos': np.array([points[k[0]] for k in corners]),
            'nrm': np.array([vn[k[0]] for k in corners]),
            'col': np.array([[*k[1], 255] for k in corners]),
            'joints': [k[2] for k in corners],
            'tris': np.arange(len(corners)).reshape(-1, 3)}


# ------------------------------------------------------------------- model
ARM = ('Shoulder', 'Arm', 'Hand', 'Finger', 'Thumb')
LEG = ('UpLeg', 'joint11', 'Leg', 'Foot', 'Axe')
# heights: Jake -> DVS, matching soles, knees, hips, shoulders, neck, crown
Z = ([0.5, 4.0, 7.04, 13.72, 16.19, 21.9], [0, 107, 240, 560, 660, 954])


# Jake is far wider than Pierre, so the shoulder and hip joints move out to
# where his arms and legs are: the shoulders to just inside the body's side,
# the hips to the middle of his legs.  A limb that does not sit on its joints
# swings about the wrong point.  The DAK animations key these positions, so
# tweak_daks.py has to move them there as well.
SHOULDER_OUT, HIP_OUT = 140, 72                   # added to Pierre's 40 and 50
SHIFTS = {11: SHOULDER_OUT, 12: -SHOULDER_OUT, 8: HIP_OUT, 9: -HIP_OUT}
ELBOW = 200+SHOULDER_OUT
# Arms and legs are built on the skeleton itself.  (hand and foot are Jake's
# own, from these distances outward and this height down.)
ARM_RADIUS, LEG_RADIUS = 20, 19
WRIST, ANKLE = 515, 50                            # x of the wrist, z of the ankle
FOREARM, SHIN = WRIST-ELBOW, 75                   # lengths


# one width and depth scale from tail to crown, so the torso is as wide as the
# head, as on Jake himself
SX, SY = .85*45, .90*45


def warp(p, n, arm):
    """p, n in Jake units, z up, front -y (which is also how DVS is laid out)."""
    x, y, z = p.T
    if arm:
        # source 8.4, Jake's elbow, lands on the (moved) elbow joint
        knots = ([0, 3, 4.72, 8.4, 14.1], [0, 135, 215, ELBOW, ELBOW+225])
        q = np.c_[np.sign(x)*np.interp(np.abs(x), *knots), y*45, 560+(z-13.72)*45]
        sx = np.interp(np.abs(x), knots[0][:-1], np.diff(knots[1])/np.diff(knots[0]))
        stretch = np.c_[sx, np.full_like(x, 45), np.full_like(x, 45)]
    else:
        q = np.c_[x*SX, y*SY, np.interp(z, *Z)]
        stretch = np.tile([SX, SY, 45.], (len(x), 1))
    n = n/stretch
    return q, n/np.linalg.norm(n, axis=1)[:, None]


def bone(node, q):
    """The single Pierre joint that moves a vertex at DVS position q."""
    x, _, z = q
    left = x >= 0
    if node in (0, 2):
        if abs(x) < ELBOW+5:
            return 11 if node == 0 else 12
        return 16 if node == 0 else 17
    if node == 1:
        return 7 if z >= 450 else 3       # never the neck: the torso stays put
    if z > 215:
        return 3
    if z > 107:
        return 8 if left else 9
    return 14 if left else 15


# Head and torso are two closed eggs that overlap around the neck, so a tilted
# head never opens a gap.  Rows are (height, half width, front y, back y) in
# Jake units, measured off his body; the first and last rows are the tips.
HEAD = [(11.7, 0, .4, .4), (11.9, 1.9, -1.8, 2.5), (12.5, 3.35, -3.2, 4.0),
        (13.3, 4.4, -4.3, 5.1), (14.3, 4.89, -4.92, 5.66), (15, 4.89, -5.15, 5.62),
        (16, 4.86, -5.06, 5.49), (17, 4.83, -4.9, 5.3), (18, 4.83, -4.75, 5.12),
        (19, 4.65, -4.25, 4.9), (20, 4.1, -3.7, 4.4), (20.7, 3.4, -3.15, 3.95),
        (21.3, 2.4, -2.35, 3.0), (21.75, 1.15, -.85, 1.95), (21.93, 0, .65, .65)]
TORSO = [(6.4, 0, .8, .8), (6.6, 1.9, -.9, 3.1), (7, 3.22, -2.77, 4.35),
         (8, 4.3, -3.75, 5.3), (9, 4.66, -4.2, 5.55), (10, 4.8, -4.45, 5.65),
         (11, 4.82, -4.52, 5.7), (12, 4.8, -4.65, 5.65), (13.2, 4.75, -4.7, 5.55),
         (14.2, 4.55, -4.45, 5.3), (15.2, 3.9, -3.75, 4.6), (16, 2.9, -2.7, 3.55),
         (16.5, 1.85, -1.6, 2.45), (16.8, 0, .4, .4)]
# his short tail: (back, height, radius) along its middle, root inside the body
TAIL = [(4.6, 8.25, 0), (4.8, 8.2, .65), (5.7, 7.9, .56), (6.4, 7.68, .48),
        (7.0, 7.46, .41), (7.6, 7.34, .34), (8.2, 7.36, .24), (8.86, 7.46, 0)]
SIDES = 28
# Floppy ears: thin, flat flaps rooted high on the head, lying along its sides.
# Rows are (height, distance of the flap's middle out from the side of the head,
# half width front to back, half thickness); the first and last rows are the
# tips.  Only the first two rows, the root, are inside the head.  Every other
# row keeps out - thickness well above 0, or the head pokes through the ear in
# the game and leaves a jagged edge.
EAR = [(19.95, -.7, 0, 0), (19.85, -.25, .65, .22), (19.55, .6, 1.05, .34),
       (18.9, 1.05, 1.45, .38), (17.9, 1.15, 1.7, .38), (16.9, 1.17, 1.75, .38),
       (15.9, 1.2, 1.65, .36), (15.2, 1.22, 1.3, .32), (14.75, 1.22, .8, .25),
       (14.5, 1.22, 0, 0)]
EAR_Y, EAR_SIDES = .7, 16
# the edge and the side facing the head are shaded, to set the ear off from the
# same yellow of the head
EAR_INSIDE = np.array([176, 120, 8])


def egg(rows):
    """A closed surface through the rows: triangles of positions and smooth
    normals, facing outward."""
    angle = np.arange(SIDES)*2*np.pi/SIDES
    points = [(0.0, rows[0][2], rows[0][0])]
    for z, half, front, back in rows[1:-1]:
        points += [(half*np.sin(a), (front+back)/2-(back-front)/2*np.cos(a), z)
                   for a in angle]
    points.append((0.0, rows[-1][2], rows[-1][0]))
    points = np.array(points)
    at = lambda ring, k: 1+ring*SIDES+k % SIDES
    rings, tris = len(rows)-2, []
    for k in range(SIDES):
        tris.append((0, at(0, k+1), at(0, k)))
        tris.append((len(points)-1, at(rings-1, k), at(rings-1, k+1)))
        for r in range(rings-1):
            tris += [(at(r, k), at(r, k+1), at(r+1, k+1)),
                     (at(r, k), at(r+1, k+1), at(r+1, k))]
    tris = np.array(tris)
    corner = points[tris]
    face = np.cross(corner[:, 1]-corner[:, 0], corner[:, 2]-corner[:, 0])
    assert (face*(corner.mean(1)-points.mean(0))).sum() > 0, 'egg is inside out'
    normals = np.zeros_like(points)
    for k in range(3):
        np.add.at(normals, tris[:, k], face)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    return points[tris], normals[tris]


def tail(sides=10):
    """TAIL as a closed tapered tube: triangles of positions and normals."""
    line = np.array([(0, y, z) for y, z, _ in TAIL], float)
    along = np.gradient(line, axis=0)
    along /= np.linalg.norm(along, axis=1)[:, None]
    angle = np.arange(sides)*2*np.pi/sides
    rings = []
    for (_, _, radius), c, t in zip(TAIL[1:-1], line[1:-1], along[1:-1]):
        across = np.cross(t, (1, 0, 0))
        rings.append(c+radius*(np.cos(angle)[:, None]*(1, 0, 0)
                               + np.sin(angle)[:, None]*across))
    points = np.vstack([line[:1], *rings, line[-1:]])
    at = lambda ring, k: 1+ring*sides+k % sides
    tris = []
    for k in range(sides):
        tris.append((0, at(0, k+1), at(0, k)))
        tris.append((len(points)-1, at(len(rings)-1, k), at(len(rings)-1, k+1)))
        for r in range(len(rings)-1):
            tris += [(at(r, k), at(r, k+1), at(r+1, k+1)),
                     (at(r, k), at(r+1, k+1), at(r+1, k))]
    tris = np.array(tris)
    corner = points[tris]
    face = np.cross(corner[:, 1]-corner[:, 0], corner[:, 2]-corner[:, 0])
    volume = (corner[:, 0]*np.cross(corner[:, 1], corner[:, 2])).sum()
    if volume < 0:
        tris, face = tris[:, ::-1], -face
        corner = points[tris]
    normals = np.zeros_like(points)
    for k in range(3):
        np.add.at(normals, tris[:, k], face)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    return corner, normals[tris]


def capsule(a, b, radius, sides=8):
    """A closed tube with round ends centred on a and b, so a bent elbow or
    knee stays joined: triangles of positions and normals."""
    u = (b-a)/np.linalg.norm(b-a)
    v = np.cross(u, (0, 1, 0))
    v /= np.linalg.norm(v)
    w = np.cross(u, v)
    angle = np.arange(sides)*2*np.pi/sides
    around = np.cos(angle)[:, None]*v+np.sin(angle)[:, None]*w
    lat = np.radians([-60, -30, 0])
    rings = [(a, t) for t in lat]+[(b, -t) for t in lat[::-1]]
    normals = [-u]+[np.cos(t)*around+np.sin(t)*u for _, t in rings]+[u]
    points = [[a-radius*u]]
    points += [c+radius*n for (c, _), n in zip(rings, normals[1:-1])]
    points.append([b+radius*u])
    points, normals = np.vstack(points), np.vstack(normals)
    at = lambda ring, k: 1+ring*sides+k % sides
    tris, last = [], len(rings)-1
    for k in range(sides):
        tris.append((0, at(0, k+1), at(0, k)))
        tris.append((len(points)-1, at(last, k), at(last, k+1)))
        for r in range(last):
            tris += [(at(r, k), at(r, k+1), at(r+1, k+1)),
                     (at(r, k), at(r+1, k+1), at(r+1, k))]
    out = []
    for t in np.array(tris):
        p, n = points[t], normals[t]
        if np.cross(p[1]-p[0], p[2]-p[0]).dot(n.sum(0)) < 0:
            p, n = p[::-1], n[::-1]
        out.append((p, n))
    return out


def limbs(dvs):
    """Arms and legs along Pierre's bones: node -> (positions, normals,
    colours, joint).  The elbow is slightly bent at rest, so the forearm has to
    follow the bone, not run straight out."""
    at = lambda i: dvs.nodes[i].world[:3, 3]
    along = lambda i, length: at(i)+length*dvs.nodes[i].world[:3, 0]
    yellow = np.tile(YELLOW, (3, 1))
    out = {0: [], 2: [], 6: []}
    for node, joint, a, b, radius in (
            (0, 11, at(11), at(16), ARM_RADIUS),
            (0, 16, at(16), along(16, FOREARM), ARM_RADIUS),
            (2, 12, at(12), at(17), ARM_RADIUS),
            (2, 17, at(17), along(17, FOREARM), ARM_RADIUS),
            (6, 8, at(8), at(14), LEG_RADIUS),
            (6, 14, at(14), along(14, SHIN), LEG_RADIUS),
            (6, 9, at(9), at(15), LEG_RADIUS),
            (6, 15, at(15), along(15, SHIN), LEG_RADIUS)):
        out[node] += [(p, n, yellow, joint) for p, n in capsule(a, b, radius)]
    return out


def on_forearm(dvs, node, q, n):
    """Turn a hand, modelled straight out from the shoulder, about the elbow
    onto the forearm bone."""
    i, side = (16, 1) if node == 0 else (17, -1)
    elbow, bone_x = dvs.nodes[i].world[:3, 3], dvs.nodes[i].world[:3, 0]
    angle = np.arctan2(bone_x[1]*side, bone_x[0]*side)
    c, s = np.cos(angle), np.sin(angle)
    turn = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    pivot = np.array([side*ELBOW, 0, 560])
    return (q-pivot)@turn.T+elbow, n@turn.T


def assign(surfaces, dvs):
    """node -> triangles, each (positions, normals, colours)."""
    out = {i: [] for i in (0, 1, 2, 6, 10, 18, 21)}
    for s in surfaces:
        budget = {'JakeMesh': 1700, 'joulsMesh': 240}.get(s['name'])
        if not budget:
            continue
        s = smooth(s, budget)
        to_zup = lambda v: np.c_[v[:, 0], -v[:, 2], v[:, 1]]
        P, N = to_zup(s['pos']), to_zup(s['nrm'])
        C = T.sample(s['image'], s['uv'])[:, :3] if s['image'] is not None \
            else s['col'][:, :3]
        main = [max(j, key=j.get) if j else '' for j in s['joints']]
        for t in s['tris']:
            names = [main[v] for v in t]
            vote = lambda keys: sum(any(k in n for k in keys) for n in names) >= 2
            if s['name'] == 'joulsMesh':
                node = 18
            elif vote(('Ear', 'tail')):
                continue                             # rebuilt from EAR and TAIL
            elif vote(LEG):
                node = 6
            elif vote(ARM):
                node = 0 if P[t, 0].mean() > 0 else 2
            else:
                continue                             # body: rebuilt as eggs
            corners = np.c_[P[t], N[t], C[t]]
            q, n = warp(corners[:, :3], corners[:, 3:6], node in (0, 2))
            # only the hands and feet are kept; limbs() makes the rest
            if node == 6:
                if not (q[:, 2] <= ANKLE).all():
                    continue
                # the shin angles back from the knee; bring the foot to its end
                q = q+[0, 2*SHIN*dvs.nodes[14].world[1, 0], 0]
            if node in (0, 2):
                if not (np.abs(q[:, 0]) >= WRIST-5).all():
                    continue
                q, n = on_forearm(dvs, node, q, n)
            out[node].append((q, n, corners[:, 6:], None))
    yellow = np.tile(YELLOW, (3, 1))
    for node, shape in ((18, egg(HEAD)), (1, egg(TORSO)), (10, tail())):
        for p, n in zip(*shape):
            q, n = warp(p, n, False)
            out[node].append((q, n, yellow, None))
    for side in (1, -1):
        for p, n, c in ear(side):
            q, n = warp(p, n, False)
            out[21].append((q, n, c, None))
    for node, tris in limbs(dvs).items():
        out[node] += tris
    return out


def ear(side):
    """One ear (side 1 or -1): triangles of positions, normals and colours."""
    angle = np.arange(EAR_SIDES)*2*np.pi/EAR_SIDES
    mid = lambda z, out: np.interp(z, [r[0] for r in HEAD], [r[1] for r in HEAD])+out
    points, inner = [], []
    for i, (z, out, wide, thick) in enumerate(EAR):
        x = mid(z, out)
        for a in ([0] if i in (0, len(EAR)-1) else angle):
            points.append((x+thick*np.cos(a), EAR_Y+wide*np.sin(a), z))
            inner.append(np.cos(a) < .15 and i > 0)
    points = np.array(points)
    n, rings = len(points), len(EAR)-2
    at = lambda ring, k: 1+ring*EAR_SIDES+k % EAR_SIDES
    tris = []
    for k in range(EAR_SIDES):
        tris.append((0, at(0, k+1), at(0, k)))
        tris.append((n-1, at(rings-1, k), at(rings-1, k+1)))
        for r in range(rings-1):
            tris += [(at(r, k), at(r, k+1), at(r+1, k+1)),
                     (at(r, k), at(r+1, k+1), at(r+1, k))]
    tris = np.array(tris)
    a, b, c = (points[tris[:, i]] for i in range(3))
    if np.einsum('ij,ij->i', a-points.mean(0), np.cross(b-points.mean(0), c-points.mean(0))).sum() < 0:
        tris = tris[:, ::-1]
    if side < 0:                                     # mirror the other ear
        points = points*[-1, 1, 1]
        tris = tris[:, ::-1]
    normal = np.zeros_like(points)
    for t in tris:
        f = np.cross(points[t[1]]-points[t[0]], points[t[2]]-points[t[0]])
        normal[t] += f
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    colour = np.where(np.array(inner)[:, None], EAR_INSIDE, YELLOW)
    return [(points[t], normal[t], colour[t]) for t in tris]


def build(surfaces, template):
    d = open(template, 'rb').read()
    dvs = T.DVS(d)
    for node, shift in SHIFTS.items():       # local z of the parent is world x
        z = struct.unpack_from('<f', d, dvs._chain(dvs.table_offset, len(dvs.nodes))[node][0]+24)[0]
        d = bytearray(d)
        struct.pack_into('<f', d, dvs._chain(dvs.table_offset, len(dvs.nodes))[node][0]+24,
                         z+shift)
        d = bytes(d)
    dvs = T.DVS(d)
    parts = assign(surfaces, dvs)
    made, preview = {}, {}
    for node, tris in parts.items():
        nd = dvs.nodes[node]
        m = nd.mesh
        # Only the face is textured.  Limbs and tail take the torso's plain
        # material too, so every part is the same yellow.
        textured = node == 18
        material = m.material if node in (18, 21) else dvs.nodes[1].mesh.material
        corners, colours = [], []
        for q, n, c, joint in tris:
            face_n = np.cross(q[1]-q[0], q[2]-q[0])
            face_n /= np.linalg.norm(face_n)+1e-12
            front = node == 18 and face_n[1] < -.15 and q[:, 1].mean() < -20
            for k in range(3):
                uv = np.zeros(2)
                if node == 18:
                    uv = np.clip(uv_of(q[k, 0]/SX, np.interp(q[k, 2], Z[1], Z[0])),
                                 .01, .99) if front else np.array([.03, .03])
                weights = {joint or bone(node, q[k]): 1.0} if m.bones else {}
                corners.append((q[k], n[k], uv, weights))
                if textured:
                    colours.append(np.array([128, 128, 128]))
                elif node == 21:                     # ears: shaded edge and inner side
                    colours.append(np.rint(c[k]).astype(int))
                else:
                    colours.append(YELLOW)
        to_local = np.eye(4) if m.bones else np.linalg.inv(nd.world @ nd.geom)
        made[node] = T.build_mesh(m.flags | 0x1000, material, corners, colours,
                                  textured, list(m.bones), to_local)
        preview[node] = corners, colours

    U = lambda f, o: struct.unpack_from(f, d, o)[0]
    out = bytearray(d[:dvs.table_offset])
    points = []
    for i, (off, nxt) in enumerate(dvs._chain(dvs.table_offset, len(dvs.nodes))):
        start = len(out)
        if i in made:
            chunk, nv, nt = made[i]
            out += d[off:off+16+(128 if U('<H', off+6) else 64)] + chunk
            points += [c[0] for c in preview[i][0]]
            print(f'node {i:2d}: {nv:4d} vertices {nt:4d} triangles '
                  f'(Pierre {len(dvs.nodes[i].mesh.tris)})')
        else:
            assert dvs.nodes[i].mesh is None, f'node {i} left with Pierre geometry'
            out += d[off:nxt]
        struct.pack_into('<I', out, start, len(out)//4)
    f = T.footer(np.array(points))
    out[dvs.table_offset-12-len(f):dvs.table_offset-12] = f
    T.DVS(bytes(out))                                # must read back
    return bytes(out), preview


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    fbx, template, originals, outdir = sys.argv[1:]
    surfaces = T.load_model(fbx)
    os.makedirs(os.path.join(outdir, 'GIM'), exist_ok=True)
    os.makedirs(os.path.join(outdir, 'PNG'), exist_ok=True)
    model, _ = build(surfaces, template)
    with open(os.path.join(outdir, 'PIERRE.DVS'), 'wb') as f:
        f.write(model)
    parts = {s['name']: s for s in surfaces}
    for number in FACES:
        gim = os.path.join(outdir, 'GIM', f'PIERRE{number:02d}.GIM')
        like = os.path.join(originals, f'PIERRE{number:02d}.GIM')
        if not os.path.exists(like):
            like = os.path.join(originals, 'PIERRE05.GIM')
        T.image_to_gim(face(parts, number), gim, like=like)
        # the PNG is what the GIM actually holds, 16 colours
        T.gim_to_image(gim).save(os.path.join(outdir, 'PNG', f'PIERRE{number:02d}.png'))
    # nothing is drawn with this now; kept plain Jake yellow in case the game does
    plain = os.path.join(outdir, 'GIM', 'T2_PIERRE_WHITE.GIM')
    T.image_to_gim(Image.new('RGBA', (32, 32), (*map(int, YELLOW), 255)), plain,
                   like=os.path.join(originals, 'T2_PIERRE_WHITE.GIM'))
    T.gim_to_image(plain).save(os.path.join(outdir, 'PNG', 'T2_PIERRE_WHITE.png'))
    print(f'wrote {outdir}: PIERRE.DVS ({len(model)} bytes), 16 faces')


if __name__ == '__main__':
    main()
