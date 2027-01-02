#!/usr/bin/env python3
"""
make_pool_test.py - build a small TEST version of Doko Demo Issyo PSP that exercises the
"pool" hook (messages longer than the Japanese original). Not a translation.

You need: Python 3 and YOUR OWN Japanese ISO (MD5 a7d8ff8050ac0d1fd6b0d5970eecbd8d).

    python scripts/make_pool_test.py "Doko Demo Issho (Japan).iso"

It makes a folder  ddi_test_build  (about 420 MB). Open that folder in PPSSPP
(File > Load, or drag the folder onto PPSSPP). Nothing is written to your ISO.

What changes versus the original game:
  * BOOT.BIN gets the two new handlers; EBOOT.BIN is replaced with it (so the game loads it).
  * The first diary entry body is replaced with a long English text ("POOL TEST 7").
  * Six of Toro's chat lines are replaced with long English test lines that start with
    "POOL TEST n:". Each is several times longer than the Japanese line it replaces.
    With --with-real, the real translated lines that overflow their slots (including diary
    entries) are pooled as well.
  * Everything else is the original Japanese game.
"""
import argparse
import os
import shutil
import struct
import run_tool
import sys

HERE = os.path.dirname(os.path.abspath(__file__))   # scripts/
ROOT = os.path.dirname(HERE)                          # repository root
ISO_MD5 = "a7d8ff8050ac0d1fd6b0d5970eecbd8d"
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import iso_extract  # noqa: E402


# ------------------------------------------------------------ bpar
def bpar_cmd():
    d = os.path.join(ROOT, "tools", "bpar")
    cosmo, native = os.path.join(d, "bpar_cosmo.com"), os.path.join(d, "bpar")
    if os.name == "nt":
        return [cosmo]
    if os.access(native, os.X_OK):
        return [native]
    return ["sh", cosmo]


def bpar(args, cwd=None):
    r = run_tool.run(bpar_cmd() + args, cwd=cwd, stdout=run_tool.PIPE, stderr=run_tool.STDOUT)
    return r


def set_sfo_title(path, title):
    """Rename the game in PARAM.SFO so the patched build is recognisable in PPSSPP's game list."""
    d = bytearray(open(path, "rb").read())
    if d[:4] != b"\0PSF":
        return False
    key_off, data_off, count = struct.unpack_from("<III", d, 8)
    for i in range(count):
        k, fmt, ln, mx, doff = struct.unpack_from("<HHIII", d, 20 + 16 * i)
        name = d[key_off + k:d.index(b"\0", key_off + k)].decode("ascii")
        if name == "TITLE":
            raw = title.encode("ascii")[:mx - 1]
            d[data_off + doff:data_off + doff + mx] = raw + b"\0" * (mx - len(raw))
            struct.pack_into("<I", d, 20 + 16 * i + 4, len(raw) + 1)
            open(path, "wb").write(d)
            return True
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("iso")
    ap.add_argument("--out", default="ddi_test_build")
    ap.add_argument("--with-real", action="store_true", help="also apply the real Toro patches from patches/ (long entries are pooled, the rest are written in place)")
    ap.add_argument("--real-only", action="store_true", help="with --with-real: leave out the POOL TEST lines, so only the real translation is applied")
    ap.add_argument("--keep-work", action="store_true")
    a = ap.parse_args()

    out = os.path.abspath(a.out)
    if os.path.exists(out) and os.listdir(out):
        sys.exit(f"{out} already exists and is not empty. Delete it or pass --out NEWNAME.")

    print("Checking the ISO (MD5)...")
    actual_md5 = iso_extract.md5_file(a.iso)
    if actual_md5 != ISO_MD5:
        sys.exit(f"Wrong ISO: MD5 is {actual_md5}, expected {ISO_MD5} (the Redump Japanese PSP version).")

    print("Extracting the game into", out)
    with iso_extract.Iso9660(a.iso) as iso:
        for entry in iso.walk():
            if entry.path.startswith("PSP_GAME/"):
                iso.extract_entry(entry, os.path.join(out, *entry.path.split("/")))

    sysdir = os.path.join(out, "PSP_GAME", "SYSDIR")
    boot, eboot = os.path.join(sysdir, "BOOT.BIN"), os.path.join(sysdir, "EBOOT.BIN")
    databp = os.path.join(out, "PSP_GAME", "USRDIR", "data", "DATA.BP")

    py = [sys.executable, "-I"]
    print("Patching BOOT.BIN...")
    run_tool.run(py + [os.path.join(HERE, "ksc_pool.py"), "patch-boot", boot], check=True)
    shutil.copyfile(boot, eboot)
    sfo = os.path.join(out, "PSP_GAME", "PARAM.SFO")
    if set_sfo_title(sfo, "DDI POOL TEST"):
        print("Game title set to 'DDI POOL TEST' (so you can tell this build from the original).")

    work = os.path.join(out, "_work")
    os.makedirs(work)
    print("Reading Toro's script (NEKO.KSC) out of DATA.BP (about a minute)...")
    bpar(["-x", databp], cwd=work)
    if not os.path.exists(os.path.join(work, "KSNEKO.BPM")):
        sys.exit("bpar could not extract KSNEKO.BPM. Is tools/bpar/bpar_cosmo.com runnable here?")
    ks = os.path.join(work, "ks")
    os.makedirs(ks)
    bpar(["-x", os.path.join(work, "KSNEKO.BPM")], cwd=ks)
    orig_ksc = os.path.join(ks, "NEKO.KSC")
    if not os.path.exists(orig_ksc):
        sys.exit("bpar could not extract NEKO.KSC")
    ins = os.path.join(work, "insert")
    os.makedirs(ins)
    new_ksc = os.path.join(ins, "NEKO.KSC")

    patches = [] if (a.with_real and a.real_only) else [os.path.join(HERE, "pool_test_patch.txt")]
    if a.with_real:
        patches += [os.path.join(ROOT, "patches", n) for n in ("toro_messages.txt", "toro_excel.txt", "toro_diary.txt")]
        # Long-line translations: kept in patches/pool/ so build.sh/build.cmd (Atlas) never apply them
        pool_dir = os.path.join(ROOT, "patches", "pool")
        if os.path.isdir(pool_dir):
            patches += sorted(os.path.join(pool_dir, n) for n in os.listdir(pool_dir) if n.endswith(".txt"))
    print("Moving the test lines into the pool...")
    run_tool.run(py + [os.path.join(HERE, "ksc_pool.py"), "apply", "--hooks", orig_ksc, "--out", new_ksc,
                         "--residual-dir", os.path.join(work, "resid")]
                        + (["--inplace"] if a.with_real else []) + patches, check=True)

    print("Writing the new NEKO.KSC back into DATA.BP...")
    # bpar only strips ONE leading path component and silently injects nothing otherwise,
    # so it must be run from the folder that contains "insert/NEKO.KSC".
    before = os.path.getsize(databp)
    r = bpar(["id", databp, "insert/NEKO.KSC"], cwd=work)
    log = r.stdout.decode("latin1")
    grew = os.path.getsize(databp) - before
    if r.returncode != 0 or grew != os.path.getsize(new_ksc) - os.path.getsize(orig_ksc):
        sys.exit("bpar did not insert NEKO.KSC correctly (DATA.BP grew by %d bytes).\n%s" % (grew, log[-1500:]))

    print("Checking that the new NEKO.KSC reads back from DATA.BP...")
    chk = os.path.join(work, "check")
    os.makedirs(os.path.join(chk, "ks"))
    bpar(["-x", databp], cwd=chk)
    bpar(["-x", os.path.join(chk, "KSNEKO.BPM")], cwd=os.path.join(chk, "ks"))
    back = os.path.join(chk, "ks", "NEKO.KSC")
    if not os.path.exists(back) or open(back, "rb").read() != open(new_ksc, "rb").read():
        sys.exit("DATA.BP does not contain the new NEKO.KSC after bpar ran. Do not use this build.")

    if not a.keep_work:
        shutil.rmtree(work)
    print(f"""
Done. Open this folder in PPSSPP:
  {out}

First check: in PPSSPP the game should be listed as "DDI POOL TEST". If it still says the
Japanese title, you opened the original game, not this folder.
""")
    if a.with_real and a.real_only:
        print("""This build has Toro's real translation only (no POOL TEST lines): speech bubbles, the diary,
items and words in NEKO.KSC. Everything else, and the other characters, is still Japanese.
Check the diary (Notebook > Enikki) and Toro's chat. Text that is too wide for the page wraps in
the middle of a word, and the diary page holds about eight lines.""")
    else:
        print("""What to look for: start a NEW GAME (or reach Toro's opening speech about wanting to become
human). Those speech bubbles should read "POOL TEST A/B/C/D" in long English. Toro's short chat
openers ("Um...", "You know...") and his greeting use "POOL TEST 1-6". If you see any of these,
the hook works.
Diary test (string-table pointer rewrite): the FIRST diary entry (Notebook > Enikki, the one that
starts "hajimete no nikki") should read "POOL TEST 7:" followed by the long English text.""")
    print("If the game crashes, freezes or shows garbage, tell me which line and what the screen showed.")


if __name__ == "__main__":
    main()
