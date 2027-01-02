#!/usr/bin/env python3
"""Pure-Python ISO9660 disc image reader and extractor (Python 3.8+ stdlib only)."""

import argparse
import hashlib
import os
import struct
import sys
from typing import Dict, Iterator, List, NamedTuple, Optional, Sequence, Set, Tuple

PVD_SECTOR = 16
SECTOR_SIZE = 2048
CHUNK_SIZE = 1 << 20
FLAG_DIRECTORY = 0x02
FLAG_MULTI_EXTENT = 0x80


class IsoError(Exception):
    """Raised when an ISO9660 image is invalid, corrupt, or unsafe to extract."""


class IsoEntry(NamedTuple):
    path: str
    name: str
    size: int
    is_dir: bool
    extents: Tuple[Tuple[int, int], ...]


def md5_file(path: str, chunk_size: int = CHUNK_SIZE) -> str:
    """Return lowercase hex MD5 of a file (Redump disc verification only)."""
    try:
        digest = hashlib.md5(usedforsecurity=False)  # nosemgrep: python.lang.security.insecure-hash-algorithms-md5.insecure-hash-algorithm-md5
    except TypeError:  # Python 3.8
        digest = hashlib.md5()  # nosec B324 # nosemgrep: python.lang.security.insecure-hash-algorithms-md5.insecure-hash-algorithm-md5
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_component(name: str) -> str:
    if not name or name in (".", "..") or any(ch in name for ch in "/\\\x00:"):
        raise IsoError(f"Unsafe ISO9660 entry name: {name!r}")
    return name


def _clean_iso_name(raw_name: bytes, is_dir: bool) -> str:
    text = raw_name.decode("latin1")
    if not is_dir and ";" in text:
        base, _, ver = text.rpartition(";")
        if ver.isdigit():
            text = base
    if text in (".", ".."):
        raise IsoError(f"Unsafe ISO9660 entry name: {text!r}")
    if not is_dir and text.endswith("."):
        text = text[:-1]
    return _validate_component(text)


def _normalize_lookup_path(iso_path: str) -> str:
    parts = [p for p in iso_path.replace("\\", "/").strip("/").split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise IsoError(f"Unsafe ISO path: {iso_path!r}")
    return "/".join(parts)


def _safe_join(dest_root: str, parts: Sequence[str]) -> str:
    if not parts:
        raise IsoError("Cannot extract an entry with an empty path.")
    abs_root = os.path.abspath(dest_root)
    target = os.path.abspath(os.path.join(abs_root, *(_validate_component(p) for p in parts)))
    try:
        common = os.path.commonpath([abs_root, target])
    except ValueError as exc:
        raise IsoError(f"Refusing to write outside output directory: {target!r}") from exc
    if common != abs_root or target == abs_root:
        raise IsoError(f"Refusing to write outside output directory: {target!r}")
    return target


def _unpack_record(data: bytes, pos: int, dir_lba: int) -> Tuple[int, int, int, int, bytes]:
    rec_len = data[pos]
    if rec_len < 33 or pos + rec_len > len(data):
        raise IsoError(f"Corrupt directory record (len {rec_len} at {pos} in LBA {dir_lba}).")
    name_len = data[pos + 32]
    if 33 + name_len > rec_len:
        raise IsoError(f"Corrupt directory record (name len {name_len} > record len {rec_len}).")
    lba = struct.unpack_from("<I", data, pos + 2)[0] + data[pos + 1]
    size = struct.unpack_from("<I", data, pos + 10)[0]
    return rec_len, lba, size, data[pos + 25], data[pos + 33 : pos + 33 + name_len]


class Iso9660:
    """Read-only ISO9660 disc image reader and extractor."""

    def __init__(self, path: str) -> None:
        self.path = os.fspath(path)
        self._fp = open(self.path, "rb")
        try:
            self._fp.seek(0, os.SEEK_END)
            self.file_size = self._fp.tell()
            self._read_pvd()
        except Exception:
            self._fp.close()
            raise

    def close(self) -> None:
        if not self._fp.closed:
            self._fp.close()

    def __enter__(self) -> "Iso9660":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _read_pvd(self) -> None:
        pvd_offset = PVD_SECTOR * SECTOR_SIZE
        if self.file_size < pvd_offset + SECTOR_SIZE:
            raise IsoError(f"File too small for ISO9660 PVD: {self.path}")
        self._fp.seek(pvd_offset)
        pvd = self._fp.read(SECTOR_SIZE)
        if len(pvd) != SECTOR_SIZE or pvd[0] != 1 or pvd[1:6] != b"CD001" or pvd[6] != 1:
            raise IsoError(f"Not a valid ISO9660 image (bad PVD at sector 16): {self.path}")
        block_size = struct.unpack_from("<H", pvd, 128)[0]
        if block_size < 512 or (block_size & (block_size - 1)) != 0:
            raise IsoError(f"Unsupported ISO9660 logical block size ({block_size}) in {self.path}")
        self.block_size = block_size
        self.volume_id = pvd[40:72].decode("latin1").strip()
        root = pvd[156:190]
        if len(root) < 34 or root[0] < 34 or not (root[25] & FLAG_DIRECTORY):
            raise IsoError("Invalid root directory record in PVD.")
        self.root_lba = struct.unpack_from("<I", root, 2)[0] + root[1]
        self.root_size = struct.unpack_from("<I", root, 10)[0]

    def _read_exact(self, lba: int, size: int) -> bytes:
        offset = lba * self.block_size
        if offset < 0 or size < 0 or offset + size > self.file_size:
            raise IsoError(f"ISO9660 image ended early (needed {size} bytes at LBA {lba}).")
        self._fp.seek(offset)
        data = self._fp.read(size)
        if len(data) != size:
            raise IsoError(f"ISO9660 image ended early while reading LBA {lba}.")
        return data

    def _parse_directory(self, dir_lba: int, dir_size: int) -> List[Tuple[str, bool, int, Tuple[Tuple[int, int], ...]]]:
        data = self._read_exact(dir_lba, dir_size)
        entries: List[Tuple[str, bool, int, Tuple[Tuple[int, int], ...]]] = []
        pending_name: Optional[str] = None
        pending_extents: List[Tuple[int, int]] = []
        pos = 0
        while pos < len(data):
            if data[pos] == 0:
                pos = ((pos // self.block_size) + 1) * self.block_size
                continue
            rec_len, lba, size, flags, raw_name = _unpack_record(data, pos, dir_lba)
            pos += rec_len
            if raw_name in (b"\x00", b"\x01"):
                if pending_name is not None:
                    raise IsoError(f"Incomplete multi-extent record for {pending_name!r}.")
                continue
            is_dir, is_multi = bool(flags & FLAG_DIRECTORY), bool(flags & FLAG_MULTI_EXTENT)
            name = _clean_iso_name(raw_name, is_dir)
            if pending_name is not None:
                if is_dir or name != pending_name:
                    raise IsoError(f"Incomplete multi-extent record for {pending_name!r}.")
                pending_extents.append((lba, size))
                if not is_multi:
                    entries.append((pending_name, False, sum(s for _, s in pending_extents), tuple(pending_extents)))
                    pending_name, pending_extents = None, []
            elif is_multi:
                if is_dir:
                    raise IsoError(f"Multi-extent flag invalid on directory {name!r}.")
                pending_name, pending_extents = name, [(lba, size)]
            else:
                entries.append((name, is_dir, size, ((lba, size),)))
        if pending_name is not None:
            raise IsoError(f"Unterminated multi-extent record for {pending_name!r}.")
        return entries

    def _walk_dir(self, dir_lba: int, dir_size: int, prefix: str, include_dirs: bool, ancestors: Set[Tuple[int, int]]) -> Iterator[IsoEntry]:
        for name, is_dir, size, extents in self._parse_directory(dir_lba, dir_size):
            rel = f"{prefix}/{name}" if prefix else name
            entry = IsoEntry(rel, name, size, is_dir, extents)
            if not is_dir:
                yield entry
                continue
            key = (extents[0][0], size)
            if key in ancestors:
                raise IsoError(f"Directory cycle detected at ISO path {rel!r}.")
            if include_dirs:
                yield entry
            yield from self._walk_dir(extents[0][0], size, rel, include_dirs, ancestors | {key})

    def walk(self, include_dirs: bool = False) -> Iterator[IsoEntry]:
        yield from self._walk_dir(self.root_lba, self.root_size, "", include_dirs, {(self.root_lba, self.root_size)})

    def list_files(self) -> List[str]:
        return [entry.path for entry in self.walk(include_dirs=False)]

    def get_entry(self, iso_path: str, *, case_sensitive: bool = False) -> Optional[IsoEntry]:
        wanted = _normalize_lookup_path(iso_path)
        if not wanted:
            return None
        key = wanted if case_sensitive else wanted.lower()
        for entry in self.walk(include_dirs=True):
            if (entry.path if case_sensitive else entry.path.lower()) == key:
                return entry
        return None

    def extract_entry(self, entry: IsoEntry, dest_path: str, *, overwrite: bool = True, chunk_size: int = CHUNK_SIZE) -> str:
        if entry.is_dir:
            os.makedirs(dest_path, exist_ok=True)
            return dest_path
        if not overwrite and os.path.exists(dest_path):
            raise FileExistsError(f"File already exists: {dest_path} (pass --overwrite to replace it).")
        for lba, length in entry.extents:
            if lba * self.block_size < 0 or length < 0 or lba * self.block_size + length > self.file_size:
                raise IsoError(f"ISO9660 image ended early while preparing to extract {entry.path!r}.")
        os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
        with open(dest_path, "wb") as out:
            for lba, length in entry.extents:
                self._fp.seek(lba * self.block_size)
                remaining = length
                while remaining > 0:
                    chunk = self._fp.read(min(remaining, chunk_size))
                    if not chunk:
                        raise IsoError(f"ISO9660 image ended early while extracting {entry.path!r}.")
                    out.write(chunk)
                    remaining -= len(chunk)
        return dest_path

    def extract_file(self, iso_path: str, dest_path: str, *, case_sensitive: bool = False, overwrite: bool = True, chunk_size: int = CHUNK_SIZE) -> str:
        entry = self.get_entry(iso_path, case_sensitive=case_sensitive)
        if entry is None or entry.is_dir:
            raise FileNotFoundError(f"File not found in ISO: {iso_path}")
        return self.extract_entry(entry, dest_path, overwrite=overwrite, chunk_size=chunk_size)

    def extract_all(self, dest_dir: str, *, overwrite: bool = True, chunk_size: int = CHUNK_SIZE) -> List[str]:
        return _extract_planned(self, list(self.walk(include_dirs=True)), dest_dir, flat=False, overwrite=overwrite, chunk_size=chunk_size)


def _select_entries(iso: Iso9660, only_paths: Sequence[str]) -> List[IsoEntry]:
    all_entries = list(iso.walk(include_dirs=True))
    by_lower: Dict[str, IsoEntry] = {e.path.lower(): e for e in all_entries}
    files = [e for e in all_entries if not e.is_dir]
    selected, seen = [], set()
    for raw_req in only_paths:
        key = _normalize_lookup_path(raw_req).lower()
        match = by_lower.get(key)
        if match is None:
            raise FileNotFoundError(f"Path not found in ISO: {raw_req}")
        for entry in ([f for f in files if f.path.lower().startswith(key + "/")] if match.is_dir else [match]):
            if entry.path not in seen:
                selected.append(entry)
                seen.add(entry.path)
    return selected


def _extract_planned(
    iso: Iso9660, entries: Sequence[IsoEntry], dest_dir: str, *, flat: bool, overwrite: bool, chunk_size: int = CHUNK_SIZE
) -> List[str]:
    plan: List[Tuple[IsoEntry, str]] = []
    seen: Set[str] = set()
    for entry in entries:
        target = _safe_join(dest_dir, [entry.name] if flat else entry.path.split("/"))
        if not entry.is_dir:
            key = os.path.normcase(target)
            if key in seen:
                raise IsoError(f"Multiple ISO files map to the same output path: {target}")
            seen.add(key)
            if not overwrite and os.path.exists(target):
                raise FileExistsError(f"File already exists: {target} (pass --overwrite to replace it).")
        plan.append((entry, target))

    os.makedirs(dest_dir, exist_ok=True)
    extracted: List[str] = []
    for entry, target in plan:
        iso.extract_entry(entry, target, overwrite=overwrite, chunk_size=chunk_size)
        if not entry.is_dir:
            extracted.append(target)
    return extracted


def _run_cli(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.md5:
        expected = args.md5.strip().lower()
        actual = md5_file(args.iso)
        if actual != expected:
            raise IsoError(f"MD5 checksum mismatch for {args.iso} (got {actual}, expected {expected}).")
        if not args.list and not args.output:
            if not args.quiet:
                print(f"MD5 OK: {actual}")
            return 0
    if args.list:
        with Iso9660(args.iso) as iso:
            for path in iso.list_files():
                print(path)
        return 0
    if not args.output:
        parser.error("the following arguments are required unless --list or --md5 is used: -o/--output")
    with Iso9660(args.iso) as iso:
        if args.only or args.flat:
            entries = _select_entries(iso, args.only) if args.only else list(iso.walk(include_dirs=False))
            extracted = _extract_planned(iso, entries, args.output, flat=args.flat, overwrite=args.overwrite)
        else:
            extracted = iso.extract_all(args.output, overwrite=args.overwrite)
    if not args.quiet:
        print(f"Extracted {len(extracted)} file(s) to {args.output}.")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Extract files from a PSP/ISO9660 .iso disc image.")
    p.add_argument("iso", help="Path to the ISO9660 .iso file.")
    p.add_argument("-o", "--output", metavar="DIR", help="Output folder to extract files into.")
    p.add_argument("--md5", metavar="HASH", help="Verify the ISO MD5 checksum before extracting.")
    p.add_argument("--list", action="store_true", help="List all file paths in the ISO and exit.")
    p.add_argument("--only", action="append", metavar="PATH", help="Extract only this path (repeatable).")
    p.add_argument("--flat", action="store_true", help="Write extracted files directly into output dir.")
    p.add_argument("--overwrite", action="store_true", help="Overwrite existing files in output dir.")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress status messages on stdout.")
    args = p.parse_args(argv)
    if not os.path.isfile(args.iso):
        print(f"Error: ISO file not found: {args.iso}", file=sys.stderr)
        return 1
    try:
        return _run_cli(args, p)
    except (IsoError, FileNotFoundError, FileExistsError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
