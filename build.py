#!/usr/bin/env python3
"""Doko Demo Issyo PSP English Translation Project - build script (Windows, Linux and macOS).

This one script replaces the separate build.cmd and build.sh logic (issue #16). It does what
those two did, in the same order:

  1. find the game ISO and check its MD5, then extract it into build/
  2. replace the XMB artwork, patch BOOT.BIN with the English IME, put its dictionaries in DATA.BP
  3. write the build date into PARAM.SFO and apply the Atlas patches to BOOT.BIN
  4. extract the original KSC/DIC files, apply every character's text patches, put them back
  5. convert the textures to GIM and put them into DATA.BP
  6. run scripts/pool_build.py (long text, 16-character typed words, extra Toro translations)

Usage:
    python build.py [path/to/game.iso] [--skip-textures] [--skip-pool] [--yes]

Without an ISO argument it uses the first matching .iso in this folder, or patches the game
files already in build/. Windows uses the bundled .exe tools. Linux and macOS run the .exe
tools (Atlas, GimConv) with Wine, and download 7-Zip, Atlas and pngquant when needed.

Programs are only started through scripts/run_tool.py (argument lists, no shell).
"""
import argparse
import datetime
import glob
import hashlib
import os
import shutil
import sys
import tarfile
import urllib.parse
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import run_tool  # noqa: E402
from pool_build import bpar_cmd  # noqa: E402

IS_WINDOWS = os.name == "nt"

# MD5 hash from an original Doko Demo Issyo PSP ISO http://redump.org/disc/39834/
EXPECTED_MD5 = "a7d8ff8050ac0d1fd6b0d5970eecbd8d"

# patch file prefix -> the internal name of that character's files (the animal in Japanese)
CHARACTERS = (("toro", "NEKO"), ("suzuki", "ROBO"), ("jun", "USAGI"), ("pierre", "INU"), ("ricky", "KAERU"))

DATA_BP = os.path.join("build", "PSP_GAME", "USRDIR", "data", "DATA.BP")
BOOT_BIN = os.path.join("build", "PSP_GAME", "SYSDIR", "BOOT.BIN")
EBOOT_BIN = os.path.join("build", "PSP_GAME", "SYSDIR", "EBOOT.BIN")

SEVENZIP_URL = "https://github.com/ip7z/7zip/releases/download/24.08/7z2408-linux-x64.tar.xz"
ATLAS_URL = "https://github.com/stevemonaco/Atlas/releases/download/v1.12/Atlas.v1.12.zip"
PNGQUANT_URL = "https://pngquant.org/pngquant-linux.tar.bz2"


class BuildError(Exception):
    """A step failed. The message is shown to the person running the build."""


def p(*parts):
    """A path inside the project folder."""
    return os.path.join(ROOT, *parts)


# ---------------------------------------------------------------- running programs

def run(cmd, cwd=None, quiet=False, what=None):
    """Run a program. quiet hides its output unless it fails."""
    kw = {"cwd": cwd or ROOT}
    if quiet:
        kw.update(stdout=run_tool.PIPE, stderr=run_tool.STDOUT, text=True, errors="replace")
    r = run_tool.run(cmd, **kw)
    if r.returncode != 0:
        if quiet and r.stdout:
            print(r.stdout)
        raise BuildError(f"{what or os.path.basename(cmd[0])} failed (exit code {r.returncode}).")
    return r


def windows_tool(*path):
    """Command that starts one of the bundled Windows programs (directly on Windows, with Wine elsewhere)."""
    exe = p(*path)
    return [exe] if IS_WINDOWS else ["wine", exe]


def bpar(args, cwd=None, what="bpar"):
    run(bpar_cmd() + args, cwd=cwd, quiet=True, what=what)


def atlas(target, script, what=None):
    run(windows_tool("tools", "Atlas", "Atlas.exe") + [target, script], quiet=True,
        what=what or f"Atlas ({os.path.basename(script)})")


# ---------------------------------------------------------------- tools and downloads

def sevenzip():
    return p("tools", "7-Zip", "7z.exe") if IS_WINDOWS else p("tools", "7zip", "7zz")


def download(url, dest, what):
    """Download a file over HTTPS. Returns True on success."""
    if urllib.parse.urlparse(url).scheme != "https":
        return False
    print(f"Downloading {what}...")
    part = dest + ".part"
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:  # nosec B310 - https only, fixed URLs above
            shutil.copyfileobj(r, f)
        os.replace(part, dest)
        return True
    except OSError as e:
        print(f"Could not download {what}: {e}")
        if os.path.exists(part):
            os.remove(part)
        return False


def fetch_unix_tools():
    """Linux/macOS: download 7-Zip, Atlas and pngquant when they are missing (all are free software)."""
    if not os.path.isfile(sevenzip()):
        arc = p("tools", "7zip", "7zip.tar.xz")
        if download(SEVENZIP_URL, arc, "7-Zip 24.08"):
            with tarfile.open(arc) as t:
                if hasattr(tarfile, "data_filter"):
                    t.extractall(p("tools", "7zip"), filter="data")
                else:
                    t.extractall(p("tools", "7zip"))  # nosec B202 - fixed https URL from 7-zip.org's GitHub
            os.remove(arc)
            if os.path.isfile(sevenzip()):
                os.chmod(sevenzip(), 0o755)  # nosec B103 - a program we just unpacked has to be executable
    if not os.path.isfile(p("tools", "Atlas", "Atlas.exe")):
        arc = p("tools", "Atlas", "atlas.zip")
        if download(ATLAS_URL, arc, "Atlas v1.12"):
            with zipfile.ZipFile(arc) as z:
                for name in z.namelist():
                    if name.replace("\\", "/").endswith("Atlas.exe"):
                        with z.open(name) as src, open(p("tools", "Atlas", "Atlas.exe"), "wb") as dst:
                            shutil.copyfileobj(src, dst)
                        break
            os.remove(arc)
    if not pngquant_command() and not os.path.isfile(p("tools", "pngquant", "pngquant")):
        arc = p("tools", "pngquant", "pngquant.tar.bz2")
        if download(PNGQUANT_URL, arc, "pngquant for Linux"):
            with tarfile.open(arc) as t:
                member = next((m for m in t.getmembers() if m.isfile() and os.path.basename(m.name) == "pngquant"), None)
                if member:
                    with t.extractfile(member) as src, open(p("tools", "pngquant", "pngquant"), "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    os.chmod(p("tools", "pngquant", "pngquant"), 0o755)  # nosec B103 - a program we just unpacked has to be executable
            os.remove(arc)


def pngquant_command():
    """Command that starts pngquant: the bundled .exe on Windows, otherwise a system or downloaded pngquant."""
    if IS_WINDOWS:
        return [p("tools", "pngquant", "pngquant.exe")]
    if shutil.which("pngquant"):
        return ["pngquant"]
    if os.access(p("tools", "pngquant", "pngquant"), os.X_OK):
        return [p("tools", "pngquant", "pngquant")]
    if os.path.isfile(p("tools", "pngquant", "pngquant.exe")) and shutil.which("wine"):
        return ["wine", p("tools", "pngquant", "pngquant.exe")]
    return None


def check_tools(need_iso_extract, need_textures):
    """List everything that is missing in one go, before the build folder is touched."""
    missing = []

    def need(ok, text):
        if not ok:
            missing.append(text)

    if not IS_WINDOWS:
        fetch_unix_tools()
        need(shutil.which("wine"), "Wine was not found. It is needed to run Atlas and GimConv. "
             "Install it using 'sudo apt install wine' or your package manager.")
    need(os.path.isfile(p("tools", "Atlas", "Atlas.exe")), "Atlas.exe is missing from tools/Atlas/ "
         "(https://github.com/stevemonaco/Atlas/releases).")
    need(os.path.isfile(p("tools", "armips", "armips.exe")), "tools/armips/armips.exe is missing.")
    need(os.path.isfile(p("tools", "bpar", "bpar_cosmo.com")), "tools/bpar/bpar_cosmo.com is missing.")
    if need_iso_extract:
        need(os.path.isfile(sevenzip()), f"7-Zip is missing ({os.path.relpath(sevenzip(), ROOT)}). It extracts the game ISO. "
             "Download it from https://www.7-zip.org/download.html.")
    if need_textures:
        need(os.path.isfile(p("tools", "GimConv", "GimConv.exe")),
             "GimConv.exe is missing. It is proprietary Sony software, so it cannot be downloaded for you. "
             "Get it from the RCOMage release at https://github.com/kakaroto/RCOMage/releases/tag/1.1.1 and put it in "
             "tools/GimConv/ (see tools/GimConv/README.md).")
        need(pngquant_command(), "pngquant is missing. Install it ('sudo apt install pngquant') or get it from https://pngquant.org.")
    if missing:
        raise BuildError("Some required programs or files are missing:\n  - " + "\n  - ".join(missing) +
                         "\nInstall them and run the build again.")


# ---------------------------------------------------------------- step 1: the ISO

def md5_of(path):
    h = hashlib.md5(usedforsecurity=False) if sys.version_info >= (3, 9) else hashlib.md5()  # nosec B324 - checksum of a known disc image, not security
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ask_continue(prompt):
    if not sys.stdin.isatty():
        return False
    return input(prompt + " [y/n] ").strip().lower().startswith("y")


def choose_iso(arg, assume_yes):
    """Returns the ISO to extract, or None to patch the game files already in build/."""
    if arg:
        if not os.path.isfile(arg):
            raise BuildError(f"ISO file not found: {arg}")
        candidates = [arg]
    else:
        candidates = sorted(glob.glob(p("*.iso")))
    if not candidates:
        if not os.path.isfile(p(DATA_BP)):
            raise BuildError("No game ISO was found.\nPlace an original, unmodified Doko Demo Issyo PSP .iso in the project folder "
                             "(or run 'python build.py path/to/game.iso'), or extract it into the 'build' folder.\n"
                             "Note that some programs extract the game with lowercase file names, which will not work.")
        print("Patching on top of the existing build folder. Delete it first if your game files are corrupted.")
        return None
    for iso in candidates:
        print(f"Checking {os.path.basename(iso)}...")
        digest = md5_of(iso)
        print(digest)
        if digest == EXPECTED_MD5:
            print("Checksum is correct\n")
            return iso
    iso = candidates[0]
    print("An ISO file was found but the checksum is incorrect.\n"
          "You may have the wrong game, or a modified ISO that was already run through the patcher.\n"
          f"Make sure {os.path.basename(iso)} is an original, unmodified copy of Doko Demo Issyo for PSP.\n"
          "Other games like Doko Demo Issyo: Rettsu Gakkou or Doko Demo Issyo for PS1 are not supported.\n")
    if assume_yes or ask_continue("Continue anyway? (may cause errors)"):
        return iso
    raise BuildError("Stopped because the ISO checksum is wrong.")


def extract_iso(iso):
    print("Clearing the build folder from previous builds")
    shutil.rmtree(p("build"), ignore_errors=True)
    os.makedirs(p("build"))
    print("Extracting the game into the build folder")
    run([sevenzip(), "x", "-y", "-obuild", os.path.abspath(iso)], quiet=True, what="7-Zip")


def check_game_files():
    for f in (DATA_BP, BOOT_BIN, os.path.join("build", "PSP_GAME", "PARAM.SFO")):
        if not os.path.isfile(p(f)):
            raise BuildError(f"Required game file is missing: {f}")
    print("All checks passed.\n")


# ---------------------------------------------------------------- steps 2 and 3: artwork, IME, BOOT.BIN, title

def replace_artwork():
    print("Replacing the game icon...")
    for src, dst in (("ICON0.png", "ICON0.PNG"), ("PIC0.png", "PIC0.PNG"), ("ICON1.PMF", "ICON1.PMF")):
        shutil.copyfile(p("xmb", src), p("build", "PSP_GAME", dst))


def apply_ime():
    print("Applying the English IME patch...")
    # armips reads BOOT.BIN and writes BOOT.patched.BIN next to it (the paths in the .asm are relative to the folder it runs in)
    work = p("extract", "ime")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    shutil.copyfile(p(BOOT_BIN), os.path.join(work, "BOOT.BIN"))
    run(windows_tool("tools", "armips", "armips.exe") + [p("patches", "ime", "boot_ime_patch.asm")],
        cwd=work, quiet=True, what="armips (IME patch)")
    patched = os.path.join(work, "BOOT.patched.BIN")
    if not os.path.isfile(patched):
        raise BuildError("armips did not write BOOT.patched.BIN.")
    shutil.copyfile(patched, p(BOOT_BIN))
    shutil.rmtree(work, ignore_errors=True)
    # bpar matches the file inside DATA.BP by its relative path, so it has to run from patches/ime
    # The name has to start with ./ (on Windows bpar otherwise waits for ever for an answer it never asks for)
    for name in ("NJBASE.A", "NJLEARN.A"):
        bpar(["id", p(DATA_BP), "./GUI/DIC/" + name], cwd=p("patches", "ime"), what=f"bpar ({name})")


def write_param_script():
    """patches/param.txt puts the build date into the game title. It is made on every run and not stored in git."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "// Doko Demo Issyo PSP English Translation Project",
        "// PARAM.SFO Atlas script - (Game title shown on the XMB/PPSSPP menu)",
        "// This file is generated by the build script, your changes will be lost",
        "",
        '#SETTARGETFILE("build/PSP_GAME/PARAM.SFO")',
        "#VAR(Table, TABLE)",
        '#ADDTBL("shiftjis.tbl", Table)',
        "#ACTIVETBL(Table)",
        "",
        "// The game title field is 128 bytes long and starts at offset $158",
        "#FIXEDLENGTH(128,0)",
        "#JMP($158)",
        f"Doko Demo Issyo PSP English Fan Translation (build {stamp})<END>",
    ]
    # Atlas scripts use CRLF line endings in this project, see .gitattributes
    with open(p("patches", "param.txt"), "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(lines) + "\r\n")


def patch_boot_and_title():
    print("Patching BOOT.BIN (Atlas)...")
    atlas("build/PSP_GAME/SYSDIR/BOOT.BIN", "patches/boot.txt")
    write_param_script()
    print("Writing the build date to PARAM.SFO...")
    atlas("build/PSP_GAME/PARAM.SFO", "patches/param.txt")
    # Replace EBOOT.BIN so the game always loads our BOOT.BIN
    shutil.copyfile(p(BOOT_BIN), p(EBOOT_BIN))


# ---------------------------------------------------------------- step 4: the text files

def extract_originals():
    """Pull the original KSC/DIC files out of DATA.BP into extract/ (once)."""
    names = [f"{name}.KSC" for _, name in CHARACTERS]
    if all(os.path.isfile(p("extract", n)) for n in names):
        return
    print("Extracting the original game files from DATA.BP, this takes a minute...")
    ex = p("extract")
    os.makedirs(ex, exist_ok=True)
    bpar(["-x", p(DATA_BP)], cwd=ex, what="bpar (extract DATA.BP)")
    # Fonts are thousands of files and take forever to extract, and we do not need them
    for f in glob.glob(os.path.join(ex, "F[0-9][0-9][0-9].BPM")):
        os.remove(f)
    for f in sorted(glob.glob(os.path.join(ex, "KS*.BPM"))):
        bpar(["-x", f], cwd=ex, what=f"bpar (extract {os.path.basename(f)})")
    for f in glob.glob(os.path.join(ex, "*.BPM")):
        os.remove(f)


def patch_text():
    """Apply patches/<character>*.txt with Atlas to a copy of each KSC/DIC and put the result into DATA.BP."""
    shutil.rmtree(p("insert"), ignore_errors=True)
    os.makedirs(p("insert"))
    for f in glob.glob(p("extract", "*.KSC")) + glob.glob(p("extract", "*.DIC")):
        shutil.copy(f, p("insert"))
    for prefix, name in CHARACTERS:
        patched = set()
        for patch in sorted(glob.glob(p("patches", prefix + "*.txt"))):
            base = os.path.basename(patch)
            # Dictionary patches (toro_dictionary.txt) write to the .DIC word list, everything else to the .KSC script
            ext = "DIC" if base == f"{prefix}_dictionary.txt" else "KSC"
            target = f"insert/{name}.{ext}"
            print(f"Applying patches/{base} to {target}...")
            atlas(target, "patches/" + base, what=f"Atlas ({base})")
            patched.add(ext)
        for ext in sorted(patched):
            print(f"Writing insert/{name}.{ext} to DATA.BP...")
            bpar(["id", p(DATA_BP), p("insert", f"{name}.{ext}")], what=f"bpar (insert {name}.{ext})")


# ---------------------------------------------------------------- step 5: textures

def convert_textures():
    tex = p("textures")
    for pattern in ("*.GIM", "*-fs8.png"):
        for f in glob.glob(os.path.join(tex, "**", pattern), recursive=True):
            os.remove(f)
    pngs = sorted(f for f in glob.glob(os.path.join(tex, "**", "*.png"), recursive=True) if not f.endswith("-fs8.png"))
    print(f"Converting {len(pngs)} textures to GIM...")
    quant = pngquant_command()
    gimconv = windows_tool("tools", "GimConv", "GimConv.exe")
    gims = []
    for png in pngs:
        # Run from textures/ with ./folder/name.png paths (the form that is known to work under Wine)
        rel = "./" + os.path.relpath(png, tex).replace(os.sep, "/")
        stem = rel[:-4]
        # pngquant turns every image into the 8-bit paletted PNG with alpha that GimConv expects. 16 colours
        # keeps the palette within index4 range. -o is explicit because pngquant otherwise picks its own suffix.
        run(quant + ["--force", "16", "-o", stem + "-fs8.png", rel], cwd=tex, quiet=True, what=f"pngquant ({rel})")
        if not os.path.isfile(os.path.join(tex, stem + "-fs8.png")):
            raise BuildError(f"pngquant did not write {stem}-fs8.png")
        # -bpp4 -N saves every GIM as index4 with the normal pixel order
        run(gimconv + [stem + "-fs8.png", "-bpp4", "-N", "-o", stem + ".GIM"], cwd=tex, quiet=True, what=f"GimConv ({rel})")
        os.remove(os.path.join(tex, stem + "-fs8.png"))
        gims.append(os.path.join(tex, stem + ".GIM"))
    print("Inserting the GIM textures into DATA.BP...")
    for gim in gims:
        rel = "./" + os.path.relpath(gim, tex).replace(os.sep, "/")
        bpar(["id", p(DATA_BP), rel], cwd=tex, what=f"bpar (insert {rel})")
    for gim in gims:
        os.remove(gim)


# ---------------------------------------------------------------- step 6: long text pool

def pool_build():
    print("Applying long text and the typed-word limit...")
    try:
        run([sys.executable, p("scripts", "pool_build.py")], what="scripts/pool_build.py")
    except BuildError as e:
        raise BuildError(f"{e} If PPSSPP is open, close it and run the build again.") from e


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the Doko Demo Issyo PSP English patch.")
    ap.add_argument("iso", nargs="?", help="original game .iso (default: the .iso in this folder, or the existing build/ folder)")
    ap.add_argument("--skip-textures", action="store_true", help="do not convert and insert the textures")
    ap.add_argument("--skip-pool", action="store_true", help="do not run scripts/pool_build.py")
    ap.add_argument("--yes", action="store_true", help="carry on even if the ISO checksum is wrong")
    a = ap.parse_args(argv)

    os.chdir(ROOT)
    print("Doko Demo Issyo PSP Patcher\n(c) PumpkinhasaPatch\n"
          "https://github.com/pumpkinhasapatch/dokodemo-psp-english\n")
    try:
        iso = choose_iso(a.iso, a.yes)
        check_tools(iso is not None, not a.skip_textures)
        if iso:
            extract_iso(iso)
        check_game_files()
        replace_artwork()
        apply_ime()
        patch_boot_and_title()
        extract_originals()
        patch_text()
        if not a.skip_textures:
            convert_textures()
        if not a.skip_pool:
            pool_build()
    except BuildError as e:
        print(f"\n{e}", file=sys.stderr)
        return 1
    print("\nAll done! Your patched game files are in the build folder. Open it in PPSSPP.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
