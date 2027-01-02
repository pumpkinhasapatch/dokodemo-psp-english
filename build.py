#!/usr/bin/env python3
"""Doko Demo Issyo PSP English Translation Project - build script for Windows, Linux and macOS.
Copyright (C) 2024 PumpkinhasaPatch <https://github.com/pumpkinhasapatch>

Takes an original Japanese game ISO and writes the translated game to the build folder.

    python -m pip install -r requirements.txt     (only needed once)
    python build.py                               (uses the .iso in this folder)
    python build.py path/to/ddipsp.iso
"""
import argparse
import contextlib
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))

import atlas       # noqa: E402
import bp_archive  # noqa: E402
import gim         # noqa: E402
import ksc_pool    # noqa: E402

# MD5 hash from an original Doko Demo Issyo PSP ISO http://redump.org/disc/39834/
EXPECTED_MD5 = "a7d8ff8050ac0d1fd6b0d5970eecbd8d"

BUILD = ROOT / "build"
EXTRACT = ROOT / "extract"
INSERT = ROOT / "insert"
PATCHES = ROOT / "patches"
TEXTURES = ROOT / "textures"
GAME = BUILD / "PSP_GAME"
BOOT = GAME / "SYSDIR" / "BOOT.BIN"
EBOOT = GAME / "SYSDIR" / "EBOOT.BIN"
PARAM = GAME / "PARAM.SFO"
DATA_BP = GAME / "USRDIR" / "data" / "DATA.BP"

# The game's files are named after the animal in Japanese, the patches after the character
CHARACTERS = {"toro": "NEKO", "suzuki": "ROBO", "jun": "USAGI", "pierre": "INU", "ricky": "KAERU"}

PACKAGES = {"hacktools": "hacktools", "pycdlib": "pycdlib", "pyarmips": "pyarmips",
            "imagequant": "imagequant", "PIL": "Pillow"}


class BuildError(Exception):
    """Something the user can fix. Shown without a traceback."""


def check_requirements():
    """Check everything before touching the build folder, so all problems are listed at once."""
    if sys.version_info < (3, 10):
        raise BuildError("Python 3.10 or newer is needed, this is Python %d.%d." % sys.version_info[:2])
    missing = [package for module, package in PACKAGES.items() if importlib.util.find_spec(module) is None]
    if missing:
        raise BuildError(f"Missing Python packages: {', '.join(missing)}\nInstall them with:\n"
                         f'    "{sys.executable}" -m pip install -r requirements.txt')


# ---------------------------------------------------------------- game files
def file_md5(path):
    md5 = hashlib.md5(usedforsecurity=False)
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            md5.update(chunk)
    return md5.hexdigest()


def is_original(iso):
    print(f"Checking {iso.name}...")
    md5 = file_md5(iso)
    print(md5)
    return md5 == EXPECTED_MD5


def find_iso(argument, force):
    """Return the ISO to use, or None to patch the game files that are already in build/."""
    if argument:
        candidates = [Path(argument).resolve()]
        if not candidates[0].is_file():
            raise BuildError(f"ISO file not found: {argument}")
    else:
        candidates = sorted(p for p in ROOT.iterdir() if p.suffix.lower() == ".iso")
    for iso in candidates:
        if is_original(iso):
            print("Checksum is correct")
            return iso
    if not candidates:
        if DATA_BP.is_file():
            print("No ISO found, patching on top of the game files in the build folder.")
            return None
        raise BuildError("This build script requires an original, unmodified copy of Doko Demo Issyo for PSP.\n"
                         "Place your game ISO in the project folder, then run the build script again.")

    iso = candidates[-1]
    print(f"\nThe checksum of {iso.name} is incorrect.\n"
          "You may have the wrong game or a modified ISO that was already run through the patcher.\n"
          "Other games like Doko Demo Issyo: Rettsu Gakkou or Doko Demo Issyo for PS1 are not supported.")
    if force:
        return iso
    if sys.stdin.isatty() and input("Continue anyway? (may cause errors) [y/n] ").strip().lower().startswith("y"):
        return iso
    raise BuildError("Stopped because the ISO is not an original copy of the game.")


def extract_iso(iso):
    from hacktools import psp
    if BUILD.exists():
        shutil.rmtree(BUILD)
    psp.extractIso(str(iso), str(BUILD) + "/", fixfilename=True)


def check_game_files():
    for path in (BOOT, PARAM, DATA_BP):
        if not path.is_file():
            raise BuildError(f"Required game file is missing: {path.relative_to(ROOT)}\n"
                             "Some programs extract the game with lowercase file names, which will not work.")


def extract_scripts(archive, fresh):
    """Keep the original text files in extract/. pool_build.py starts from them as well.

    `fresh` means DATA.BP was just taken from the ISO. Otherwise it may already be patched,
    so files that are in extract/ from an earlier build are used instead."""
    names = [f"{animal}.{ext}" for animal in CHARACTERS.values() for ext in ("KSC", "DIC")]
    EXTRACT.mkdir(exist_ok=True)
    if not fresh and all((EXTRACT / name).is_file() for name in names if name in archive):
        return
    print("Extracting the original text files from DATA.BP")
    for name in names:
        if name in archive:
            (EXTRACT / name).write_bytes(archive.read(name))


# ---------------------------------------------------------------- patches
def report(warnings):
    for warning in warnings:
        print("  warning:", warning)


def patch_file(path, target, table):
    print(f"Applying {path.relative_to(ROOT).as_posix()}")
    warnings = atlas.apply_file(path, target, table)
    # pool_build.py writes Toro's long lines again in full, so cut off lines do not matter there
    if not path.name.startswith("toro"):
        report(warnings)


@contextlib.contextmanager
def working_folder(path):
    """contextlib.chdir, which Python 3.10 does not have yet."""
    before = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


def apply_ime_patch(archive):
    """English IME: patch BOOT.BIN and put the two dictionaries into DATA.BP."""
    from hacktools import common
    print("Applying the IME patch")
    with tempfile.TemporaryDirectory() as temp:
        # The .asm opens BOOT.BIN in the current folder and writes BOOT.patched.BIN next to it
        shutil.copyfile(BOOT, Path(temp, "BOOT.BIN"))
        with working_folder(temp):
            common.armipsPatch(str(PATCHES / "ime" / "boot_ime_patch.asm"))
        patched = Path(temp, "BOOT.patched.BIN")
        if not patched.is_file() or patched.stat().st_size != BOOT.stat().st_size:
            raise BuildError("The IME patch could not be applied to BOOT.BIN, see the message above.")
        shutil.copyfile(patched, BOOT)
    for name in ("GUI/DIC/NJBASE.A", "GUI/DIC/NJLEARN.A"):
        archive.replace(name, (PATCHES / "ime" / name).read_bytes())


def patch_boot(table):
    data = bytearray(BOOT.read_bytes())
    patch_file(PATCHES / "boot.txt", data, table)
    BOOT.write_bytes(data)
    # Replace EBOOT.BIN with BOOT.BIN so the game always loads our modified BOOT.BIN
    shutil.copyfile(BOOT, EBOOT)


def patch_title(table):
    """Write the build date to the game title shown on the XMB/PPSSPP menu."""
    title = f"Doko Demo Issyo PSP English Fan Translation (build {datetime.now():%Y-%m-%d %H:%M})"
    print(f"Setting the game title to {title}")
    data = bytearray(PARAM.read_bytes())
    # The title field is 128 bytes long and starts at offset $158
    atlas.apply_text(f"#JMP($158)\n#FIXEDLENGTH(128,0)\n{title}<END>", data, table)
    PARAM.write_bytes(data)


def replace_artwork():
    """Replace the game artwork on the XMB/PPSSPP menu. The names in the game are uppercase."""
    for source, target in (("ICON0.png", "ICON0.PNG"), ("PIC0.png", "PIC0.PNG"), ("ICON1.PMF", "ICON1.PMF")):
        shutil.copyfile(ROOT / "xmb" / source, GAME / target)


def patch_scripts(archive, table):
    """Apply the text patches of every character to working copies in insert/."""
    if INSERT.exists():
        shutil.rmtree(INSERT)
    INSERT.mkdir()
    for character, animal in CHARACTERS.items():
        targets = {}
        for path in sorted(PATCHES.glob(f"{character}*.txt")):
            # Dictionary patches (toro_dictionary.txt) write to the .DIC word list
            name = f"{animal}.DIC" if path.stem == f"{character}_dictionary" else f"{animal}.KSC"
            if name not in targets:
                targets[name] = bytearray((EXTRACT / name).read_bytes())
            patch_file(path, targets[name], table)
        for name, data in targets.items():
            (INSERT / name).write_bytes(data)
            # On a build folder that was already patched, Toro's script is longer than the original
            archive.replace(name, data)


def insert_textures(archive):
    paths = sorted(TEXTURES.rglob("*.png"))
    paths = [p for p in paths if not p.stem.endswith("-fs8")]   # left behind by the old build scripts
    print(f"Converting and inserting {len(paths)} textures")
    for path in paths:
        name = path.relative_to(TEXTURES).with_suffix(".GIM").as_posix()
        if name not in archive:
            print(f"  warning: {name} is not in DATA.BP, skipped")
            continue
        new, old = gim.from_png(path), archive.read(name)
        if gim.size(old) not in (None, gim.size(new)):
            print("  warning: %s is %dx%d but the original is %dx%d" % (name, *gim.size(new), *gim.size(old)))
        if len(new) != len(old):
            print(f"  warning: {name} is {len(new)} bytes but the original is {len(old)}")
        archive.replace(name, new)


def run_pool_build():
    print("Applying long text and the typed-word limit...", flush=True)
    if subprocess.run([sys.executable, str(ROOT / "scripts" / "pool_build.py")], cwd=ROOT).returncode:
        raise BuildError("scripts/pool_build.py failed, see the message above. "
                         "If PPSSPP is open, close it and run this script again.")


# ---------------------------------------------------------------- PPSSPP
def find_ppsspp():
    """The command that starts PPSSPP, or None if it is not installed."""
    if os.name == "nt":
        path = Path(os.environ.get("ProgramFiles", r"C:\Program Files"), "PPSSPP", "PPSSPPWindows64.exe")
        for exe in (path, path.with_name("PPSSPPWindows.exe")):
            if exe.is_file():
                return [str(exe)]
        return None
    for name in ("PPSSPPSDL", "PPSSPPQt", "ppsspp", "ppsspp-sdl", "ppsspp-qt"):
        if found := shutil.which(name):
            return [found]
    if sys.platform == "darwin":
        app = Path("/Applications/PPSSPPSDL.app/Contents/MacOS/PPSSPPSDL")
        return [str(app)] if app.is_file() else None
    if shutil.which("flatpak"):
        app = "org.ppsspp.PPSSPP"
        if subprocess.run(["flatpak", "info", app], capture_output=True).returncode == 0:
            return ["flatpak", "run", f"--filesystem={BUILD}", app]
    return None


def start_game():
    if command := find_ppsspp():
        print("Starting the game in PPSSPP...")
        subprocess.Popen(command + [str(BUILD)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("iso", nargs="?", help="original game ISO (default: the .iso in the project folder)")
    parser.add_argument("--force", action="store_true", help="continue when the checksum of the ISO is wrong")
    parser.add_argument("--no-run", action="store_true", help="do not start PPSSPP when the build is done")
    args = parser.parse_args()

    print("Doko Demo Issyo PSP Patcher\nhttps://github.com/pumpkinhasapatch/dokodemo-psp-english\n")
    check_requirements()
    iso = find_iso(args.iso, args.force)
    if iso:
        extract_iso(iso)
    check_game_files()

    table = ksc_pool.load_table(ROOT / "shiftjis.tbl")
    archive = bp_archive.Archive(DATA_BP)
    extract_scripts(archive, fresh=iso is not None)
    apply_ime_patch(archive)
    patch_boot(table)
    patch_title(table)
    replace_artwork()
    patch_scripts(archive, table)
    insert_textures(archive)
    archive.save()
    run_pool_build()

    print("\nPatching finished. Have fun! The translated game is in the build folder.")
    if not args.no_run:
        start_game()


if __name__ == "__main__":
    try:
        main()
    except PermissionError as e:
        sys.exit(f"\n{e}\nA file is in use by another program. Close PPSSPP and run this script again.")
    except (BuildError, atlas.AtlasError, KeyError, ValueError) as e:
        sys.exit(f"\n{e.args[0] if e.args else e}")
