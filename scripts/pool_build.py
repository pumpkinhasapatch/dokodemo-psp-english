#!/usr/bin/env python3
"""
pool_build.py - last step of a full build (run by build.cmd / build.sh): Toro's long English lines.

build.sh / build.cmd (Atlas) cannot make a line longer than its Japanese original.
This script runs AFTER the normal build, on the finished  build/  folder, and redoes Toro's
script (NEKO.KSC) with the length-fixing tool (ksc_pool.py) instead of Atlas:

  1. sets the typed-word and player/pet name limits in build/PSP_GAME/SYSDIR/BOOT.BIN (and copies it to EBOOT.BIN). Long text
     needs no BOOT.BIN change: it is reached with the script's own JMP opcode (see ksc_pool.py)
  2. takes the ORIGINAL NEKO.KSC (extract/NEKO.KSC, left behind by the build)
  3. applies the machine-translated base layers (patches/pool_base, pool_base_long), then
     patches/toro_messages.txt, toro_excel.txt, toro_diary.txt and everything in patches/pool/
     (later files override earlier ones; long lines go to the pool, the rest are written in place)
  4. puts the result into build/PSP_GAME/USRDIR/data/DATA.BP, replacing what Atlas wrote
  5. redoes Toro's word list (NEKO.DIC) from the original with toro_dictionary.txt plus
     patches/pool/dic/*.txt (English names for the words that fill the [WORDn] slots)

Everything else the normal build made (menus and other textures, BOOT.BIN text, the other four
characters, Toro's word list NEKO.DIC) is left alone.

Usage (after ./build.sh game.iso or .\\build.cmd game.iso has finished successfully):

    python scripts/pool_build.py            # run from the repository root

Options: --no-base / --no-base-long leave out the machine-translated base layers, --word-max N sets
the typed-word length (default 16, the original game has 8), --name-max N sets the player and pet name
length (default 15 English letters, the original game has 4), --no-dic and --no-op-rewrite are
troubleshooting switches. Close PPSSPP first: Windows will not let the script replace files it has open.

It can be run again on the same build (for example after editing a patch in patches/pool/): it
always starts from the original NEKO.KSC, so it just redoes it. No need to rebuild the
textures, which is the slow part of build.sh / build.cmd.

Not covered yet: Toro lines the pool tool has to skip (they are listed when it runs) stay as the
normal build left them.
"""
import argparse
import os
import shutil
import run_tool
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def bpar_cmd():
    d = os.path.join(ROOT, "tools", "bpar")
    cosmo, native = os.path.join(d, "bpar_cosmo.com"), os.path.join(d, "bpar")
    if os.name == "nt":
        return [cosmo]
    if os.access(native, os.X_OK):
        return [native]
    return ["sh", cosmo]


def bpar(args, cwd):
    return run_tool.run(bpar_cmd() + args, cwd=cwd, stdout=run_tool.PIPE, stderr=run_tool.STDOUT)


# BOOT.BIN link addresses of "addiu $v0,$zero,8" that set the typed-word length limit
WORD_MAX_SITES = (0x1F418, 0x1F8E0, 0x200A4)

# The same for player and pet names ("addiu $v0,$zero,4"). See docs/NAME_LIMIT.md
NAME_MAX_SITE = 0x200B4
# The keyboard's "cut the text to N characters" function: a0 = keyboard, a1 = text, a2 = N, returns the length.
# A name has 16 bytes including the end marker, so past 7 characters a two-byte (Japanese) name would not fit.
# The new version counts bytes when a name is being typed and characters everywhere else, like the original.
CLIP_FUNC = 0x20A30
CLIP_ORIGINAL = (
    0x27BDFFE0, 0xAFB10014, 0x00C08821, 0xAFB00010, 0x00008021, 0xAFBF001C, 0xAFB20018, 0x18C0000B,
    0xAFA50000, 0x3C120001, 0x8E42E810, 0x0040F809, 0x03A02021, 0x10400006, 0x02001021, 0x26100001,
    0x0211102A, 0x1440FFF9, 0x8E42E810, 0x02001021, 0x8FA30000, 0x8FBF001C, 0x8FB20018, 0x8FB10014,
    0x8FB00010, 0xA0600000, 0x03E00008, 0x27BD0020)
# Three words of the original are adjusted by the game's loader (relocations), so the new code keeps an
# unused instruction with the same low 16 bits in those places.
CLIP_NEW = (
    0x00001021,   # 20A30        move  $v0, $zero        length so far
    0x8C890020,   # 20A34        lw    $t1, 0x20($a0)    bytes 0x21-0x23 are the keyboard's mode
    0x00094A02,   # 20A38        srl   $t1, $t1, 8
    0x39290001,   # 20A3C        xori  $t1, $t1, 1       0 = typing a name
    0x80AA0000,   # 20A40  next: lb    $t2, 0($a1)
    0x1140000F,   # 20A44        beqz  $t2, done
    0x000A5FC2,   # 20A48        srl   $t3, $t2, 31      1 = first half of a two-byte character
    0x256C0001,   # 20A4C        addiu $t4, $t3, 1       bytes in this character
    0x0009580B,   # 20A50        movn  $t3, $zero, $t1   not a name: every character counts as one
    0x3C180001,   # 20A54        lui   $t8, 1            (unused, relocated)
    0x2718E810,   # 20A58        addiu $t8, $t8, -0x17F0 (unused, relocated)
    0x01625821,   # 20A5C        addu  $t3, $t3, $v0
    0x256B0001,   # 20A60        addiu $t3, $t3, 1       length with this character
    0x00CB682A,   # 20A64        slt   $t5, $a2, $t3
    0x15A00006,   # 20A68        bnez  $t5, done         does not fit
    0x00000000,   # 20A6C        nop
    0x01601021,   # 20A70        move  $v0, $t3
    0x00AC2821,   # 20A74        addu  $a1, $a1, $t4
    0x2419E810,   # 20A78        addiu $t9, $zero, -0x17F0 (unused, relocated)
    0x1000FFF0,   # 20A7C        b     next
    0x00000000,   # 20A80        nop
    0xA0A00000,   # 20A84  done: sb    $zero, 0($a1)
    0x03E00008,   # 20A88        jr    $ra
    0x00000000,   # 20A8C        nop
    0, 0, 0, 0)


def patch_name_limit(buf, name_max):
    """Set the player/pet name limit in BOOT.BIN (a bytearray). Returns an error text, or None if it worked.
    Can be repeated: accepts both the original code and this patch. 4 puts the original code back."""
    site, func = NAME_MAX_SITE + 0x80, CLIP_FUNC + 0x80
    old, new = (struct.pack("<28I", *words) for words in (CLIP_ORIGINAL, CLIP_NEW))
    if bytes(buf[site + 1:site + 4]) != b"\x00\x02\x24" or not 4 <= buf[site] <= 15:
        return f"BOOT.BIN at 0x{site:X} is not the name length limit I expected"
    if bytes(buf[func:func + len(old)]) not in (old, new):
        return f"BOOT.BIN at 0x{func:X} is not the text length function I expected"
    buf[site] = name_max
    buf[func:func + len(old)] = old if name_max == 4 else new
    return None


def patch_files(base=True, base_long=True):
    """Toro's patch files in the order they are applied (later files override earlier ones):
    the machine-translated base layers first, then the developer's files, then patches/pool/*.txt A-Z."""
    patches = [os.path.join(ROOT, "patches", n) for n in ("toro_messages.txt", "toro_excel.txt", "toro_diary.txt")]
    pool_dir = os.path.join(ROOT, "patches", "pool")
    if os.path.isdir(pool_dir):
        patches += sorted(os.path.join(pool_dir, n) for n in os.listdir(pool_dir) if n.startswith("toro") and n.endswith(".txt"))
    layers = []   # lowest priority: first in the list, so every other patch file overrides it
    for use, sub in ((base, "pool_base"), (base_long, "pool_base_long")):
        dd = os.path.join(ROOT, "patches", sub)
        if use and os.path.isdir(dd):
            layers += sorted(os.path.join(dd, n) for n in os.listdir(dd) if n.endswith(".txt"))
    return [p for p in layers + patches if os.path.exists(p)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", default=os.path.join(ROOT, "build"), help="the build folder (default: build)")
    ap.add_argument("--extract", default=os.path.join(ROOT, "extract"), help="folder with the original NEKO.KSC")
    ap.add_argument("--no-base", action="store_true",
                    help="leave out the machine-translated base layers (patches/pool_base and pool_base_long); only the reviewed/hand-made patches are applied")
    ap.add_argument("--no-base-long", action="store_true",
                    help="leave out only patches/pool_base_long (base lines longer than the original; they make NEKO.KSC ~300 KB bigger together with the other pooled text)")
    ap.add_argument("--word-max", type=int, default=16, metavar="N",
                    help="how many characters a typed word may have (default 16; the original game allows 8). 8..16; patches BOOT.BIN")
    ap.add_argument("--name-max", type=int, default=15, metavar="N",
                    help="how long player and pet names may be (default 15): 8..15 counts bytes, one per English letter and two per Japanese character; 4 is the original game (4 characters of any kind). Patches BOOT.BIN")
    # kept so old command lines still work; both layers are on by default now
    ap.add_argument("--draft", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--draft-long", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-dic", action="store_true",
                    help="troubleshooting: leave Toro's word list (NEKO.DIC) as the normal build made it (skips patches/pool/dic)")
    ap.add_argument("--hooks", action="store_true",
                    help="old method: put two handlers into BOOT.BIN instead of using script jumps. Do not use together with the English IME patch")
    ap.add_argument("--no-op-rewrite", action="store_true",
                    help="troubleshooting: do not move strings the script pushes with opcode 0x88 (leaves some choices untranslated)")
    a = ap.parse_args()

    build = os.path.abspath(a.build)
    sysdir = os.path.join(build, "PSP_GAME", "SYSDIR")
    boot, eboot = os.path.join(sysdir, "BOOT.BIN"), os.path.join(sysdir, "EBOOT.BIN")
    databp = os.path.join(build, "PSP_GAME", "USRDIR", "data", "DATA.BP")
    orig_ksc = os.path.join(os.path.abspath(a.extract), "NEKO.KSC")
    for p, what in ((boot, "BOOT.BIN"), (databp, "DATA.BP"), (orig_ksc, "the original NEKO.KSC")):
        if not os.path.exists(p):
            sys.exit(f"Cannot find {what} at {p}. Run the normal build first (build.sh / build.cmd).")

    py = [sys.executable, "-I"]
    pool = os.path.join(HERE, "ksc_pool.py")

    # BOOT.BIN: work on a copy so a refusal leaves the build untouched
    work = os.path.join(build, "_pool_work")
    if os.path.exists(work):
        shutil.rmtree(work)
    os.makedirs(os.path.join(work, "insert"))
    boot_new = os.path.join(work, "BOOT.BIN")
    shutil.copyfile(boot, boot_new)
    sys.path.insert(0, HERE)
    import ksc_pool
    if a.hooks:
        cur = open(boot_new, "rb").read()
        if all(cur[off:off + len(new)] == new for off, new, _ in ksc_pool.hook_patches()):
            print("BOOT.BIN already has the pool handlers (this build was run through pool_build.py --hooks before).")
        else:
            print("Adding the pool handlers to BOOT.BIN (--hooks)...")
            r = run_tool.run(py + [pool, "patch-boot", boot_new])
            if r.returncode != 0:
                shutil.rmtree(work)
                sys.exit("\nBOOT.BIN was not changed. It does not look like an unpatched BOOT.BIN (the English IME patch uses the same space): run without --hooks.")

    if True:
        if not 8 <= a.word_max <= 16:
            sys.exit("--word-max must be between 8 and 16 (a word is stored in 16 bytes).")
        if a.name_max != 4 and not 8 <= a.name_max <= 15:
            sys.exit("--name-max must be between 8 and 15 (a name is stored in 16 bytes with its end marker), or 4 for the original limit.")
        buf = bytearray(open(boot_new, "rb").read())
        for vaddr in WORD_MAX_SITES:   # addiu $v0, $zero, <max chars>: the keyboard's length limit for typed words
            o = vaddr + 0x80
            if bytes(buf[o + 1:o + 4]) != b"\x00\x02\x24" or not 8 <= buf[o] <= 16:
                shutil.rmtree(work)
                sys.exit(f"BOOT.BIN at 0x{o:X} is not the keyboard length limit I expected; not patching.")
            buf[o] = a.word_max
        error = patch_name_limit(buf, a.name_max)
        if error:
            shutil.rmtree(work)
            sys.exit(error + "; not patching.")
        open(boot_new, "wb").write(buf)
        print(f"Typed words may be {a.word_max} characters long (the original game allows 8).")
        print("Player and pet names keep the original limit of 4 characters." if a.name_max == 4 else
              f"Player and pet names may be {a.name_max} English letters long (the original game allows 4).")

    patches = patch_files(base=not a.no_base, base_long=not (a.no_base or a.no_base_long))

    new_ksc = os.path.join(work, "insert", "NEKO.KSC")
    print("Applying Toro's patches with the pool tool...")
    run_tool.run(py + [pool, "apply", orig_ksc, "--out", new_ksc, "--inplace"] + (["--no-op-rewrite"] if a.no_op_rewrite else []) + (["--hooks"] if a.hooks else []) + [
                         "--residual-dir", os.path.join(work, "resid")] + patches, check=True)

    # How big is NEKO.KSC inside DATA.BP right now? (the original size on a fresh build, bigger on a rerun)
    print("Reading the current NEKO.KSC from DATA.BP...")
    pre = os.path.join(work, "pre")
    os.makedirs(os.path.join(pre, "ks"))
    bpar(["-x", databp], cwd=pre)
    bpar(["-x", os.path.join(pre, "KSNEKO.BPM")], cwd=os.path.join(pre, "ks"))
    cur_ksc = os.path.join(pre, "ks", "NEKO.KSC")
    if not os.path.exists(cur_ksc):
        sys.exit("bpar could not read NEKO.KSC out of DATA.BP.")
    cur_size = os.path.getsize(cur_ksc)
    shutil.rmtree(pre)
    # bpar can grow a file but not shrink it: on a rerun with less pool text, pad with zeros up to the current size
    new_size = os.path.getsize(new_ksc)
    if new_size < cur_size:
        with open(new_ksc, "ab") as f:
            f.write(b"\0" * (cur_size - new_size))
        print("New NEKO.KSC is %d bytes smaller than the one in DATA.BP; padded with zeros so bpar can insert it." % (cur_size - new_size))

    print("Writing NEKO.KSC into DATA.BP...")
    before = os.path.getsize(databp)
    backup = databp + ".pool_backup"
    shutil.copyfile(databp, backup)                          # a failed insert must not leave a damaged archive
    r = bpar(["id", databp, "insert/NEKO.KSC"], cwd=work)   # bpar must run next to insert/
    grew = os.path.getsize(databp) - before
    if r.returncode != 0 or grew != os.path.getsize(new_ksc) - cur_size:
        shutil.move(backup, databp)
        print("DATA.BP was restored to how it was before this run.")
        sys.exit("bpar did not insert NEKO.KSC correctly (DATA.BP grew by %d bytes, expected %d). Do not use this build.\n%s"
                 % (grew, os.path.getsize(new_ksc) - cur_size, r.stdout.decode("latin1")[-1500:]))

    os.remove(backup)
    print("Checking that it reads back...")
    chk = os.path.join(work, "check")
    os.makedirs(os.path.join(chk, "ks"))
    bpar(["-x", databp], cwd=chk)
    bpar(["-x", os.path.join(chk, "KSNEKO.BPM")], cwd=os.path.join(chk, "ks"))
    back = os.path.join(chk, "ks", "NEKO.KSC")
    if not os.path.exists(back) or open(back, "rb").read() != open(new_ksc, "rb").read():
        sys.exit("DATA.BP does not contain the new NEKO.KSC after bpar ran. Do not use this build.")

    # Toro's word list (NEKO.DIC): same size as the original, so entries are written in place.
    # Start from the original file and apply the developer's patch and ours together.
    orig_dic = os.path.join(os.path.abspath(a.extract), "NEKO.DIC")
    dic_patches = [os.path.join(ROOT, "patches", "toro_dictionary.txt")]
    dic_dir = os.path.join(ROOT, "patches", "pool", "dic")
    if os.path.isdir(dic_dir):
        dic_patches += sorted(os.path.join(dic_dir, n) for n in os.listdir(dic_dir) if n.endswith(".txt"))
    dic_patches = [p for p in dic_patches if os.path.exists(p)]
    if a.no_dic:
        print("Skipping the word list (--no-dic).")
    elif os.path.exists(orig_dic) and len(dic_patches) > 1:
        print("Applying the word list (NEKO.DIC)...")
        cp = ksc_pool._load("check_patches")
        tbl = ksc_pool.load_table(os.path.join(ROOT, "shiftjis.tbl"))
        dic = bytearray(open(orig_dic, "rb").read())
        done = 0
        for pf in dic_patches:
            for e in cp.parse(pf):
                off, n = e["offset"], e["length"]
                if off is None or n is None:
                    continue
                raw = ksc_pool.encode(e["text"], tbl)
                if len(raw) > n:
                    print(f"skip  {os.path.basename(pf)}:{e['line']} ${off:X}: {len(raw)} bytes do not fit {n}")
                    continue
                dic[off:off + n] = raw + b"\0" * (n - len(raw))
                done += 1
        # Words whose display form is too short for the English name (one kanji = 2 bytes): the display and
        # reading strings sit side by side, so write the name over both and point both pointers at it.
        merge = os.path.join(ROOT, "patches", "pool", "dic_merge.txt")
        if os.path.exists(merge):
            import struct
            for line in open(merge, encoding="utf-8"):
                line = line.strip()
                if not line or line.startswith("//"):
                    continue
                d_off, r_off, name = line.split("|", 2)
                d_off, r_off = int(d_off, 16), int(r_off, 16)
                room = dic.index(b"\0", r_off) + 1 - d_off
                raw = ksc_pool.encode(name, tbl) + b"\0"
                if len(raw) > room:
                    print(f"skip  dic_merge.txt ${d_off:X}: {len(raw)} bytes do not fit {room}")
                    continue
                dic[d_off:d_off + room] = raw + b"\0" * (room - len(raw))
                want = struct.pack("<I", 0x60000000 | r_off)
                for i in range(0, len(dic) - 3, 4):
                    if bytes(dic[i:i + 4]) == want:
                        dic[i:i + 4] = struct.pack("<I", 0x60000000 | d_off)
                done += 1
        os.makedirs(os.path.join(work, "dic", "insert"), exist_ok=True)
        new_dic = os.path.join(work, "dic", "insert", "NEKO.DIC")
        open(new_dic, "wb").write(dic)
        before = os.path.getsize(databp)
        r = bpar(["id", databp, "insert/NEKO.DIC"], cwd=os.path.join(work, "dic"))
        if r.returncode != 0 or os.path.getsize(databp) != before:
            sys.exit("bpar did not insert NEKO.DIC correctly. Do not use this build.\n" + r.stdout.decode("latin1")[-1500:])
        print(f"  {done} word-list entries written.")

    shutil.copyfile(boot_new, boot)
    shutil.copyfile(boot_new, eboot)
    shutil.rmtree(work)
    print("\nDone. build/ now has the full patch plus Toro's long lines. Open it in PPSSPP.")


if __name__ == "__main__":
    try:
        main()
    except PermissionError as e:
        sys.exit(f"\n{e}\nA file in build/ is in use by another program. Close PPSSPP (or anything else that has the game open) and run this again.")
