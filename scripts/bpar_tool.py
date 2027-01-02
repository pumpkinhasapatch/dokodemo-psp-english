#!/usr/bin/env python3
"""Pure-Python tool for Doko Demo Issyo PSP .BP and .BPM archives.

Reads, lists, verifies, extracts, and injects files in single-level (.BPM/.BP)
and 2-level (DATA.BP containing *.BPM sub-archives) archives using only the
Python 3.8+ standard library. Same-size and smaller replacements overwrite in
place (zero-padding shrunk tails); larger replacements repack only affected
archive(s) with 16-byte inner and 2048-byte outer alignment, preserving empty
slots, header padding, and each entry's 4th metadata word.
"""
from __future__ import annotations

import argparse
import contextlib
from dataclasses import dataclass
import fnmatch
import io
import os
from pathlib import Path
import struct
import sys
import tempfile
from typing import BinaryIO, Dict, List, Mapping, Optional, Sequence, Tuple, Union

PathLike = Union[str, os.PathLike]
Payload = Union[bytes, bytearray, memoryview, PathLike]
INNER_ALIGN, OUTER_ALIGN, CHUNK_SIZE = 16, 2048, 4 * 1024 * 1024
_U32X4 = struct.Struct("<4I")
_GLOB_CHARS = set("*?[")


class BparError(Exception):
    """Raised on archive format, path, lookup, or injection errors."""


@dataclass(frozen=True)
class BPEntry:
    slot_index: int
    name: str
    raw_name: bytes
    filename_offset: int
    data_offset: int
    filesize: int
    unknown: int
    archive_base: int
    header_size: int

    @property
    def abs_offset(self) -> int:
        return self.archive_base + self.header_size + self.data_offset


@dataclass(frozen=True)
class BPHeader:
    num_files: int
    file_info_slots: int
    filenames_length: int
    header_size: int
    archive_base: int
    archive_size: int
    entries: Tuple[BPEntry, ...]
    header_bytes: bytes


@dataclass(frozen=True)
class NestedEntry:
    bpm: Optional[BPEntry]
    entry: BPEntry

    @property
    def qualified_name(self) -> str:
        return self.entry.name if self.bpm is None else f"{self.bpm.name}:{self.entry.name}"


@dataclass(frozen=True)
class InjectResult:
    archive_path: Path
    output_path: Path
    replaced: Tuple[Tuple[str, int, int], ...]
    repacked_bpms: Tuple[str, ...]
    repacked_outer: bool
    old_archive_size: int
    new_archive_size: int


def _decode_name(raw: bytes) -> str:
    try:
        return raw.decode("cp932")
    except UnicodeDecodeError:
        return raw.decode("latin1")


def normalize_archive_path(path: str) -> str:
    """Normalize an archive path to backslash form; reject empty, NUL, or '..'."""
    if not path or "\x00" in path:
        raise BparError(f"Invalid archive path: {path!r}")
    norm = path.replace("/", "\\")
    while norm.startswith(".\\"):
        norm = norm[2:]
    parts = [p for p in norm.lstrip("\\").split("\\") if p and p != "."]
    if not parts or ".." in parts:
        raise BparError(f"Invalid or traversal archive path: {path!r}")
    return "\\".join(parts)


def safe_extract_path(out_dir: PathLike, archive_name: str) -> Path:
    """Map an archive member name to a safe path inside out_dir."""
    if not archive_name or "\x00" in archive_name or archive_name.startswith(("\\", "/")):
        raise BparError(f"Invalid or absolute archive member name: {archive_name!r}")
    raw_parts = archive_name.replace("\\", "/").split("/")
    if raw_parts and ":" in raw_parts[0]:
        raise BparError(f"Drive-prefixed path not allowed in archive: {archive_name!r}")
    parts = [p for p in raw_parts if p and p != "."]
    if not parts or ".." in parts:
        raise BparError(f"Unsafe or empty archive member name: {archive_name!r}")
    base = Path(out_dir).resolve()
    dest = base.joinpath(*parts).resolve()
    try:
        dest.relative_to(base)
    except ValueError as exc:
        raise BparError(f"Archive member {archive_name!r} escapes output directory {base}") from exc
    return dest


def _match_any_pattern(name: str, patterns: Optional[Sequence[str]]) -> bool:
    if not patterns:
        return True
    norm = name.replace("\\", "/").upper()
    return any(fnmatch.fnmatchcase(norm, p.replace("\\", "/").lstrip("./").upper()) for p in patterns)


def _match_bpm_filters(name: str, inc: Optional[Sequence[str]], exc: Optional[Sequence[str]]) -> bool:
    upper = name.upper()
    if inc and not any(fnmatch.fnmatchcase(upper, p.upper()) for p in inc):
        return False
    return not (exc and any(fnmatch.fnmatchcase(upper, p.upper()) for p in exc))


def _resolve_local_path(raw: str) -> Path:
    p = Path(raw)
    if not p.exists() and "\\" in raw and os.sep != "\\":
        alt = Path(raw.replace("\\", os.sep))
        if alt.exists():
            return alt
    return p


def _parse_slot_entries(hdr: bytes, slots: int, names_len: int, hdr_size: int, base: int, data_len: int, label: str) -> List[BPEntry]:
    table_end, names_end = 16 + slots * 16, 16 + slots * 16 + names_len
    entries: List[BPEntry] = []
    for slot_idx in range(slots):
        fn_off, data_off, filesize, unknown = _U32X4.unpack_from(hdr, 16 + slot_idx * 16)
        if (fn_off & 0xFFFF) == 0xFFFF:
            continue
        if fn_off >= names_len:
            raise BparError(f"{label}: slot {slot_idx} filename_offset ({fn_off}) >= filenames_length ({names_len})")
        nul = hdr.find(b"\x00", table_end + fn_off, names_end)
        if nul == -1:
            raise BparError(f"{label}: slot {slot_idx} filename at offset {fn_off} is not NUL-terminated")
        raw_name = hdr[table_end + fn_off:nul]
        name = _decode_name(raw_name)
        if data_off + filesize > data_len:
            raise BparError(f"{label}: entry {name!r} (offset={data_off}, size={filesize}) exceeds data region ({data_len})")
        entries.append(BPEntry(slot_idx, name, raw_name, fn_off, data_off, filesize, unknown, base, hdr_size))
    return entries


def parse_header(stream: BinaryIO, archive_size: int, base_offset: int = 0, label: str = "archive") -> BPHeader:
    """Parse and validate a .BP / .BPM header from a seekable binary stream."""
    if archive_size < 16:
        raise BparError(f"{label}: truncated header ({archive_size} bytes)")
    stream.seek(base_offset)
    first16 = stream.read(16)
    if len(first16) != 16:
        raise BparError(f"{label}: could not read 16-byte header at offset {base_offset}")
    num_files, slots, names_len, hdr_size = _U32X4.unpack(first16)
    if num_files > slots or hdr_size < 16 + slots * 16 + names_len or hdr_size > archive_size:
        raise BparError(f"{label}: invalid header fields (files={num_files}, slots={slots}, hdr={hdr_size}, size={archive_size})")
    rest = stream.read(hdr_size - 16)
    if len(rest) != hdr_size - 16:
        raise BparError(f"{label}: truncated header body (got {16 + len(rest)} of {hdr_size} bytes)")
    header_bytes = first16 + rest
    entries = _parse_slot_entries(header_bytes, slots, names_len, hdr_size, base_offset, archive_size - hdr_size, label)
    if len(entries) != num_files:
        raise BparError(f"{label}: active slot count ({len(entries)}) != num_files ({num_files})")
    return BPHeader(num_files, slots, names_len, hdr_size, base_offset, archive_size, tuple(entries), header_bytes)


def is_nested_archive(header: BPHeader) -> bool:
    """Return True if this archive contains .BPM sub-archives (like DATA.BP)."""
    return any(e.name.upper().endswith(".BPM") for e in header.entries)


def _align_cursor(cursor: int, header_size: int, align: int, align_abs: bool) -> int:
    rem = (((header_size + cursor) if align_abs else cursor) % align) if align > 1 else 0
    return cursor if rem == 0 else cursor + (align - rem)


def _has_modified_overlap(ordered: Sequence[BPEntry], modified_slots: Mapping[int, int]) -> bool:
    for i, a in enumerate(ordered):
        if a.slot_index not in modified_slots or a.filesize == 0:
            continue
        a_end = a.data_offset + a.filesize
        for j, b in enumerate(ordered):
            if i != j and b.filesize > 0 and a.data_offset < b.data_offset + b.filesize and b.data_offset < a_end:
                return True
    return False


def _plan_repack(header: BPHeader, new_sizes: Mapping[int, int], align: int) -> Tuple[bool, int, int, Dict[int, Tuple[int, int]], int]:
    ordered = sorted(header.entries, key=lambda e: (e.data_offset, e.filesize, e.slot_index))
    first_grow = next((i for i, e in enumerate(ordered) if new_sizes.get(e.slot_index, e.filesize) > e.filesize), None)
    if _has_modified_overlap(ordered, new_sizes):
        first_grow = 0
    if first_grow is None:
        layout = {e.slot_index: (e.data_offset, new_sizes.get(e.slot_index, e.filesize)) for e in header.entries}
        data_len = header.archive_size - header.header_size
        return False, len(ordered), data_len, layout, data_len

    align_abs = (
        align > 1 and header.header_size % align != 0 and bool(ordered)
        and (header.header_size + ordered[0].data_offset) % align == 0 and ordered[0].data_offset % align != 0
    )
    layout = {e.slot_index: (e.data_offset, new_sizes.get(e.slot_index, e.filesize)) for e in ordered[:first_grow]}
    prefix_end = cursor = ordered[first_grow].data_offset
    for idx, entry in enumerate(ordered[first_grow:], first_grow):
        if idx > first_grow:
            cursor = _align_cursor(cursor, header.header_size, align, align_abs)
        size = new_sizes.get(entry.slot_index, entry.filesize)
        layout[entry.slot_index] = (cursor, size)
        cursor += size
    return True, first_grow, prefix_end, layout, _align_cursor(cursor, header.header_size, align, align_abs)


def _build_updated_header(header: BPHeader, layout: Mapping[int, Tuple[int, int]]) -> bytes:
    buf = bytearray(header.header_bytes)
    for entry in header.entries:
        new_off, new_size = layout[entry.slot_index]
        if (new_off, new_size) != (entry.data_offset, entry.filesize):
            struct.pack_into("<II", buf, 16 + entry.slot_index * 16 + 4, new_off, new_size)
    return bytes(buf)


def _stream_copy_range(src: BinaryIO, dst: BinaryIO, offset: int, length: int) -> None:
    if length <= 0:
        return
    src.seek(offset)
    remaining = length
    while remaining > 0:
        chunk = src.read(min(remaining, CHUNK_SIZE))
        if not chunk:
            raise BparError(f"Unexpected EOF while copying {length} bytes at offset {offset}")
        dst.write(chunk)
        remaining -= len(chunk)


def _write_zeros(dst: BinaryIO, count: int) -> None:
    block = b"\x00" * min(max(count, 0), 65536)
    while count > 0:
        n = min(count, len(block))
        dst.write(block[:n])
        count -= n


def _write_payload(dst: BinaryIO, val: Union[bytes, bytearray, memoryview, Path]) -> int:
    if isinstance(val, (bytes, bytearray, memoryview)):
        dst.write(val)
        return len(val)
    written = 0
    with open(val, "rb") as pf:
        for chunk in iter(lambda: pf.read(CHUNK_SIZE), b""):
            dst.write(chunk)
            written += len(chunk)
    return written


def _stream_inplace_region(src: BinaryIO, dst: BinaryIO, header: BPHeader, mods: Sequence[BPEntry], replacements: Mapping[int, Union[bytes, Path]], end_abs: int) -> None:
    src_pos = header.header_size
    for entry in mods:
        target_abs = header.header_size + entry.data_offset
        _stream_copy_range(src, dst, src_pos, target_abs - src_pos)
        _write_zeros(dst, entry.filesize - _write_payload(dst, replacements[entry.slot_index]))
        src_pos = target_abs + entry.filesize
    _stream_copy_range(src, dst, src_pos, end_abs - src_pos)


def _stream_patch_archive(src: BinaryIO, dst: BinaryIO, header: BPHeader, replacements: Mapping[int, Union[bytes, Path]], align: int) -> Tuple[bool, int]:
    """Stream-patch a .BP / .BPM archive from src into dst in a single pass."""
    new_sizes = {s: (len(v) if isinstance(v, (bytes, bytearray, memoryview)) else os.path.getsize(v)) for s, v in replacements.items()}
    repacked, first_grow, prefix_end, layout, final_data_size = _plan_repack(header, new_sizes, align)
    dst.write(_build_updated_header(header, layout))
    ordered = sorted(header.entries, key=lambda e: (e.data_offset, e.filesize, e.slot_index))
    if not repacked:
        mods = [e for e in ordered if e.slot_index in replacements]
        _stream_inplace_region(src, dst, header, mods, replacements, header.archive_size)
        return False, header.archive_size

    prefix_mods = [e for e in ordered[:first_grow] if e.slot_index in replacements]
    _stream_inplace_region(src, dst, header, prefix_mods, replacements, header.header_size + prefix_end)
    cursor = prefix_end
    for entry in ordered[first_grow:]:
        new_off, _ = layout[entry.slot_index]
        _write_zeros(dst, new_off - cursor)
        cursor = new_off
        if entry.slot_index in replacements:
            cursor += _write_payload(dst, replacements[entry.slot_index])
        else:
            _stream_copy_range(src, dst, header.header_size + entry.data_offset, entry.filesize)
            cursor += entry.filesize
    _write_zeros(dst, final_data_size - cursor)
    return True, header.header_size + final_data_size


def patch_archive_bytes(raw: bytes, replacements: Mapping[int, bytes], *, align: int = INNER_ALIGN, label: str = "archive") -> Tuple[bytes, bool]:
    """Patch one in-memory .BP / .BPM archive by slot_index -> new_bytes."""
    if not replacements:
        return raw, False
    src, dst = io.BytesIO(raw), io.BytesIO()
    repacked, _ = _stream_patch_archive(src, dst, parse_header(src, len(raw), label=label), replacements, align)
    return dst.getvalue(), repacked


def _collect_candidates(stream: BinaryIO, outer: BPHeader, *, deep: bool, bpm_patterns: Optional[Sequence[str]] = None, exclude_bpm_patterns: Optional[Sequence[str]] = None, include_non_bpm: bool = False) -> List[NestedEntry]:
    if not (deep and is_nested_archive(outer)):
        return [NestedEntry(None, e) for e in outer.entries if _match_bpm_filters(e.name, bpm_patterns, exclude_bpm_patterns)]
    items: List[NestedEntry] = []
    for bpm in outer.entries:
        if not _match_bpm_filters(bpm.name, bpm_patterns, exclude_bpm_patterns):
            continue
        if bpm.name.upper().endswith(".BPM"):
            inner_hdr = parse_header(stream, bpm.filesize, base_offset=bpm.abs_offset, label=bpm.name)
            items.extend(NestedEntry(bpm, inner) for inner in inner_hdr.entries)
        elif include_non_bpm:
            items.append(NestedEntry(None, bpm))
    return items


def list_entries(archive_path: PathLike, *, deep: bool = False, bpm_patterns: Optional[Sequence[str]] = None, exclude_bpm_patterns: Optional[Sequence[str]] = None, patterns: Optional[Sequence[str]] = None) -> List[NestedEntry]:
    """List entries in a .BP or .BPM archive (flat or recursively through *.BPM)."""
    path = Path(archive_path)
    with open(path, "rb") as f:
        outer = parse_header(f, path.stat().st_size, label=path.name)
        items = _collect_candidates(f, outer, deep=deep, bpm_patterns=bpm_patterns, exclude_bpm_patterns=exclude_bpm_patterns, include_non_bpm=True)
    return [item for item in items if _match_any_pattern(item.entry.name, patterns)]


def _entry_matches(item: NestedEntry, want_upper: str, want_bpm: Optional[str]) -> bool:
    if item.entry.name.upper() != want_upper:
        return False
    return want_bpm is None or (item.bpm is not None and item.bpm.name.upper() == want_bpm)


def _resolve_target(target_spec: str, candidates: Sequence[NestedEntry], *, allow_root_basename: bool = False) -> NestedEntry:
    want_bpm: Optional[str] = None
    if ":" in target_spec:
        bpm_part, _, inner_part = target_spec.partition(":")
        if bpm_part.upper().endswith(".BPM") and inner_part:
            want_bpm, norm_path = normalize_archive_path(bpm_part).upper(), normalize_archive_path(inner_part)
        else:
            norm_path = normalize_archive_path(target_spec)
    else:
        norm_path = normalize_archive_path(target_spec)

    matches = [c for c in candidates if _entry_matches(c, norm_path.upper(), want_bpm)]
    if not matches and allow_root_basename and want_bpm is None and "\\" in norm_path:
        base_upper = norm_path.rsplit("\\", 1)[-1].upper()
        matches = [c for c in candidates if "\\" not in c.entry.name and c.entry.name.upper() == base_upper]
    if not matches:
        raise BparError(f"Archive member not found: {target_spec!r}")
    if len(matches) > 1:
        names = ", ".join(m.qualified_name for m in matches)
        raise BparError(f"Archive member {target_spec!r} matched multiple entries ({names}); disambiguate with BPM:PATH")
    return matches[0]


def _decide_deep(nested: bool, target_specs: Sequence[str], deep: Optional[bool]) -> bool:
    if deep is True:
        if not nested:
            raise BparError("Archive contains no .BPM sub-archives for --deep operation")
        return True
    if deep is False or not nested:
        return False
    outer_flags = [":" not in s and normalize_archive_path(s).upper().endswith(".BPM") for s in target_specs]
    if all(outer_flags):
        return False
    if any(outer_flags):
        raise BparError("Cannot mix outer .BPM and inner file replacements; pass --flat or --deep")
    return True


def read_member(archive_path: PathLike, member: str, *, deep: Optional[bool] = None) -> bytes:
    """Read and return raw bytes of a single member from a .BP or .BPM archive."""
    path = Path(archive_path)
    with open(path, "rb") as f:
        outer = parse_header(f, path.stat().st_size, label=path.name)
        item = _resolve_target(member, _collect_candidates(f, outer, deep=_decide_deep(is_nested_archive(outer), [member], deep)))
        f.seek(item.entry.abs_offset)
        data = f.read(item.entry.filesize)
    if len(data) != item.entry.filesize:
        raise BparError(f"Short read for {item.qualified_name}: got {len(data)} of {item.entry.filesize} bytes")
    return data


def verify_archive(archive_path: PathLike, *, deep: bool = True) -> Tuple[int, int]:
    """Validate outer header and (if deep and nested) all inner .BPM headers."""
    path, inner_count = Path(archive_path), 0
    with open(path, "rb") as f:
        outer = parse_header(f, path.stat().st_size, label=path.name)
        if deep and is_nested_archive(outer):
            for bpm in outer.entries:
                if bpm.name.upper().endswith(".BPM"):
                    inner_count += len(parse_header(f, bpm.filesize, base_offset=bpm.abs_offset, label=bpm.name).entries)
    return len(outer.entries), inner_count


def _select_extract_items(candidates: Sequence[NestedEntry], members: Optional[Sequence[str]], patterns: Optional[Sequence[str]]) -> List[NestedEntry]:
    if not members:
        return [item for item in candidates if _match_any_pattern(item.entry.name, patterns)]
    selected: Dict[Tuple[int, int], NestedEntry] = {}
    for spec in members:
        if any(ch in spec for ch in _GLOB_CHARS):
            matched = [c for c in candidates if _match_any_pattern(c.entry.name, [spec])]
            if not matched:
                raise BparError(f"No archive member matched pattern: {spec!r}")
        else:
            matched = [_resolve_target(spec, candidates)]
        for item in matched:
            selected.setdefault((item.bpm.slot_index if item.bpm else -1, item.entry.slot_index), item)
    return list(selected.values())


def extract(archive_path: PathLike, out_dir: PathLike, *, deep: bool = False, members: Optional[Sequence[str]] = None, patterns: Optional[Sequence[str]] = None, bpm_patterns: Optional[Sequence[str]] = None, exclude_bpm_patterns: Optional[Sequence[str]] = None, quiet: bool = False) -> List[Path]:
    """Extract entries from a .BP or .BPM archive into out_dir."""
    path, out_root = Path(archive_path), Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    extracted: List[Path] = []
    with open(path, "rb") as f:
        outer = parse_header(f, path.stat().st_size, label=path.name)
        candidates = _collect_candidates(f, outer, deep=deep or bool(bpm_patterns), bpm_patterns=bpm_patterns, exclude_bpm_patterns=exclude_bpm_patterns, include_non_bpm=not bool(bpm_patterns))
        for item in _select_extract_items(candidates, members, patterns):
            dest = safe_extract_path(out_root, item.entry.name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as out_f:
                _stream_copy_range(f, out_f, item.entry.abs_offset, item.entry.filesize)
            if not quiet:
                print(item.entry.name)
            extracted.append(dest)
    return extracted


def _resolve_batch(replacements: Mapping[str, Payload], candidates: Sequence[NestedEntry], allow_root_basename: bool) -> List[Tuple[NestedEntry, Payload]]:
    resolved: List[Tuple[NestedEntry, Payload]] = []
    seen: Dict[Tuple[int, int], str] = {}
    for spec, val in replacements.items():
        if not isinstance(val, (bytes, bytearray, memoryview)) and not Path(val).is_file():
            raise BparError(f"Replacement source file not found: {val} (for target {spec!r})")
        matched = _resolve_target(spec, candidates, allow_root_basename=allow_root_basename)
        key = (matched.bpm.slot_index if matched.bpm else -1, matched.entry.slot_index)
        if key in seen:
            raise BparError(f"Duplicate injection target: {spec!r} and {seen[key]!r} both resolve to {matched.qualified_name}")
        seen[key] = spec
        resolved.append((matched, val))
    return resolved


def _prepare_stream_map(stream: BinaryIO, resolved: Sequence[Tuple[NestedEntry, Payload]], use_deep: bool, inner_align: int) -> Tuple[Dict[int, Union[bytes, Path]], List[Tuple[str, int, int]], List[str]]:
    summary: List[Tuple[str, int, int]] = []
    if not use_deep:
        stream_map: Dict[int, Union[bytes, Path]] = {}
        for m, val in resolved:
            pv: Union[bytes, Path] = bytes(val) if isinstance(val, (bytes, bytearray, memoryview)) else Path(val)
            summary.append((m.qualified_name, m.entry.filesize, len(pv) if isinstance(pv, bytes) else pv.stat().st_size))
            stream_map[m.entry.slot_index] = pv
        return stream_map, summary, []

    by_bpm: Dict[int, Tuple[BPEntry, Dict[int, bytes]]] = {}
    for m, val in resolved:
        if m.bpm is None:
            raise BparError(f"Expected nested .BPM entry for {m.qualified_name}")
        payload = bytes(val) if isinstance(val, (bytes, bytearray, memoryview)) else Path(val).read_bytes()
        summary.append((m.qualified_name, m.entry.filesize, len(payload)))
        by_bpm.setdefault(m.bpm.slot_index, (m.bpm, {}))[1][m.entry.slot_index] = payload

    stream_map, repacked_bpms = {}, []
    for bpm_slot, (bpm, inner_map) in by_bpm.items():
        stream.seek(bpm.abs_offset)
        bpm_raw = stream.read(bpm.filesize)
        if len(bpm_raw) != bpm.filesize:
            raise BparError(f"Short read while loading {bpm.name}")
        new_bpm, repacked = patch_archive_bytes(bpm_raw, inner_map, align=inner_align, label=bpm.name)
        if repacked:
            repacked_bpms.append(bpm.name)
        stream_map[bpm_slot] = new_bpm
    return stream_map, summary, repacked_bpms


def inject(archive_path: PathLike, replacements: Mapping[str, Payload], *, deep: Optional[bool] = None, inner_align: int = INNER_ALIGN, outer_align: int = OUTER_ALIGN, output_path: Optional[PathLike] = None, allow_root_basename: bool = False) -> InjectResult:
    """Inject one or many files into a .BP or .BPM archive in a single pass."""
    src_path = Path(archive_path)
    dst_path = Path(output_path) if output_path is not None else src_path
    old_size = src_path.stat().st_size
    if not replacements:
        return InjectResult(src_path, dst_path, (), (), False, old_size, old_size)

    tmp_path: Optional[Path] = None
    try:
        with open(src_path, "rb") as f:
            outer = parse_header(f, old_size, label=src_path.name)
            nested = is_nested_archive(outer)
            use_deep = _decide_deep(nested, list(replacements.keys()), deep)
            resolved = _resolve_batch(replacements, _collect_candidates(f, outer, deep=use_deep), allow_root_basename)
            stream_map, summary, repacked_bpms = _prepare_stream_map(f, resolved, use_deep, inner_align)
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_fd, tmp_name = tempfile.mkstemp(prefix=".bpar_tmp_", dir=str(dst_path.parent))
            tmp_path = Path(tmp_name)
            with os.fdopen(tmp_fd, "wb") as dst_f:
                repacked_outer, new_size = _stream_patch_archive(f, dst_f, outer, stream_map, outer_align if (use_deep or nested) else inner_align)
        # Source file handle is closed before os.replace (required on Windows).
        os.replace(tmp_path, dst_path)
    except BaseException:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
        raise
    return InjectResult(src_path, dst_path, tuple(summary), tuple(repacked_bpms), repacked_outer, old_size, new_size)


def collect_dir_files(src_dir: PathLike, globs: Optional[Sequence[str]] = None) -> Dict[str, Path]:
    """Recursively collect files from src_dir mapped to normalized archive paths."""
    root = Path(src_dir)
    if not root.is_dir():
        raise BparError(f"Source directory not found: {root}")
    mapping = {
        "\\".join(p.relative_to(root).parts): p
        for p in sorted(root.rglob("*"))
        if p.is_file() and (not globs or _match_any_pattern("\\".join(p.relative_to(root).parts), globs))
    }
    if not mapping:
        raise BparError(f"No files found in {root}" + (f" matching {', '.join(globs)}" if globs else ""))
    return mapping


def _parse_cli_sources(args: argparse.Namespace) -> List[Tuple[str, Path]]:
    pairs: List[Tuple[str, Path]] = []
    for d in args.from_dir or ():
        pairs.extend(collect_dir_files(d, globs=args.glob).items())
    for spec in args.map or ():
        src_str, sep, dst_str = spec.rpartition("=")
        if not sep or not src_str or not dst_str:
            raise BparError(f"Invalid --map value {spec!r}; expected SRC=ARCHIVE_PATH")
        pairs.append((dst_str, _resolve_local_path(src_str)))
    for raw_file in args.files or ():
        pairs.append((normalize_archive_path(raw_file), _resolve_local_path(raw_file)))
    return pairs


def _collect_cli_inject_map(args: argparse.Namespace) -> Dict[str, Path]:
    pairs = _parse_cli_sources(args)
    if not pairs:
        raise BparError("Nothing to inject: pass FILES, --map SRC=ARCHIVE_PATH, or --from-dir DIR")
    mapping: Dict[str, Path] = {}
    seen: Dict[str, str] = {}
    for key, src_path in pairs:
        norm = key.replace("/", "\\").upper()
        if norm in seen:
            raise BparError(f"Duplicate target path: {key!r} conflicts with {seen[norm]!r}")
        seen[norm], mapping[key] = key, src_path
    return mapping


def _cmd_list(args: argparse.Namespace) -> int:
    for item in list_entries(args.archive, deep=args.deep, bpm_patterns=args.bpm, exclude_bpm_patterns=args.exclude_bpm, patterns=args.pattern):
        print(item.qualified_name if args.deep else item.entry.name)
    return 0


def _cmd_extract(args: argparse.Namespace) -> int:
    extracted = extract(args.archive, args.out, deep=args.deep, members=args.members or None, patterns=args.pattern, bpm_patterns=args.bpm, exclude_bpm_patterns=args.exclude_bpm, quiet=args.quiet)
    if not args.quiet:
        print(f"Extracted {len(extracted)} file(s) to {args.out}", file=sys.stderr)
    return 0


def _cmd_inject(args: argparse.Namespace) -> int:
    deep: Optional[bool] = True if args.deep else (False if args.flat else None)
    result = inject(args.archive, _collect_cli_inject_map(args), deep=deep, output_path=args.out, allow_root_basename=bool(args.files) and not args.map and not args.from_dir)
    if not args.quiet:
        for qname, old_sz, new_sz in result.replaced:
            diff = f" ({new_sz - old_sz:+d} bytes)" if new_sz != old_sz else ""
            print(f"Injected {qname}: {old_sz} -> {new_sz}{diff}")
        if result.repacked_bpms:
            print(f"Repacked {len(result.repacked_bpms)} BPM(s): {', '.join(result.repacked_bpms)}")
        if result.repacked_outer:
            print(f"Repacked outer archive: {result.old_archive_size} -> {result.new_archive_size} bytes")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    outer_n, inner_n = verify_archive(args.archive, deep=not args.flat)
    print(f"OK: {outer_n} outer entries, {inner_n} inner entries" if inner_n else f"OK: {outer_n} entries")
    return 0


def _add_filter_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("-r", "-d", "--recursive", "--deep", dest="deep", action="store_true", help="Recurse into *.BPM archives")
    p.add_argument("--bpm", action="append", help="Only process matching *.BPM")
    p.add_argument("--exclude-bpm", action="append", help="Skip matching *.BPM")
    p.add_argument("-p", "--pattern", action="append", help="Filter entry names by glob")


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="bpar_tool.py", description="Tool for Doko Demo Issyo PSP .BP and .BPM archives.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List archive entries")
    p_list.add_argument("archive", help="Path to .BP or .BPM archive")
    _add_filter_args(p_list)
    p_list.set_defaults(func=_cmd_list)

    p_ext = sub.add_parser("extract", help="Extract files from an archive")
    p_ext.add_argument("archive", help="Path to .BP or .BPM archive")
    p_ext.add_argument("members", nargs="*", help="Optional exact paths or globs to extract")
    p_ext.add_argument("-o", "--out", default=".", help="Output directory")
    _add_filter_args(p_ext)
    p_ext.add_argument("-q", "--quiet", action="store_true", help="Suppress per-file output")
    p_ext.set_defaults(func=_cmd_extract)

    p_inj = sub.add_parser("inject", help="Inject one or more files in a single pass")
    p_inj.add_argument("archive", help="Path to .BP or .BPM archive")
    p_inj.add_argument("files", nargs="*", help="Replacement file path(s) matching archive path")
    p_inj.add_argument("--map", action="append", metavar="SRC=ARCHIVE_PATH", help="Map local file to archive path")
    p_inj.add_argument("--from-dir", action="append", metavar="DIR", help="Recursively inject files from DIR")
    p_inj.add_argument("--glob", action="append", metavar="PATTERN", help="Filter --from-dir files by glob")
    mode = p_inj.add_mutually_exclusive_group()
    mode.add_argument("-d", "--deep", action="store_true", help="Force deep injection into *.BPMs")
    mode.add_argument("--flat", action="store_true", help="Force top-level injection only")
    p_inj.add_argument("-o", "--out", help="Write result to a separate file")
    p_inj.add_argument("-q", "--quiet", action="store_true", help="Suppress progress output")
    p_inj.set_defaults(func=_cmd_inject)

    p_ver = sub.add_parser("verify", help="Verify archive header integrity")
    p_ver.add_argument("archive", help="Path to .BP or .BPM archive")
    p_ver.add_argument("--flat", action="store_true", help="Only verify the top-level header")
    p_ver.set_defaults(func=_cmd_verify)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except BparError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(f"Error: could not write {exc.filename} (is another program like PPSSPP using it?)", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
