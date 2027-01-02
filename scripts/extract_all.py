#!/usr/bin/env python3
"""Extract all original game files from DATA.BP into extract/.

Usage:
    python3 scripts/extract_all.py                  # use the original .iso in the project folder
    python3 scripts/extract_all.py path/to/DATA.BP  # use an unmodified DATA.BP directly
    python3 scripts/extract_all.py path/to/game.iso # use a specific .iso
"""
import argparse
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bpar_tool  # noqa: E402
import iso_extract  # noqa: E402

EXPECTED_ISO_MD5 = "a7d8ff8050ac0d1fd6b0d5970eecbd8d"


def find_original_iso() -> Path:
    for candidate in sorted(ROOT.iterdir()):
        if candidate.is_file() and candidate.suffix.lower() == ".iso":
            print(f"Checking {candidate.name}...")
            if iso_extract.md5_file(str(candidate)) == EXPECTED_ISO_MD5:
                return candidate
    sys.exit("No original Japanese Doko Demo Issyo PSP ISO found. Put your .iso in the project folder or pass its path.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Extract all original game files from DATA.BP into extract/.")
    ap.add_argument("source", nargs="?", help="Path to an unmodified DATA.BP or Japanese .iso")
    ap.add_argument("-o", "--out", type=Path, default=ROOT / "extract", help="Output folder (default: extract/)")
    args = ap.parse_args(argv)

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    source = Path(args.source).expanduser().resolve() if args.source else find_original_iso()
    if not source.is_file():
        sys.exit(f"Could not find {source}")

    with tempfile.TemporaryDirectory(prefix="ddi_extract_") as tmpdir:
        if source.suffix.lower() == ".iso":
            print(f"Extracting DATA.BP from {source.name}...")
            databp = Path(tmpdir) / "DATA.BP"
            with iso_extract.Iso9660(str(source)) as iso:
                iso.extract_file("PSP_GAME/USRDIR/data/DATA.BP", str(databp), overwrite=True)
        else:
            databp = source

        print("Extracting archives from DATA.BP (skipping F000-F999 font archives)...")
        bpar_tool.extract(databp, out_dir, deep=True, exclude_bpm_patterns=["F[0-9][0-9][0-9].BPM"], quiet=True)

    if not (out_dir / "NEKO.KSC").is_file():
        sys.exit("Something went wrong: NEKO.KSC was not extracted.")
    print(f"Done. The original game files are in {out_dir}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (iso_extract.IsoError, bpar_tool.BparError) as exc:
        sys.exit(f"Extraction failed: {exc}")
