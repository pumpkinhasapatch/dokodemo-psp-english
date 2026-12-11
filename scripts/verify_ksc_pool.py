#!/usr/bin/env python3
"""
verify_ksc_pool.py - check ksc_pool.py's BOOT.BIN hook by emulation (needs the game files).

For every message that ksc_pool.py moved into the pool, this runs the game's own
code in a MIPS emulator twice and compares the results:
  1. the ORIGINAL opcode (0x48 / 0x8E) on the English text placed inline
  2. the HOOK opcode (0x4B / 0x4C) from the patched BOOT.BIN, reading it from the pool
It compares the message buffer and state in the script context, and the stream
position afterwards. Both must match.

Messages with [WORDn]/[VARn] codes (and opcode 0x8E) call into game state that this
bare emulator does not set up; if BOTH versions fail the same way they are counted
separately and are NOT verified. They still need a test in PPSSPP.

Usage:
    python3 scripts/verify_ksc_pool.py BOOT_patched.BIN original/NEKO.KSC new/NEKO.KSC
Needs:  pip install unicorn
"""
import importlib.util
import os
import struct
import sys

from unicorn import Uc, UcError, UC_ARCH_MIPS, UC_MODE_MIPS32, UC_MODE_LITTLE_ENDIAN
from unicorn.mips_const import UC_MIPS_REG_S2, UC_MIPS_REG_S3, UC_MIPS_REG_SP, UC_MIPS_REG_RA

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("ksc_pool", os.path.join(HERE, "ksc_pool.py"))
kp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kp)

CTX, STRUCT, STREAM, EXIT = 0x400000, 0x401000, 0x500000, 0x6B9B8
ORIGINAL_HANDLER = {0x48: 0x6E7B4, 0x8E: 0x71050}
POOL_AT = 0x2000          # where the emulated stream keeps the pool text


def make_emulator(boot):
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
    mu.mem_map(0, 0x300000)
    mu.mem_write(0, boot[0x80:0x80 + 0xE3B78])           # text + rodata segment
    mu.mem_write(0xE3B80, boot[0xE3C00:0xE3C00 + 0xF0C8])  # data segment
    mu.mem_map(CTX, 0x2000)
    mu.mem_map(STREAM, 0x200000)
    return mu


def run(mu, start, stream, pc):
    mu.mem_write(STREAM, b"\0" * 0x1FF000)
    mu.mem_write(STREAM, stream)
    mu.mem_write(CTX, b"\0" * 0x1000)
    mu.mem_write(STRUCT, struct.pack("<II", STREAM, pc))
    mu.mem_write(CTX + 0x10, struct.pack("<I", STRUCT))
    mu.reg_write(UC_MIPS_REG_S3, CTX)
    mu.reg_write(UC_MIPS_REG_S2, STRUCT)
    mu.reg_write(UC_MIPS_REG_SP, 0x401F00)
    mu.reg_write(UC_MIPS_REG_RA, 0xDEAD0000)
    try:
        mu.emu_start(start, EXIT, count=20000)
    except UcError:
        return None
    return bytes(mu.mem_read(CTX, 0x500)), struct.unpack("<I", mu.mem_read(STRUCT + 4, 4))[0]


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    boot = open(sys.argv[1], "rb").read()
    orig = open(sys.argv[2], "rb").read()
    new = open(sys.argv[3], "rb").read()
    mu = make_emulator(boot)
    like = {k: v[0] for k, v in kp.HOOKS.items()}
    slots = [i for i in range(len(orig)) if new[i] in like and orig[i] == like[new[i]]]
    ok = unverified = bad = 0
    for i in slots:
        opc = new[i]
        po = int.from_bytes(new[i + 1:i + 4], "little") + kp.KSC_STREAM_BASE
        text = new[po:po + kp.slot_len(new, po)]
        pre = b"\x91\x01\x00"
        stub = pre + bytes([opc]) + POOL_AT.to_bytes(3, "little") + b"\0\0\0\x80\x01"
        got = run(mu, kp.HOOKS[opc][1], stub + b"\0" * (POOL_AT - len(stub)) + text + b"\0", 4)
        ref = run(mu, ORIGINAL_HANDLER[like[opc]], pre + bytes([like[opc]]) + text + b"\0\x80\x01", 4)
        if ref is None and got is None:
            unverified += 1
        elif ref is None or got is None or ref[0] != got[0] or got[1] != 7:
            bad += 1
            print(f"MISMATCH at 0x{i:X}: {text[:40]!r}")
        else:
            ok += 1
    print(f"{len(slots)} hooked messages: {ok} identical to the original opcode, "
          f"{bad} different, {unverified} could not be emulated (both versions failed)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
