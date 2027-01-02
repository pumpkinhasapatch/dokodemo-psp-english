"""Convert PNG textures to the game's GIM format. Replaces pngquant and GimConv in build.py.

The result has the layout GimConv writes with "-bpp4 -N": 16 colours (index4, RGBA8888
palette) with the pixels in normal order, not swizzled. Rows are padded to 16 bytes.
The colours are picked by imagequant, the library pngquant is made with.
"""
import struct

HEADER = b"MIG.00.1PSP\0\0\0\0\0"


def _block(kind, fmt, width, height, bpp, axis, body, mask=0):
    """An image (kind 4) or palette (kind 5) block: chunk header, 64 bytes of info, pixel data."""
    size = 0x50 + len(body)
    return struct.pack("<4I 2I 4H 2H 3I 2I 4H 4I",
                       kind, size, size, 0x10,
                       0x30, fmt, width, height, bpp, 16,
                       1, 2, 0, 0x30, 0x40,
                       size - 0x10, mask, axis, 1, 3, 1,
                       0x40, 0, 0, 0) + body


def encode(width, height, pixels, palette):
    """Build a GIM. `pixels` has one palette index per byte, `palette` is RGBA bytes."""
    if len(palette) > 64:
        raise ValueError("a 4-bit GIM can only have 16 colours")
    # GimConv sets this when it reads the 1 or 2-bit PNGs that pngquant writes for so few colours
    mask = 1 if len(palette) <= 8 else 3 if len(palette) <= 16 else 0
    palette = bytes(palette).ljust(64, b"\0")
    pitch = (width + 31) // 32 * 16
    rows = bytearray()
    for y in range(height):
        row = pixels[y * width:(y + 1) * width]
        row += b"\0" * (len(row) % 2)
        rows += bytes(lo | hi << 4 for lo, hi in zip(row[::2], row[1::2])).ljust(pitch, b"\0")
    image = _block(4, 4, width, height, 4, 1, bytes(rows), mask)
    clut = _block(5, 3, 16, 1, 32, 2, palette)
    picture = struct.pack("<4I", 3, 0x10 + len(image) + len(clut), 0x10, 0x10) + image + clut
    return HEADER + struct.pack("<4I", 2, 0x10 + len(picture), 0x10, 0x10) + picture


def size(data):
    """(width, height) of a GIM, or None if it is something else or laid out differently."""
    if data[:4] != b"MIG." or data[0x30:0x32] != b"\x04\0":
        return None
    return struct.unpack_from("<2H", data, 0x48)


def from_png(path):
    import imagequant
    from PIL import Image
    with Image.open(path) as image:
        rgba = image.convert("RGBA")
    pixels, palette = imagequant.quantize_raw_rgba_bytes(rgba.tobytes(), rgba.width, rgba.height, max_colors=16)
    count = max(pixels) + 1   # the palette imagequant returns always has room for 256 colours
    return encode(rgba.width, rgba.height, pixels, bytes(palette[:count * 4]))
