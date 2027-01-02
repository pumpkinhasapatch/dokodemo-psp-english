#!/usr/bin/env python3
"""Pure-Python MIPS32 / armips-subset assembler for PSP binary patches.

Assembles armips `.asm` files (such as `patches/ime/boot_ime_patch.asm`)
directly into target binaries using only the Python 3.8+ standard library.
"""
from __future__ import annotations

import argparse
import ast
import operator
import os
import re
import struct
import sys
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

PathLike = Union[str, os.PathLike]


class AssemblerError(Exception):
    """Raised when assembly source contains a syntax, semantic, or range error."""

    def __init__(self, message: str, filename: str = "", line: int = 0) -> None:
        self.raw_message, self.filename, self.line = message, filename, line
        loc = f"{filename}:{line}: " if (filename and line) else (f"line {line}: " if line else (f"{filename}: " if filename else ""))
        super().__init__(loc + message)


_REG_NAMES = (
    "zero", "at", "v0", "v1", "a0", "a1", "a2", "a3", "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7",
    "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "t8", "t9", "k0", "k1", "gp", "sp", "fp", "ra",
)
REGISTERS: Dict[str, int] = {"s8": 30, "$s8": 30}
for _i, _name in enumerate(_REG_NAMES):
    REGISTERS[_name] = REGISTERS[f"${_name}"] = REGISTERS[f"r{_i}"] = REGISTERS[f"$r{_i}"] = REGISTERS[f"${_i}"] = _i

_ESCAPES = {"0": b"\x00", "n": b"\n", "r": b"\r", "t": b"\t", "\\": b"\\", '"': b'"'}
_STR_LIT_RE = re.compile(r'"(?:\\.|[^"\\])*"')
_ESC_RE = re.compile(r"\\(?:[xX](.{2})|(.))")
_STMT_TOK_RE = re.compile(r'"(?:\\.|[^"\\])*"|"|//.*|;.*|::')
_ARG_TOK_RE = re.compile(r'"(?:\\.|[^"\\])*"|[(),]')
_LABEL_RE = re.compile(r"^(@@?[A-Za-z_][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*)\s*:(.*)$")
_EQU_RE = re.compile(r"^(@@?[A-Za-z_][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*)\s+[Ee][Qq][Uu]\s+(.+)$")
_MEM_RE = re.compile(r"^(.*?)\(\s*([^()]+?)\s*\)$")
_HEX_DOLLAR_RE = re.compile(r"\$([0-9a-fA-F]+)\b")
_LOCAL_SYM_RE = re.compile(r"@@([A-Za-z_][A-Za-z0-9_]*)")
_PC_DOT_RE = re.compile(r"(?<![A-Za-z0-9_$.])\.(?![A-Za-z0-9_])")

_UNARY_OPS: Dict[type, Callable[[int], int]] = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Invert: operator.invert}
_SIMPLE_BIN_OPS: Dict[type, Callable[[int, int], int]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor,
}

# mnemonic -> (format_kind, opcode_or_funct, extra)
_INSNS: Dict[str, Tuple[str, int, int]] = {
    "nop": ("nop", 0x00, 0), "move": ("move", 0x21, 0), "jr": ("jr", 0x08, 0),
    "j": ("j", 0x02, 0), "jal": ("j", 0x03, 0), "b": ("b", 0x04, 0),
    "beq": ("br2", 0x04, 0), "bne": ("br2", 0x05, 0),
    "beqz": ("br1", 0x04, 0), "bnez": ("br1", 0x05, 0), "blez": ("br1", 0x06, 0),
    "bgtz": ("br1", 0x07, 0), "bltz": ("br1", 0x01, 0), "bgez": ("br1", 0x01, 1),
    "addi": ("si", 0x08, 0), "addiu": ("si", 0x09, 0), "slti": ("si", 0x0A, 0), "sltiu": ("si", 0x0B, 0),
    "andi": ("ui", 0x0C, 0), "ori": ("ui", 0x0D, 0), "xori": ("ui", 0x0E, 0), "lui": ("lui", 0x0F, 0),
    "lb": ("mem", 0x20, 0), "lh": ("mem", 0x21, 0), "lw": ("mem", 0x23, 0), "lbu": ("mem", 0x24, 0),
    "lhu": ("mem", 0x25, 0), "sb": ("mem", 0x28, 0), "sh": ("mem", 0x29, 0), "sw": ("mem", 0x2B, 0),
    "add": ("alu", 0x20, 0), "addu": ("alu", 0x21, 0), "sub": ("alu", 0x22, 0), "subu": ("alu", 0x23, 0),
    "and": ("alu", 0x24, 0), "or": ("alu", 0x25, 0), "xor": ("alu", 0x26, 0), "nor": ("alu", 0x27, 0),
    "slt": ("alu", 0x2A, 0), "sltu": ("alu", 0x2B, 0),
    "sll": ("sh", 0x00, 0), "srl": ("sh", 0x02, 0), "sra": ("sh", 0x03, 0),
}


def _parse_register(token: str, filename: str, line: int) -> int:
    reg = REGISTERS.get(token.strip().lower())
    if reg is None:
        raise AssemblerError(f"Unknown MIPS register: {token.strip()!r}", filename, line)
    return reg


def _parse_string_literal(raw: str, filename: str, line: int, *, escapes: bool = True) -> bytes:
    s = raw.strip()
    if not _STR_LIT_RE.fullmatch(s):
        raise AssemblerError(f"Expected double-quoted string literal, got {raw!r}", filename, line)
    inner = s[1:-1]
    if not escapes:
        return re.sub(r'\\(["\\])', r"\1", inner).encode("utf-8")
    out, pos = bytearray(), 0
    for m in _ESC_RE.finditer(inner):
        out.extend(inner[pos:m.start()].encode("utf-8"))
        hx, ch = m.group(1), m.group(2)
        if hx is not None:
            try:
                out.append(int(hx, 16))
            except ValueError as exc:
                raise AssemblerError(f"Invalid hex escape \\x{hx}", filename, line) from exc
        else:
            out.extend(_ESCAPES.get(ch, m.group(0).encode("utf-8")))
        pos = m.end()
    out.extend(inner[pos:].encode("utf-8"))
    return bytes(out)


def _split_statements(source: str, filename: str) -> List[Tuple[int, str]]:
    stmts: List[Tuple[int, str]] = []
    for line_no, raw_line in enumerate(source.splitlines(), 1):
        start, end = 0, len(raw_line)
        for m in _STMT_TOK_RE.finditer(raw_line):
            tok = m.group()
            if tok == '"':
                raise AssemblerError("Unterminated string literal", filename, line_no)
            if tok == "::":
                seg = raw_line[start:m.start()].strip()
                if seg:
                    stmts.append((line_no, seg))
                start = m.end()
            elif tok[0] != '"':
                end = m.start()
                break
        seg = raw_line[start:end].strip()
        if seg:
            stmts.append((line_no, seg))
    return stmts


def _split_args(text: str, filename: str, line: int) -> List[str]:
    s = text.strip()
    if not s:
        return []
    args, start, depth = [], 0, 0
    for m in _ARG_TOK_RE.finditer(s):
        tok = m.group()
        if tok == "(":
            depth += 1
        elif tok == ")":
            depth -= 1
            if depth < 0:
                raise AssemblerError("Unmatched ')' in arguments", filename, line)
        elif tok == "," and depth == 0:
            args.append(s[start:m.start()].strip())
            start = m.end()
    if depth != 0:
        raise AssemblerError("Unmatched '(' in arguments", filename, line)
    args.append(s[start:].strip())
    return args


def _eval_binop(op: ast.operator, left: int, right: int, filename: str, line: int) -> int:
    fn = _SIMPLE_BIN_OPS.get(type(op))
    if fn is not None:
        return fn(left, right)
    if isinstance(op, (ast.Div, ast.FloorDiv, ast.Mod)):
        if right == 0:
            raise AssemblerError("Division or modulo by zero in expression", filename, line)
        if isinstance(op, ast.Div):
            return (-1 if (left < 0) ^ (right < 0) else 1) * (abs(left) // abs(right))
        return (left // right) if isinstance(op, ast.FloorDiv) else (left % right)
    if isinstance(op, (ast.LShift, ast.RShift)):
        if right < 0:
            raise AssemblerError(f"Negative shift count: {right}", filename, line)
        return (left << right) if isinstance(op, ast.LShift) else (left >> right)
    raise AssemblerError(f"Unsupported operator in expression: {type(op).__name__}", filename, line)


def _walk_ast(node: ast.AST, pc: int, resolve: Callable[[str], int], expr: str, filename: str, line: int) -> int:
    if isinstance(node, ast.Expression):
        return _walk_ast(node.body, pc, resolve, expr, filename, line)
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name):
        return pc if node.id == "__pc__" else resolve(("@@" + node.id[9:]) if node.id.startswith("__local__") else node.id)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_walk_ast(node.operand, pc, resolve, expr, filename, line))
    if isinstance(node, ast.BinOp):
        return _eval_binop(node.op, _walk_ast(node.left, pc, resolve, expr, filename, line), _walk_ast(node.right, pc, resolve, expr, filename, line), filename, line)
    raise AssemblerError(f"Unsupported syntax in expression: {expr!r}", filename, line)


def _eval_ast_expr(expr: str, pc: int, resolve: Callable[[str], int], filename: str, line: int) -> int:
    """Safely evaluate an integer assembly expression via whitelisted AST nodes."""
    norm = _PC_DOT_RE.sub("__pc__", _LOCAL_SYM_RE.sub(r"__local__\1", _HEX_DOLLAR_RE.sub(r"0x\1", expr.strip())))
    if not norm:
        raise AssemblerError("Empty expression", filename, line)
    try:
        tree = ast.parse(norm, mode="eval")
    except SyntaxError as exc:
        raise AssemblerError(f"Invalid expression: {expr!r}", filename, line) from exc
    return _walk_ast(tree, pc, resolve, expr, filename, line)


def _check_imm16(val: int, signed_ok: bool, mn: str, filename: str, line: int) -> int:
    if not ((-32768 if signed_ok else 0) <= val <= 65535):
        raise AssemblerError(f"Immediate {val} (0x{val & 0xFFFFFFFF:X}) out of 16-bit range for {mn}", filename, line)
    return val & 0xFFFF


def _branch_rel16(target: int, pc: int, mn: str, filename: str, line: int) -> int:
    diff = target - (pc + 4)
    if diff & 3:
        raise AssemblerError(f"Misaligned branch target 0x{target:08X} from PC 0x{pc:08X} in {mn}", filename, line)
    rel = diff >> 2
    if not (-32768 <= rel <= 32767):
        raise AssemblerError(f"Branch target 0x{target:08X} out of range from PC 0x{pc:08X} in {mn}", filename, line)
    return rel & 0xFFFF


def _jump_idx26(target: int, pc: int, mn: str, filename: str, line: int) -> int:
    if target & 3:
        raise AssemblerError(f"Misaligned jump target 0x{target:08X} in {mn}", filename, line)
    if (target & 0xF0000000) != ((pc + 4) & 0xF0000000):
        raise AssemblerError(f"Jump target 0x{target:08X} crosses 256MB boundary from PC 0x{pc:08X} in {mn}", filename, line)
    return (target >> 2) & 0x03FFFFFF


def _parse_items(source: str, filename: str) -> List[Tuple[int, str, str, str]]:
    items: List[Tuple[int, str, str, str]] = []
    for line, stmt in _split_statements(source, filename):
        cur = stmt
        while cur:
            m = _LABEL_RE.match(cur)
            if not m:
                break
            items.append((line, "label", m.group(1), ""))
            cur = m.group(2).strip()
        if not cur:
            continue
        m_equ = _EQU_RE.match(cur)
        if m_equ:
            items.append((line, "equ", m_equ.group(1), m_equ.group(2).strip()))
            continue
        head, *tail = cur.split(None, 1)
        head_l = head.lower()
        items.append((line, "directive" if head_l.startswith(".") else "insn", head_l, tail[0].strip() if tail else ""))
    return items


class _Assembler:
    def __init__(self, source: str, filename: str, base_dir: str, verbose: bool = False) -> None:
        self.filename, self.base_dir, self.verbose = filename, base_dir, verbose
        self.items = _parse_items(source, filename)
        self.global_labels: Dict[str, int] = {}
        self.local_labels: Dict[Tuple[int, str], int] = {}
        self.outputs: List[str] = []
        self._reset_pass_state()

    def _reset_pass_state(self) -> None:
        self.global_equs: Dict[str, int] = {}
        self.local_equs: Dict[Tuple[int, str], int] = {}
        self.scope_id = self.headersize = self.file_offset = self.pc = 0
        self.file_open, self.dst_path, self.buffer = False, "", bytearray()
        self.area_stack: List[Tuple[int, int, Optional[int], int]] = []

    def _resolve_path(self, rel_path: str) -> str:
        norm = rel_path.replace("\\", os.sep)
        return norm if os.path.isabs(norm) else os.path.join(self.base_dir, norm)

    def _resolve_symbol(self, name: str) -> int:
        key = name.lower()
        tables, lookup = ((self.local_equs, self.local_labels), (self.scope_id, key)) if key.startswith("@@") else ((self.global_equs, self.global_labels), key)
        for tbl in tables:
            if lookup in tbl:
                return tbl[lookup]
        raise KeyError(name)

    def _eval(self, expr: str, line: int) -> int:
        try:
            return _eval_ast_expr(expr, self.pc, self._resolve_symbol, self.filename, line)
        except KeyError as exc:
            raise AssemblerError(f"Undefined symbol: {exc.args[0]!r}", self.filename, line) from exc

    def _require_open(self, line: int, what: str) -> None:
        if not self.file_open:
            raise AssemblerError(f"{what} requires an open file (.open)", self.filename, line)

    def _emit(self, data: bytes, pass_num: int, line: int) -> None:
        self._require_open(line, "Emitting data")
        if self.file_offset < 0:
            raise AssemblerError(f"Negative file offset 0x{self.file_offset:X}", self.filename, line)
        n = len(data)
        if pass_num == 2 and n:
            end = self.file_offset + n
            if end > len(self.buffer):
                self.buffer.extend(b"\x00" * (end - len(self.buffer)))
            self.buffer[self.file_offset:end] = data
        self.file_offset += n
        self.pc += n

    def assemble(self) -> List[str]:
        for pass_num in (1, 2):
            self._run_pass(pass_num)
        return list(self.outputs)

    def _run_pass(self, pass_num: int) -> None:
        self._reset_pass_state()
        for line, kind, name, rest in self.items:
            if kind == "label":
                self._handle_label(name, pass_num, line)
            elif kind == "equ":
                self._handle_equ(name, rest, pass_num, line)
            elif kind == "directive":
                self._handle_directive(name, rest, pass_num, line)
            else:
                self._handle_insn(name, rest, pass_num, line)
        if self.area_stack:
            raise AssemblerError(f"Unclosed .area started at line {self.area_stack[-1][3]}", self.filename, self.area_stack[-1][3])
        if self.file_open:
            raise AssemblerError("Output file was opened with .open but never closed with .close", self.filename)

    def _handle_label(self, name: str, pass_num: int, line: int) -> None:
        key = name.lower()
        is_local = key.startswith("@@")
        if not is_local:
            self.scope_id += 1
        if pass_num != 1:
            return
        tbl, k = (self.local_labels, (self.scope_id, key)) if is_local else (self.global_labels, key)
        if k in tbl:
            raise AssemblerError(f"Duplicate label {name!r}", self.filename, line)
        tbl[k] = self.pc

    def _handle_equ(self, name: str, rest: str, pass_num: int, line: int) -> None:
        try:
            val = _eval_ast_expr(rest, self.pc, self._resolve_symbol, self.filename, line)
        except KeyError as exc:
            if pass_num == 2:
                raise AssemblerError(f"Undefined symbol: {exc.args[0]!r}", self.filename, line) from exc
            return
        key = name.lower()
        if key.startswith("@@"):
            self.local_equs[(self.scope_id, key)] = val
        else:
            self.global_equs[key] = val

    def _dir_psp(self, _name: str, args: List[str], _p: int, line: int) -> None:
        if args:
            raise AssemblerError(".psp takes no arguments", self.filename, line)

    def _dir_open(self, _name: str, args: List[str], pass_num: int, line: int) -> None:
        if self.file_open or len(args) not in (2, 3):
            raise AssemblerError(".open expects 2 or 3 arguments and no currently open file", self.filename, line)
        src_raw = _parse_string_literal(args[0], self.filename, line, escapes=False).decode("utf-8")
        dst_raw = src_raw if len(args) == 2 else _parse_string_literal(args[1], self.filename, line, escapes=False).decode("utf-8")
        hdr, src_path, dst_path = self._eval(args[-1], line), self._resolve_path(src_raw), self._resolve_path(dst_raw)
        if pass_num == 2:
            try:
                with open(src_path, "rb") as f:
                    self.buffer = bytearray(f.read())
            except OSError as exc:
                raise AssemblerError(f"Failed to open input file {src_path!r}: {exc}", self.filename, line) from exc
            if self.verbose:
                print(f"[armips_patch] .open {src_path!r} -> {dst_path!r} (headersize={hdr})")
        elif not os.path.isfile(src_path):
            raise AssemblerError(f"Input file not found: {src_path!r}", self.filename, line)
        self.file_open, self.dst_path, self.headersize, self.file_offset, self.pc = True, dst_path, hdr, 0, hdr
        self.scope_id += 1

    def _dir_close(self, _name: str, args: List[str], pass_num: int, line: int) -> None:
        if not self.file_open or args or self.area_stack:
            raise AssemblerError(".close invalid (unopened file, unexpected args, or unclosed .area)", self.filename, line)
        if pass_num == 2:
            if os.path.dirname(self.dst_path):
                os.makedirs(os.path.dirname(self.dst_path), exist_ok=True)
            try:
                with open(self.dst_path, "wb") as f:
                    f.write(self.buffer)
            except OSError as exc:
                raise AssemblerError(f"Failed to write output file {self.dst_path!r}: {exc}", self.filename, line) from exc
            self.outputs.append(self.dst_path)
            if self.verbose:
                print(f"[armips_patch] .close -> wrote {len(self.buffer)} bytes to {self.dst_path!r}")
        self.file_open, self.buffer = False, bytearray()
        self.scope_id += 1

    def _dir_org(self, name: str, args: List[str], _p: int, line: int) -> None:
        self._require_open(line, name)
        if len(args) != 1:
            raise AssemblerError(f"{name} expects 1 argument", self.filename, line)
        val = self._eval(args[0], line)
        new_off = (val - self.headersize) if name == ".org" else val
        if new_off < 0:
            raise AssemblerError(f"{name} produces negative file offset {new_off}", self.filename, line)
        self.file_offset, self.pc = new_off, new_off + self.headersize
        self.scope_id += 1

    def _dir_area(self, _name: str, args: List[str], _p: int, line: int) -> None:
        self._require_open(line, ".area")
        if len(args) not in (1, 2):
            raise AssemblerError(".area expects 1 or 2 arguments", self.filename, line)
        max_size = self._eval(args[0], line)
        if max_size < 0:
            raise AssemblerError(f".area size cannot be negative: {max_size}", self.filename, line)
        self.area_stack.append((self.file_offset, max_size, (self._eval(args[1], line) & 0xFF) if len(args) == 2 else None, line))

    def _dir_endarea(self, _name: str, args: List[str], pass_num: int, line: int) -> None:
        self._require_open(line, ".endarea")
        if args or not self.area_stack:
            raise AssemblerError(".endarea without matching .area or unexpected arguments", self.filename, line)
        start_off, max_size, fill_val, _ = self.area_stack.pop()
        used = self.file_offset - start_off
        if used < 0 or used > max_size:
            raise AssemblerError(f".area overflow: emitted {used} bytes, max {max_size} bytes", self.filename, line)
        if fill_val is not None and used < max_size:
            self._emit(bytes([fill_val]) * (max_size - used), pass_num, line)

    def _dir_align(self, _name: str, args: List[str], pass_num: int, line: int) -> None:
        self._require_open(line, ".align")
        if len(args) > 2:
            raise AssemblerError(".align expects 0, 1, or 2 arguments", self.filename, line)
        align = self._eval(args[0], line) if args else 4
        if align <= 0 or (align & (align - 1)) != 0:
            raise AssemblerError(f".align must be a positive power of two, got {align}", self.filename, line)
        pad = (-self.pc) % align
        if pad:
            self._emit(bytes([(self._eval(args[1], line) & 0xFF) if len(args) == 2 else 0]) * pad, pass_num, line)

    def _dir_fill(self, _name: str, args: List[str], pass_num: int, line: int) -> None:
        self._require_open(line, ".fill")
        if len(args) not in (1, 2):
            raise AssemblerError(".fill expects 1 or 2 arguments", self.filename, line)
        count = self._eval(args[0], line)
        if count < 0:
            raise AssemblerError(f".fill count cannot be negative: {count}", self.filename, line)
        if count:
            self._emit(bytes([(self._eval(args[1], line) & 0xFF) if len(args) == 2 else 0]) * count, pass_num, line)

    def _dir_bytes(self, name: str, args: List[str], pass_num: int, line: int) -> None:
        self._require_open(line, name)
        if not args:
            raise AssemblerError(f"{name} expects at least 1 argument", self.filename, line)
        out = bytearray()
        for arg in args:
            if _STR_LIT_RE.fullmatch(arg.strip()):
                out.extend(_parse_string_literal(arg, self.filename, line, escapes=True))
            else:
                out.append(0 if pass_num == 1 else (self._eval(arg, line) & 0xFF))
        if name == ".asciiz":
            out.append(0)
        self._emit(bytes(out), pass_num, line)

    def _dir_words(self, name: str, args: List[str], pass_num: int, line: int) -> None:
        self._require_open(line, name)
        if not args:
            raise AssemblerError(f"{name} expects at least 1 argument", self.filename, line)
        vals = [0 if pass_num == 1 else (self._eval(a, line) & 0xFFFFFFFF) for a in args]
        self._emit(struct.pack(f"<{len(vals)}I", *vals), pass_num, line)

    _DIRECTIVES = {
        ".psp": _dir_psp, ".open": _dir_open, ".close": _dir_close, ".org": _dir_org, ".orga": _dir_org,
        ".area": _dir_area, ".endarea": _dir_endarea, ".align": _dir_align, ".fill": _dir_fill,
        ".ascii": _dir_bytes, ".asciiz": _dir_bytes, ".db": _dir_bytes, ".dw": _dir_words, ".word": _dir_words,
    }

    def _handle_directive(self, name: str, rest: str, pass_num: int, line: int) -> None:
        handler = self._DIRECTIVES.get(name)
        if handler is None:
            raise AssemblerError(f"Unsupported directive: {name!r}", self.filename, line)
        handler(self, name, _split_args(rest, self.filename, line), pass_num, line)

    def _enc_mem(self, mn: str, op: int, _ex: int, args: List[str], line: int) -> int:
        rt = _parse_register(args[0], self.filename, line)
        m = _MEM_RE.match(args[1].strip())
        if not m:
            raise AssemblerError(f"Invalid memory operand {args[1]!r}", self.filename, line)
        off = self._eval(m.group(1), line) if m.group(1).strip() else 0
        rs = _parse_register(m.group(2), self.filename, line)
        return (op << 26) | (rs << 21) | (rt << 16) | _check_imm16(off, True, mn, self.filename, line)

    def _enc_shift(self, mn: str, op: int, _ex: int, args: List[str], line: int) -> int:
        rd, rt, sa = _parse_register(args[0], self.filename, line), _parse_register(args[1], self.filename, line), self._eval(args[2], line)
        if not (0 <= sa <= 31):
            raise AssemblerError(f"Shift amount {sa} out of range [0, 31] for {mn}", self.filename, line)
        return (rt << 16) | (rd << 11) | (sa << 6) | op

    _ENC: Dict[str, Tuple[int, Callable[..., int]]] = {
        "nop":  (0, lambda s, mn, op, ex, a, ln: 0),
        "move": (2, lambda s, mn, op, ex, a, ln: (_parse_register(a[1], s.filename, ln) << 21) | (_parse_register(a[0], s.filename, ln) << 11) | op),
        "jr":   (1, lambda s, mn, op, ex, a, ln: (_parse_register(a[0], s.filename, ln) << 21) | op),
        "j":    (1, lambda s, mn, op, ex, a, ln: (op << 26) | _jump_idx26(s._eval(a[0], ln), s.pc, mn, s.filename, ln)),
        "b":    (1, lambda s, mn, op, ex, a, ln: (op << 26) | _branch_rel16(s._eval(a[0], ln), s.pc, mn, s.filename, ln)),
        "br2":  (3, lambda s, mn, op, ex, a, ln: (op << 26) | (_parse_register(a[0], s.filename, ln) << 21) | (_parse_register(a[1], s.filename, ln) << 16) | _branch_rel16(s._eval(a[2], ln), s.pc, mn, s.filename, ln)),
        "br1":  (2, lambda s, mn, op, ex, a, ln: (op << 26) | (_parse_register(a[0], s.filename, ln) << 21) | (ex << 16) | _branch_rel16(s._eval(a[1], ln), s.pc, mn, s.filename, ln)),
        "si":   (3, lambda s, mn, op, ex, a, ln: (op << 26) | (_parse_register(a[1], s.filename, ln) << 21) | (_parse_register(a[0], s.filename, ln) << 16) | _check_imm16(s._eval(a[2], ln), True, mn, s.filename, ln)),
        "ui":   (3, lambda s, mn, op, ex, a, ln: (op << 26) | (_parse_register(a[1], s.filename, ln) << 21) | (_parse_register(a[0], s.filename, ln) << 16) | _check_imm16(s._eval(a[2], ln), False, mn, s.filename, ln)),
        "lui":  (2, lambda s, mn, op, ex, a, ln: (op << 26) | (_parse_register(a[0], s.filename, ln) << 16) | _check_imm16(s._eval(a[1], ln), False, mn, s.filename, ln)),
        "mem":  (2, _enc_mem),
        "alu":  (3, lambda s, mn, op, ex, a, ln: (_parse_register(a[1], s.filename, ln) << 21) | (_parse_register(a[2], s.filename, ln) << 16) | (_parse_register(a[0], s.filename, ln) << 11) | op),
        "sh":   (3, _enc_shift),
    }

    def _handle_insn(self, mn: str, rest: str, pass_num: int, line: int) -> None:
        self._require_open(line, f"Instruction '{mn}'")
        if self.pc & 3:
            raise AssemblerError(f"MIPS instruction '{mn}' at unaligned PC 0x{self.pc:08X}", self.filename, line)
        spec = _INSNS.get(mn)
        if spec is None:
            raise AssemblerError(f"Unsupported MIPS instruction: {mn!r}", self.filename, line)
        if pass_num == 1:
            self._emit(b"\x00\x00\x00\x00", pass_num, line)
            return
        args = _split_args(rest, self.filename, line)
        arity, fn = self._ENC[spec[0]]
        if len(args) != arity:
            raise AssemblerError(f"{mn} expects {arity} operand(s), got {len(args)}", self.filename, line)
        self._emit(struct.pack("<I", fn(self, mn, spec[1], spec[2], args, line) & 0xFFFFFFFF), pass_num, line)


def assemble_text(source: str, base_dir: Optional[PathLike] = None, filename: str = "<memory>", verbose: bool = False) -> List[str]:
    """Assemble armips source text, resolving `.open` paths against `base_dir`."""
    return _Assembler(source, filename=filename, base_dir=os.getcwd() if base_dir is None else os.fspath(base_dir), verbose=verbose).assemble()


def assemble_file(asm_path: PathLike, base_dir: Optional[PathLike] = None, verbose: bool = False) -> List[str]:
    """Assemble an armips `.asm` file, resolving `.open` paths against `base_dir`."""
    path_str = os.fspath(asm_path)
    try:
        with open(path_str, "r", encoding="utf-8-sig") as f:
            source = f.read()
    except OSError as exc:
        raise AssemblerError(f"Failed to read assembly file {path_str!r}: {exc}") from exc
    return assemble_text(source, base_dir=base_dir, filename=path_str, verbose=verbose)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Pure-Python MIPS32/armips-subset assembler.")
    ap.add_argument("asm_file", help="Path to the armips .asm script to assemble.")
    ap.add_argument("--base-dir", default=None, help="Base directory for relative .open paths (default: CWD).")
    ap.add_argument("-v", "--verbose", action="store_true", help="Print opened/written file details.")
    ns = ap.parse_args(argv)
    try:
        assemble_file(ns.asm_file, base_dir=ns.base_dir, verbose=ns.verbose)
    except AssemblerError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
