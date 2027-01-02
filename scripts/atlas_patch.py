#!/usr/bin/env python3
"""Pure-Python Atlas v1.12 compatible text patcher (Python 3.8+ stdlib only)."""

import argparse
import datetime
import os
import re
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Union

HEX_DIGITS = frozenset("0123456789ABCDEFabcdef")
SKIP_TABLE_PREFIXES = frozenset("!$(@[{")
_DIRECTIVE_RE = re.compile(r"^#([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)\s*$")


class AtlasError(Exception):
    """Raised on table, script, encoding, bounds, or I/O errors."""


@dataclass
class PatchResult:
    blocks_written: int = 0
    bytes_written: int = 0
    max_end_offset: int = 0
    truncations: int = 0


class Table:
    """Character-to-bytes encoding table loaded from an Atlas .tbl file."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = path
        self.tokens: Dict[str, bytes] = {}
        self.end_tokens: Dict[str, bytes] = {}
        self.newline_tokens: Dict[str, bytes] = {}
        self.max_len_for_first: Dict[str, int] = {}
        for byte_val in range(256):
            raw = bytes([byte_val])
            for tok in (f"<${byte_val:02X}>", f"<${byte_val:02x}>", f"(${byte_val:02X})", f"(${byte_val:02x})"):
                self.add_token(tok, raw)

    def add_token(self, token: str, raw: bytes) -> None:
        if not token:
            return
        self.tokens[token] = raw
        first = token[0]
        if len(token) > self.max_len_for_first.get(first, 0):
            self.max_len_for_first[first] = len(token)


def _split_lines_strict(text: str) -> List[str]:
    if not text:
        return []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def _parse_hex_bytes(hex_str: str, loc: str) -> bytes:
    if not hex_str or len(hex_str) % 2 != 0 or any(ch not in HEX_DIGITS for ch in hex_str):
        raise AtlasError(f"{loc}: invalid hex byte sequence {hex_str!r}")
    return bytes.fromhex(hex_str)


def _read_bytes(path: str, kind: str) -> bytearray:
    try:
        with open(path, "rb") as fh:
            return bytearray(fh.read())
    except OSError as exc:
        raise AtlasError(f"Cannot read {kind} file {path!r}: {exc}") from exc


def _read_utf8(path: str, kind: str) -> str:
    try:
        return bytes(_read_bytes(path, kind)).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AtlasError(f"{kind.capitalize()} file {path!r} is not valid UTF-8: {exc}") from exc


def _write_bytes(path: str, data: bytearray) -> None:
    try:
        with open(path, "wb") as fh:
            fh.write(data)
    except OSError as exc:
        raise AtlasError(f"Cannot write target file {path!r}: {exc}") from exc


def _add_special_table_entry(table: Table, first: str, rest: str, loc: str) -> None:
    if "=" in rest:
        hex_part, tok = rest.split("=", 1)
        raw = _parse_hex_bytes(hex_part, loc)
        if tok:
            (table.newline_tokens if first == "*" else table.end_tokens)[tok] = raw
            table.add_token(tok, raw)
    elif rest:
        raw = _parse_hex_bytes(rest, loc)
        if first == "*":
            table.newline_tokens["\n"] = raw


def load_table(path: Union[str, os.PathLike]) -> Table:
    """Load an Atlas .tbl file (CRLF or LF, UTF-8) into a Table."""
    path_str = os.fspath(path)
    table = Table(path=path_str)
    for lineno, line in enumerate(_split_lines_strict(_read_utf8(path_str, "table")), 1):
        if not line or line[0] in SKIP_TABLE_PREFIXES:
            continue
        loc = f"{path_str}:{lineno}"
        if line[0] in ("*", "/"):
            _add_special_table_entry(table, line[0], line[1:], loc)
        elif line[0] in HEX_DIGITS:
            if "=" not in line:
                raise AtlasError(f"{loc}: missing '=' in table entry {line!r}")
            hex_part, tok = line.split("=", 1)
            raw = _parse_hex_bytes(hex_part, loc)
            if tok:
                table.add_token(tok, raw)
    return table


def _encode_segments(text: str, table: Table, *, split_end_tokens: bool, context: str = "") -> List[bytes]:
    segments: List[bytes] = []
    out = bytearray()
    tokens, max_len_map = table.tokens, table.max_len_for_first
    end_tokens = table.end_tokens if split_end_tokens else None
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        matched_tok, matched_bytes = None, None
        for length in range(min(max_len_map.get(ch, 0), n - i), 0, -1):
            sub = text[i : i + length]
            raw = tokens.get(sub)
            if raw is not None:
                matched_tok, matched_bytes = sub, raw
                i += length
                break
        if matched_bytes is None:
            snippet = text[max(0, i - 16) : min(n, i + 24)]
            prefix = f"{context}: " if context else ""
            raise AtlasError(f"{prefix}Unmapped character {ch!r} (U+{ord(ch):04X}) at index {i} near {snippet!r}")
        out.extend(matched_bytes)
        if end_tokens and matched_tok in end_tokens:
            segments.append(bytes(out))
            out = bytearray()
    if out or not segments:
        segments.append(bytes(out))
    return segments


def encode_text(text: str, table: Table) -> bytes:
    """Encode a string into bytes using longest-match lookup against table."""
    return _encode_segments(text, table, split_end_tokens=False)[0]


def _strip_directive_comment(line: str) -> str:
    in_quotes = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes and line[i : i + 2] == "//":
            return line[:i].rstrip(" \t")
    return line.rstrip(" \t")


def _split_directive_args(arg_str: str, loc: str) -> List[str]:
    args, cur, in_quotes = [], [], False
    for ch in arg_str:
        if ch == '"':
            in_quotes = not in_quotes
            cur.append(ch)
        elif ch == "," and not in_quotes:
            args.append("".join(cur).strip(" \t"))
            cur = []
        else:
            cur.append(ch)
    if in_quotes:
        raise AtlasError(f"{loc}: unterminated string literal in directive arguments")
    tail = "".join(cur).strip(" \t")
    if tail or args:
        args.append(tail)
    return args


def _expect_args(args: Sequence[str], expected: Sequence[int], name: str, loc: str) -> None:
    if len(args) not in expected:
        want = " or ".join(str(x) for x in expected)
        raise AtlasError(f"{loc}: #{name} expects {want} argument(s), got {len(args)}")


def _parse_quoted(arg: str, loc: str) -> str:
    if len(arg) >= 2 and arg[0] == '"' and arg[-1] == '"':
        return arg[1:-1]
    raise AtlasError(f"{loc}: expected quoted string argument, got {arg!r}")


def _parse_int(arg: str, loc: str) -> int:
    s = arg.strip(" \t")
    if not s:
        raise AtlasError(f"{loc}: expected integer argument, got empty value")
    try:
        if s.startswith("$"):
            return int(s[1:], 16)
        return int(s[2:], 16) if s.startswith(("0x", "0X")) else int(s, 10)
    except ValueError as exc:
        raise AtlasError(f"{loc}: invalid integer {arg!r}") from exc


def _resolve_table_path(tbl_path: str, base_dir: Optional[Union[str, os.PathLike]], fallback_dir: Optional[Union[str, os.PathLike]]) -> str:
    if os.path.isabs(tbl_path):
        if os.path.isfile(tbl_path):
            return tbl_path
        raise AtlasError(f"Table file not found: {tbl_path!r}")
    dirs = [os.fspath(d) for d in (base_dir, os.getcwd(), fallback_dir) if d is not None]
    alt, tried = tbl_path.replace("\\", os.sep), []
    for directory in dict.fromkeys(dirs):
        for rel in dict.fromkeys((tbl_path, alt)):
            cand = os.path.join(directory, rel)
            tried.append(cand)
            if os.path.isfile(cand):
                return cand
    raise AtlasError(f"Table file {tbl_path!r} not found (searched: {', '.join(repr(c) for c in tried)})")


class _Patcher:
    def __init__(self, data: bytearray, base_dir: Optional[Union[str, os.PathLike]], fallback_dir: Optional[Union[str, os.PathLike]], script_name: str, verbose: bool) -> None:
        self.data, self.base_dir, self.fallback_dir = data, base_dir, fallback_dir
        self.script_name, self.verbose, self.result = script_name, verbose, PatchResult()
        self.tables: Dict[str, Optional[Table]] = {}
        self.table_cache: Dict[str, Table] = {}
        self.active_table: Optional[Table] = None
        self.cursor, self.max_bound, self.fixed_length, self.pad_byte = 0, None, 0, 0
        self.block_lines: List[str] = []
        self.block_start_line = 0

    def _fit_payload(self, raw: bytes, loc: str) -> bytes:
        if self.fixed_length <= 0:
            return raw
        if len(raw) < self.fixed_length:
            return raw + bytes([self.pad_byte]) * (self.fixed_length - len(raw))
        if len(raw) > self.fixed_length:
            self.result.truncations += 1
            if self.verbose:
                sys.stderr.write(f"warning: {loc}: truncating block at ${self.cursor:X} from {len(raw)} to {self.fixed_length} bytes\n")
            return raw[: self.fixed_length]
        return raw

    def flush_block(self) -> None:
        if not self.block_lines:
            return
        loc = f"{self.script_name}:{self.block_start_line}"
        if self.active_table is None:
            raise AtlasError(f"{loc}: text encountered before #ACTIVETBL")
        joined = "".join(self.block_lines)
        self.block_lines.clear()
        for raw in _encode_segments(joined, self.active_table, split_end_tokens=bool(self.active_table.end_tokens), context=loc):
            payload = self._fit_payload(raw, loc)
            end_pos = self.cursor + len(payload)
            if self.cursor < 0 or end_pos > len(self.data):
                raise AtlasError(f"{loc}: write of {len(payload)} bytes at ${self.cursor:X}..${end_pos:X} exceeds target size ({len(self.data)} bytes)")
            if self.max_bound is not None and end_pos > self.max_bound + 1:
                raise AtlasError(f"{loc}: write at ${self.cursor:X}..${end_pos:X} exceeds #JMP bound ${self.max_bound:X}")
            self.data[self.cursor : end_pos] = payload
            self.cursor = end_pos
            self.result.blocks_written += 1
            self.result.bytes_written += len(payload)
            self.result.max_end_offset = max(self.result.max_end_offset, end_pos)

    def _cmd_settargetfile(self, args: List[str], loc: str) -> None:
        _expect_args(args, (1,), "SETTARGETFILE", loc)
        _parse_quoted(args[0], loc)

    def _cmd_var(self, args: List[str], loc: str) -> None:
        _expect_args(args, (2,), "VAR", loc)
        if not args[0] or args[1].upper() != "TABLE":
            raise AtlasError(f"{loc}: invalid #VAR({', '.join(args)}) (only TABLE is supported)")
        self.tables[args[0]] = None

    def _cmd_addtbl(self, args: List[str], loc: str) -> None:
        _expect_args(args, (2,), "ADDTBL", loc)
        tbl_rel, var_name = _parse_quoted(args[0], loc), args[1]
        if var_name not in self.tables:
            raise AtlasError(f"{loc}: table variable {var_name!r} used in #ADDTBL before #VAR")
        resolved = _resolve_table_path(tbl_rel, self.base_dir, self.fallback_dir)
        real_path = os.path.realpath(resolved)
        if real_path not in self.table_cache:
            self.table_cache[real_path] = load_table(resolved)
        self.tables[var_name] = self.table_cache[real_path]

    def _cmd_activetbl(self, args: List[str], loc: str) -> None:
        _expect_args(args, (1,), "ACTIVETBL", loc)
        tbl = self.tables.get(args[0])
        if tbl is None:
            raise AtlasError(f"{loc}: table variable {args[0]!r} is unknown or not loaded via #ADDTBL")
        self.active_table = tbl

    def _cmd_jmp(self, args: List[str], loc: str) -> None:
        _expect_args(args, (1, 2), "JMP", loc)
        offset, bound = _parse_int(args[0], loc), (_parse_int(args[1], loc) if len(args) == 2 else None)
        if offset < 0 or (bound is not None and bound < offset):
            raise AtlasError(f"{loc}: invalid #JMP bounds ({offset}, {bound})")
        self.cursor, self.max_bound = offset, bound

    def _cmd_fixedlength(self, args: List[str], loc: str) -> None:
        _expect_args(args, (2,), "FIXEDLENGTH", loc)
        length_val, pad_val = _parse_int(args[0], loc), _parse_int(args[1], loc)
        if length_val < 0 or not (0 <= pad_val <= 255):
            raise AtlasError(f"{loc}: invalid #FIXEDLENGTH({length_val}, {pad_val})")
        self.fixed_length, self.pad_byte = length_val, pad_val

    def _exec_directive(self, stripped: str, lineno: int) -> None:
        loc = f"{self.script_name}:{lineno}"
        match = _DIRECTIVE_RE.match(_strip_directive_comment(stripped))
        if not match:
            raise AtlasError(f"{loc}: malformed directive {stripped!r}")
        handler = getattr(self, f"_cmd_{match.group(1).lower()}", None)
        if handler is None:
            raise AtlasError(f"{loc}: unsupported directive #{match.group(1).upper()}")
        handler(_split_directive_args(match.group(2), loc), loc)

    def run(self, script_text: str) -> PatchResult:
        for lineno, line in enumerate(_split_lines_strict(script_text), 1):
            stripped = line.lstrip(" \t")
            if not stripped or stripped.startswith("//"):
                continue
            if stripped.startswith("#"):
                self.flush_block()
                self._exec_directive(stripped, lineno)
            else:
                if not self.block_lines:
                    self.block_start_line = lineno
                self.block_lines.append(line)
        self.flush_block()
        if self.verbose:
            r = self.result
            sys.stderr.write(f"{self.script_name}: wrote {r.blocks_written} blocks ({r.bytes_written} bytes, max ${r.max_end_offset:X}, {r.truncations} truncations)\n")
        return self.result


def patch_bytes(
    data: bytearray, script_text: str, base_dir: Optional[Union[str, os.PathLike]] = None, *,
    verbose: bool = False, script_name: str = "<script>", _fallback_dir: Optional[Union[str, os.PathLike]] = None,
) -> PatchResult:
    """Apply an Atlas script string in-place to a mutable bytearray buffer."""
    if not isinstance(data, bytearray):
        raise TypeError("data must be a bytearray")
    return _Patcher(data, base_dir, _fallback_dir, script_name, verbose).run(script_text)


def apply_script(target_path: Union[str, os.PathLike], script_path: Union[str, os.PathLike], *, verbose: bool = False) -> PatchResult:
    """Apply an Atlas script file to a binary target file in-place."""
    target_str, script_str = os.fspath(target_path), os.fspath(script_path)
    data = _read_bytes(target_str, "target")
    result = patch_bytes(data, _read_utf8(script_str, "script"), verbose=verbose, script_name=script_str, _fallback_dir=os.path.dirname(os.path.abspath(script_str)))
    _write_bytes(target_str, data)
    return result


def patch_param_sfo(target_path: Union[str, os.PathLike], build_date: Optional[str] = None, title: Optional[str] = None, *, verbose: bool = False) -> PatchResult:
    """Write a 128-byte NUL-padded game title directly into PARAM.SFO at $158."""
    target_str = os.fspath(target_path)
    if title is None:
        stamp = build_date if build_date is not None else datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        title = f"Doko Demo Issyo PSP English Fan Translation (build {stamp})"
    raw, offset, fixed_length = title.encode("utf-8") + b"\x00", 0x158, 128
    data = _read_bytes(target_str, "target")
    if offset + fixed_length > len(data):
        raise AtlasError(f"PARAM.SFO write ${offset:X}..${offset + fixed_length:X} exceeds target size ({len(data)} bytes)")
    data[offset : offset + fixed_length] = raw[:fixed_length].ljust(fixed_length, b"\x00")
    _write_bytes(target_str, data)
    if verbose:
        sys.stderr.write(f"{target_str}: wrote PARAM.SFO title at ${offset:X} ({fixed_length} bytes)\n")
    return PatchResult(1, fixed_length, offset + fixed_length, int(len(raw) > fixed_length))


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="atlas_patch.py", description="Pure-Python Atlas v1.12 text patcher.")
    p.add_argument("target_file", help="Binary file to patch in-place.")
    p.add_argument("script_file", nargs="?", help="Atlas script file to apply (omit with --param-sfo).")
    p.add_argument("-v", "--verbose", action="store_true", help="Print truncation warnings and summary to stderr.")
    p.add_argument("--param-sfo", action="store_true", help="Patch PARAM.SFO build title at $158 (128 bytes).")
    p.add_argument("--build-date", default=None, help="Build date string for default --param-sfo title.")
    p.add_argument("--title", default=None, help="Explicit title string to write with --param-sfo.")
    args = p.parse_args(argv)
    try:
        if args.param_sfo:
            if args.script_file is not None:
                p.error("script_file cannot be combined with --param-sfo")
            patch_param_sfo(args.target_file, build_date=args.build_date, title=args.title, verbose=args.verbose)
        else:
            if args.script_file is None:
                p.error("script_file is required unless --param-sfo is specified")
            apply_script(args.target_file, args.script_file, verbose=args.verbose)
    except AtlasError as exc:
        sys.stderr.write(f"atlas_patch: error: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
