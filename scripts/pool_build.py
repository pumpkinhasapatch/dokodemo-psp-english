#!/usr/bin/env python3
"""
pool_build.py - second step of a full build: Toro's long English lines.

build.sh / build.cmd (Atlas) cannot make a line longer than its Japanese original.
This script runs AFTER the normal build, on the finished  build/  folder, and redoes Toro's
script (NEKO.KSC) with the length-fixing tool (ksc_pool.py) instead of Atlas:

  1. adds the two "pool" handlers to build/PSP_GAME/SYSDIR/BOOT.BIN (and copies it to EBOOT.BIN)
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
the typed-word length (default 16, the original game has 8), --no-dic and --no-op-rewrite are
troubleshooting switches. Close PPSSPP first: Windows will not let the script replace files it has open.

It can be run again on the same build (for example after editing a patch in patches/pool/): it
notices the handlers are already in BOOT.BIN and just redoes NEKO.KSC. No need to rebuild the
textures, which is the slow part of build.sh / build.cmd.

Not covered yet: Toro lines the pool tool has to skip (they are listed when it runs) stay as the
normal build left them.
"""
import argparse
import os
import shutil
import subprocess  # nosec B404 - used only to run this project's own tools, always with an argument list (no shell)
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
    return subprocess.run(bpar_cmd() + args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)  # nosec B603 - argument list, no shell; the arguments are this tool's own paths  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit


# BOOT.BIN link addresses of "addiu $v0,$zero,8" that set the typed-word length limit
WORD_MAX_SITES = (0x1F418, 0x1F8E0, 0x200A4)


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
    # kept so old command lines still work; both layers are on by default now
    ap.add_argument("--draft", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--draft-long", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-dic", action="store_true",
                    help="troubleshooting: leave Toro's word list (NEKO.DIC) as the normal build made it (skips patches/pool/dic)")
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
    cur = open(boot_new, "rb").read()
    if all(cur[off:off + len(new)] == new for off, new, _ in ksc_pool.hook_patches()):
        print("BOOT.BIN already has the pool handlers (this build was run through pool_build.py before).")
    else:
        print("Adding the pool handlers to BOOT.BIN...")
        r = subprocess.run(py + [pool, "patch-boot", boot_new])  # nosec B603 - argument list, no shell; the arguments are this tool's own paths  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        if r.returncode != 0:
            shutil.rmtree(work)
            sys.exit("\nBOOT.BIN was not changed. It does not look like an unpatched BOOT.BIN: run the normal build again, then this script.")

    if True:
        if not 8 <= a.word_max <= 16:
            sys.exit("--word-max must be between 8 and 16 (a word is stored in 16 bytes).")
        buf = bytearray(open(boot_new, "rb").read())
        for vaddr in WORD_MAX_SITES:   # addiu $v0, $zero, <max chars>: the keyboard's length limit for typed words
            o = vaddr + 0x80
            if bytes(buf[o + 1:o + 4]) != b"\x00\x02\x24" or not 8 <= buf[o] <= 16:
                shutil.rmtree(work)
                sys.exit(f"BOOT.BIN at 0x{o:X} is not the keyboard length limit I expected; not patching.")
            buf[o] = a.word_max
        open(boot_new, "wb").write(buf)
        print(f"Typed words may be {a.word_max} characters long (the original game allows 8).")

    patches = patch_files(base=not a.no_base, base_long=not (a.no_base or a.no_base_long))

    new_ksc = os.path.join(work, "insert", "NEKO.KSC")
    print("Applying Toro's patches with the pool tool...")
    subprocess.run(py + [pool, "apply", orig_ksc, "--out", new_ksc, "--inplace"] + (["--no-op-rewrite"] if a.no_op_rewrite else []) + [  # nosec B603 - argument list, no shell; the arguments are this tool's own paths  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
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
