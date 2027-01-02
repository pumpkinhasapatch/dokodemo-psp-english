#!/usr/bin/env python3
"""Cross-platform build script for the Doko Demo Issyo PSP English patch.

Requires Python 3.8+ (standard library only) and your own copy of the Japanese
PSP ISO (MD5 a7d8ff8050ac0d1fd6b0d5970eecbd8d).

Usage:
    python3 build.py [path/to/game.iso] [--no-launch] [--yes]
"""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import armips_patch  # noqa: E402
import atlas_patch  # noqa: E402
import bpar_tool  # noqa: E402
import iso_extract  # noqa: E402
import png_to_gim  # noqa: E402
import pool_build  # noqa: E402
import run_tool  # noqa: E402

# Redump MD5 for the original Japanese PSP release: http://redump.org/disc/39834/
EXPECTED_ISO_MD5 = "a7d8ff8050ac0d1fd6b0d5970eecbd8d"

XMB_FILES = (
    ("ICON0.png", "ICON0.PNG"),
    ("PIC0.png", "PIC0.PNG"),
    ("ICON1.PMF", "ICON1.PMF"),
)
REQUIRED_SCRIPTS = ("NEKO.KSC", "ROBO.KSC", "USAGI.KSC", "INU.KSC", "KAERU.KSC", "NEKO.DIC")
CHARACTERS = (
    ("toro", "NEKO"),
    ("suzuki", "ROBO"),
    ("jun", "USAGI"),
    ("pierre", "INU"),
    ("ricky", "KAERU"),
)


def find_iso(explicit_iso: Optional[str]) -> Optional[Path]:
    """Return the resolved ISO path, or the first *.iso in the repository root."""
    if explicit_iso:
        path = Path(explicit_iso).expanduser().resolve()
        if not path.is_file():
            sys.exit(f"ISO file not found: {explicit_iso}")
        return path
    for entry in sorted(REPO_ROOT.iterdir()):
        if entry.is_file() and entry.suffix.lower() == ".iso":
            return entry
    return None


def verify_iso_md5(iso_path: Path, assume_yes: bool) -> None:
    """Verify the ISO checksum before touching build/."""
    print(f"Checking {iso_path.name}...")
    actual = iso_extract.md5_file(str(iso_path))
    if actual == EXPECTED_ISO_MD5:
        print("Checksum is correct.")
        return
    print(f"Warning: {iso_path.name} MD5 is {actual}, expected {EXPECTED_ISO_MD5}.")
    print("This does not look like an unmodified Redump Japanese PSP ISO.")
    if assume_yes:
        print("Continuing anyway (--yes).")
        return
    try:
        answer = input("Continue anyway? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        sys.exit(1)
    if answer not in ("y", "yes"):
        sys.exit("Cancelled.")


def extract_iso(iso_path: Path, build_dir: Path, assume_yes: bool) -> None:
    """Verify the ISO, recreate build/, and extract the disc image into it."""
    verify_iso_md5(iso_path, assume_yes)
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True)
    print(f"Extracting {iso_path.name} into build/...")
    with iso_extract.Iso9660(str(iso_path)) as iso:
        iso.extract_all(str(build_dir), overwrite=True)


def apply_xmb_ime_and_boot(build_dir: Path, databp: Path) -> None:
    """Copy XMB assets, assemble the IME patch, and patch BOOT.BIN + PARAM.SFO."""
    psp_game = build_dir / "PSP_GAME"
    sysdir = psp_game / "SYSDIR"
    boot_bin = sysdir / "BOOT.BIN"

    for src_name, dst_name in XMB_FILES:
        shutil.copyfile(REPO_ROOT / "xmb" / src_name, psp_game / dst_name)

    print("Applying English IME patch...")
    armips_patch.assemble_file(str(REPO_ROOT / "patches" / "ime" / "boot_ime_patch.asm"), base_dir=str(sysdir))
    os.replace(sysdir / "BOOT.patched.BIN", boot_bin)
    ime_dic = REPO_ROOT / "patches" / "ime" / "GUI" / "DIC"
    bpar_tool.inject(
        databp,
        {
            "GUI\\DIC\\NJBASE.A": ime_dic / "NJBASE.A",
            "GUI\\DIC\\NJLEARN.A": ime_dic / "NJLEARN.A",
        },
        deep=True,
    )

    print("Patching BOOT.BIN and PARAM.SFO...")
    atlas_patch.apply_script(str(boot_bin), str(REPO_ROOT / "patches" / "boot.txt"))
    atlas_patch.patch_param_sfo(str(psp_game / "PARAM.SFO"))
    shutil.copyfile(boot_bin, sysdir / "EBOOT.BIN")


def patch_scripts(databp: Path) -> None:
    """Extract original .KSC/.DIC scripts if needed, patch them, and inject into DATA.BP."""
    extract_dir = REPO_ROOT / "extract"
    if any(not (extract_dir / name).is_file() for name in REQUIRED_SCRIPTS):
        print("Extracting original character scripts into extract/...")
        extract_dir.mkdir(exist_ok=True)
        bpar_tool.extract(databp, extract_dir, deep=True, bpm_patterns=["KS*.BPM"], quiet=True)

    insert_dir = REPO_ROOT / "insert"
    if insert_dir.exists():
        shutil.rmtree(insert_dir)
    insert_dir.mkdir()

    for ext in ("*.KSC", "*.DIC"):
        for src in sorted(extract_dir.glob(ext)):
            shutil.copyfile(src, insert_dir / src.name)

    print("Patching character scripts...")
    patches_dir = REPO_ROOT / "patches"
    for char_prefix, game_name in CHARACTERS:
        for patch_file in sorted(patches_dir.glob(f"{char_prefix}_*.txt")):
            target_name = f"{game_name}.DIC" if patch_file.name == "toro_dictionary.txt" else f"{game_name}.KSC"
            atlas_patch.apply_script(str(insert_dir / target_name), str(patch_file))

    print("Injecting patched scripts into DATA.BP...")
    bpar_tool.inject(databp, bpar_tool.collect_dir_files(insert_dir, ["*.KSC", "*.DIC"]), deep=True)


def patch_textures(databp: Path) -> None:
    """Convert PNG textures to PSP GIM and inject them into DATA.BP in one pass."""
    print("Converting textures to GIM...")
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ddi_gim_") as tmpdir:
        results = png_to_gim.convert_directory(str(REPO_ROOT / "textures"), tmpdir, quiet=True)
        print(f"Converted {len(results)} PNG(s) to GIM in {time.monotonic() - t0:.2f}s. Injecting into DATA.BP...")
        bpar_tool.inject(databp, bpar_tool.collect_dir_files(tmpdir), deep=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the Doko Demo Issyo PSP English translation patch.")
    ap.add_argument("iso", nargs="?", help="Path to the original Japanese PSP .iso (optional if placed in repo root)")
    ap.add_argument("--no-launch", action="store_true", help="Do not launch PPSSPP after building")
    ap.add_argument("-y", "--yes", action="store_true", help="Continue without prompting if the ISO MD5 does not match")
    args = ap.parse_args(argv)

    t0 = time.monotonic()
    iso_path = find_iso(args.iso)
    os.chdir(REPO_ROOT)

    build_dir = REPO_ROOT / "build"
    databp = build_dir / "PSP_GAME" / "USRDIR" / "data" / "DATA.BP"
    boot_bin = build_dir / "PSP_GAME" / "SYSDIR" / "BOOT.BIN"
    param_sfo = build_dir / "PSP_GAME" / "PARAM.SFO"

    if iso_path is not None:
        extract_iso(iso_path, build_dir, args.yes)
    elif not databp.is_file():
        sys.exit("No .iso file found and no existing build/ folder. Place your game ISO in the project folder or pass its path.")

    for required in (databp, boot_bin, param_sfo):
        if not required.is_file():
            sys.exit(f"Required game file missing: {required}")

    apply_xmb_ime_and_boot(build_dir, databp)
    patch_scripts(databp)
    patch_textures(databp)

    print("Applying Toro's long-text pool and typed-word limit...")
    pool_build.main([])

    print(f"\nAll done in {time.monotonic() - t0:.1f}s! Patched game files are in {build_dir}.")
    if not args.no_launch and not run_tool.launch_ppsspp(build_dir):
        print(f"PPSSPP was not found automatically. Open {build_dir} in PPSSPP to play.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PermissionError as exc:
        sys.exit(f"\n{exc}\nA file in build/ is in use by another program. Close PPSSPP and run build.py again.")
    except (iso_extract.IsoError, armips_patch.AssemblerError, atlas_patch.AtlasError, bpar_tool.BparError) as exc:
        sys.exit(f"Build failed: {exc}")
