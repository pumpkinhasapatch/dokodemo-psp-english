"""Read and write the game's DATA.BP archive. Replaces tools/bpar in build.py and pool_build.py.

DATA.BP holds about 700 .BPM archives, and each of those holds the game's files. Both use the
same layout (all numbers are little-endian u32):

    file count, table slots, length of the names, header size
    one 16-byte slot per table entry:  name offset, data offset, size, unknown
        (an unused slot starts with FF FF)
    the file names, NUL-terminated, with \\ between folders
    the file data, at header size + data offset

A new file may be bigger than the old one: everything behind it moves and both tables are
updated. A smaller file is padded with zeros to the old size, so nothing has to move.
Standard library only.
"""
import os
import struct


class Entry:
    """One file. `slot` and `start` are positions in the whole archive."""
    __slots__ = ("name", "slot", "start", "offset", "size")

    def __init__(self, name, slot, start, offset, size):
        self.name, self.slot, self.start, self.offset, self.size = name, slot, start, offset, size


def read_table(data, base, end):
    """List the files of the archive that lies at data[base:end]."""
    if end - base < 16:
        raise ValueError("archive is too short")
    _count, slots, names_len, header = struct.unpack_from("<4I", data, base)
    names = base + 16 + slots * 16
    if names + names_len > end or base + header > end:
        raise ValueError(f"damaged archive header at 0x{base:X}")
    entries = []
    for slot in range(base + 16, names, 16):
        if data[slot:slot + 2] == b"\xFF\xFF":
            continue
        name_off, offset, size = struct.unpack_from("<3I", data, slot)
        start = base + header + offset
        name_end = data.find(b"\0", names + name_off, end)
        if name_end < 0 or start + size > end:
            raise ValueError(f"damaged archive entry at 0x{slot:X}")
        name = data[names + name_off:name_end].decode("cp932", "replace")
        entries.append(Entry(name, slot, start, offset, size))
    return entries


class Archive:
    def __init__(self, path):
        self.path = os.fspath(path)
        with open(self.path, "rb") as f:
            self.data = bytearray(f.read())
        self._index()

    def _index(self):
        self.packs = read_table(self.data, 0, len(self.data))
        self.files = {}   # name -> (pack, file). The first one wins, as in bpar.
        for pack in self.packs:
            if pack.name.upper().endswith(".BPM"):
                for entry in read_table(self.data, pack.start, pack.start + pack.size):
                    self.files.setdefault(entry.name, (pack, entry))

    def _find(self, name):
        try:
            return self.files[name.replace("/", "\\")]
        except KeyError:
            raise KeyError(f"{name} is not in {os.path.basename(self.path)}") from None

    def __contains__(self, name):
        return name.replace("/", "\\") in self.files

    def size(self, name):
        return self._find(name)[1].size

    def read(self, name):
        entry = self._find(name)[1]
        return bytes(self.data[entry.start:entry.start + entry.size])

    def replace(self, name, new):
        """Put `new` in place of the file `name` (in memory, call save() afterwards)."""
        pack, entry = self._find(name)
        new = bytes(new)
        new += b"\0" * (entry.size - len(new))
        grow = len(new) - entry.size
        self.data[entry.start:entry.start + entry.size] = new
        if not grow:
            return
        for target, group in ((entry, read_slots(self.data, pack.start)), (pack, read_slots(self.data, 0))):
            for slot in group:
                offset, size = struct.unpack_from("<2I", self.data, slot + 4)
                if slot == target.slot:
                    struct.pack_into("<I", self.data, slot + 8, size + grow)
                elif offset > target.offset:
                    struct.pack_into("<I", self.data, slot + 4, offset + grow)
        self._index()

    def save(self):
        """Write to a temporary file first, so a failure cannot leave half an archive behind."""
        temp = self.path + ".tmp"
        with open(temp, "wb") as f:
            f.write(self.data)
        os.replace(temp, self.path)


def read_slots(data, base):
    """Positions of the used table slots of the archive at `base`."""
    slots = struct.unpack_from("<I", data, base + 4)[0]
    return [s for s in range(base + 16, base + 16 + slots * 16, 16) if data[s:s + 2] != b"\xFF\xFF"]
