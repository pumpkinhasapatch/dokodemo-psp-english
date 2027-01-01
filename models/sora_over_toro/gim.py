#!/usr/bin/env python3
"""PSP GIM <-> PNG.   gim.py in.gim out.png   |   gim.py in.png out.gim

GIM -> PNG is done with hacktools (pip install hacktools).
PNG -> GIM writes a new 16-colour GIM laid out like the game's face textures
(hacktools can only overwrite the pixels of an existing GIM).
"""
import os
import struct
import sys
import tempfile

from PIL import Image


def _narrow_4bpp(path):
    """Unswizzled 16-colour GIM narrower than 32 pixels, or None.  Its rows are
    padded to 16 bytes, which hacktools does not allow for."""
    with open(path, 'rb') as f:
        d = f.read()
    if d[:8] != b'MIG.00.1':
        return None
    blocks, p = {}, 0x10
    while p+16 <= len(d):
        ident, _, size, next_block = struct.unpack_from('<HHII', d, p)
        if ident in (4, 5):
            head = p+16
            _, _, fmt, order, w, h = struct.unpack_from('<6H', d, head)
            start = head + struct.unpack_from('<I', d, head+0x1c)[0]
            blocks[ident] = fmt, order, w, h, start
        if not next_block:
            break
        p += next_block
    if 4 not in blocks or 5 not in blocks:
        return None
    fmt, order, w, h, start = blocks[4]
    if fmt != 4 or order or w >= 32 or blocks[5][0] != 3:
        return None
    pitch = 16
    colours = [tuple(d[blocks[5][4]+i*4:blocks[5][4]+i*4+4]) for i in range(16)]
    im = Image.new('RGBA', (w, h))
    im.putdata([colours[d[start+y*pitch+x//2] >> (x % 2*4) & 15]
                for y in range(h) for x in range(w)])
    return im


def gim_to_image(path):
    narrow = _narrow_4bpp(path)
    if narrow:
        return narrow
    from hacktools import psp
    gim = psp.readGIM(path)
    im = gim.images[0]
    with tempfile.TemporaryDirectory() as tmp:
        png = os.path.join(tmp, 't.png')
        psp.drawGIM(png, gim)
        # hacktools appends a palette swatch to the right; crop it off
        return Image.open(png).convert('RGBA').crop((0, 0, im.width, im.height))


def _block(ident, payload):
    n = 16 + len(payload)
    return struct.pack('<HHIII', ident, 0x10, n, n, 16) + payload


def _image(ident, fmt, order, w, h, bpp, data):
    # pitch is aligned to 16 bytes; swizzled images also to 8 rows
    head = struct.pack('<12HIIII4HI', 0x30, 0, fmt, order, w, h, bpp, 16,
                       8 if order else 1, 2, 0, 0, 0x30, 0x40, 0x40+len(data), 0,
                       1 if ident == 4 else 2, 1, 3, 1, 0x40)
    return _block(ident, head.ljust(0x40, b'\0') + data)


def _swizzle(rows, pitch, height):
    out = bytearray()
    for by in range(height // 8):
        for bx in range(pitch // 16):
            for y in range(8):
                o = (by*8+y)*pitch + bx*16
                out += rows[o:o+16]
    return bytes(out)


def image_to_gim(img, path, bpp=8):
    """bpp=4: 16 colours, unswizzled, like the game's face textures.
    bpp=8: 256 colours, swizzled.  An opaque input gives an opaque palette."""
    img = img.convert('RGBA')
    w, h = img.size
    n = 1 << bpp
    if img.getextrema()[3][0] == 255:
        q = img.convert('RGB').quantize(n, method=Image.Quantize.MEDIANCUT, kmeans=4,
                                        dither=Image.Dither.NONE)
        rgb = q.getpalette()[:n*3]
        pal = b''.join(bytes(rgb[i:i+3]) + b'\xff' for i in range(0, len(rgb), 3))
        pal += b'\0\0\0\xff' * (n - len(pal)//4)
    else:
        q = img.quantize(n, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        pal = bytes(q.getpalette('RGBA')).ljust(n*4, b'\0')
    swizzle = bpp == 8
    pitch = (w*bpp//8 + 15) & ~15
    th = (h+7) & ~7 if swizzle else h
    px = q.tobytes()
    lines = []
    for y in range(h):
        line = px[y*w:(y+1)*w]
        if bpp == 4:                    # first pixel in the low nibble
            line = bytes(line[x] | (line[x+1] if x+1 < w else 0) << 4 for x in range(0, w, 2))
        lines.append(line.ljust(pitch, b'\0'))
    rows = b''.join(lines) + bytes(pitch*(th-h))
    if swizzle:
        rows = _swizzle(rows, pitch, th)
    pic = (_image(4, 4 if bpp == 4 else 5, int(swizzle), w, h, bpp, rows)
           + _image(5, 3, 0, n, 1, 32, pal))
    picture = struct.pack('<HHIII', 3, 0x10, 16+len(pic), 16, 16) + pic
    root = struct.pack('<HHIII', 2, 0x10, 16+len(picture), 16, 16) + picture
    with open(path, 'wb') as f:
        f.write(b'MIG.00.1PSP\0\0\0\0\0' + root)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1:]
    if src.lower().endswith('.gim'):
        gim_to_image(src).save(dst)
    else:
        image_to_gim(Image.open(src), dst, bpp=4)
    print('wrote', dst)
