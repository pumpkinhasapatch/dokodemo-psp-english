"""Move Pierre's shoulder and hip joints outward in his DAK animations, to
match the PIERRE.DVS that jake_build.py writes.  Only the T (position) keys of
nodes 8, 9, 11 and 12 change; rotations and timing are untouched.

usage: python3 -I tweak_daks.py ORIGINAL_INU_DIR OUTDIR

PIERRE_RUN_L.DAK only exists on the title screen: run this on a folder holding
the original CHARMODEL_TITLE copy too, and write it to CHARMODEL_TITLE.
"""
import os, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jake_build import SHIFTS


def tweak(data):
    d, p, moved = bytearray(data), 0x20, set()
    while p < len(d):
        following = struct.unpack_from('<I', d, p)[0]*4
        node, tracks = struct.unpack_from('<HH', d, p+4)
        o = p+72
        for _ in range(tracks):
            kind, mode, count = struct.unpack_from('<BBH', d, o)
            o += 4
            if kind == 1:                     # base xyz (+ scale), then keys
                if node in SHIFTS:
                    z = struct.unpack_from('<f', d, o+8)[0]
                    struct.pack_into('<f', d, o+8, z+SHIFTS[node])
                    moved.add(node)
                o += 28 if mode == 1 else 16+40*count
            elif kind == 2:
                o += count*{1: 12, 2: 16}[mode]
            else:
                o += count*8
        assert o <= following, 'track data runs past its node'
        p = following
    return bytes(d), moved


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    source, outdir = sys.argv[1:]
    os.makedirs(outdir, exist_ok=True)
    changed = same = 0
    for name in sorted(os.listdir(source)):
        if not name.upper().endswith('.DAK'):
            continue
        with open(os.path.join(source, name), 'rb') as f:
            data, moved = tweak(f.read())
        if not moved:                         # nothing to change: ship nothing
            same += 1
            continue
        with open(os.path.join(outdir, name), 'wb') as f:
            f.write(data)
        changed += 1
    print(f'{changed} animations changed, {same} without shoulder or hip keys')


if __name__ == '__main__':
    main()
