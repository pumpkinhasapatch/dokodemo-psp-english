#!/usr/bin/env python3
"""Insert replacement character models into a built game.

Run this AFTER build.cmd / build.sh (building again removes the models).

    python scripts/insert_models.py                       ask which models to install
    python scripts/insert_models.py koneko_toro L_suzuki  install these two
    python scripts/insert_models.py --list                show what each model replaces
    python scripts/insert_models.py --dry-run jake_pierre check only, change nothing

Each folder in models/ is one character. Its .DVS, .DAK and .GIM files are laid
out as they are inside DATA.BP (NEKO/TORO.DVS, NEKO/GIM/TORO01.GIM, ...).
"source" folders hold original game files and are never inserted.

The title screen has its own copy of each model. When installing, every main
game file (NEKO/, INU/, ...) that the title screen also has is copied into the
model's CHARMODEL_TITLE folder, replacing any different file there.

The character's name comes from models/<folder>/name.txt, or else from the
first part of the folder name (koneko_toro -> Koneko).

Nothing is changed unless every step succeeds: the work is done on a copy of
DATA.BP, which is checked file by file before it replaces the original.

Python 3 standard library only.
"""
import argparse
import mmap
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == "nt"
EXTENSIONS = {".DVS", ".DAK", ".GIM"}
TITLE = "CHARMODEL_TITLE"
MAIN_FOLDERS = {"NEKO", "ROBO", "USAGI", "INU", "KAERU"}

# Default Pokepi names in BOOT.BIN (see patches/boot.txt):
# model file name -> (character, offset, slot size including the ending 00)
NAME_SLOTS = {
    "TORO":   ("Toro",   0xD8334, 8),
    "SUZUKI": ("Suzuki", 0xD833C, 8),
    "JUN":    ("Jun",    0xD8344, 8),
    "PIERRE": ("Pierre", 0xD834C, 12),
    "RICKY":  ("Ricky",  0xD8358, 12),
    "KURO":   ("Kuro",   0xD8364, 12),
}


class Stop(Exception):
    """A problem the user needs to fix. Nothing has been changed."""


# ---------------------------------------------------------------- archives

def entries(buf, base=0):
    """Yield (name, absolute offset, size) for one .BP / .BPM file table."""
    _, slots, _, header_size = struct.unpack_from("<4I", buf, base)
    names = base + 16 + slots * 16
    for i in range(slots):
        name_off, offset, size, _ = struct.unpack_from("<4I", buf, base + 16 + i * 16)
        if name_off & 0xFFFF == 0xFFFF:  # empty slot
            continue
        start = names + name_off
        name = bytes(buf[start:buf.find(b"\0", start)]).decode("cp932")
        yield name, base + header_size + offset, size


def map_archive(path):
    with open(path, "rb") as f:
        return mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)


# ---------------------------------------------------------------- models

class Model:
    def __init__(self, folder):
        self.folder = folder
        self.id = folder.name
        self.files = {}  # "NEKO\\TORO.DVS" -> Path on disk
        for path in sorted(folder.rglob("*")):
            rel = path.relative_to(folder)
            if (path.is_file() and path.suffix.upper() in EXTENSIONS
                    and "source" not in (p.lower() for p in rel.parts[:-1])
                    and len(rel.parts) > 1):
                self.files["\\".join(rel.parts).upper()] = path

    def characters(self):
        """Which of the original characters this model replaces."""
        found = set()
        for internal in self.files:
            leaf = internal.split("\\")[-1]
            for key in NAME_SLOTS:
                if leaf == key + ".DVS" or leaf.startswith((key + "_", key + "0", key + "1")) \
                        or leaf.startswith("T2_" + key + "_"):
                    found.add(key)
        return sorted(found)

    def name(self):
        override = self.folder / "name.txt"
        if override.is_file():
            return override.read_text(encoding="utf-8-sig").strip()
        first = self.id.split("_")[0]
        return first[:1].upper() + first[1:]


def find_models(models_dir):
    if not models_dir.is_dir():
        raise Stop("No models folder at %s" % models_dir)
    models = [Model(d) for d in sorted(models_dir.iterdir()) if d.is_dir()]
    return [m for m in models if m.files]


def choose(models, wanted):
    by_id = {m.id.lower(): m for m in models}
    if not wanted:
        if not sys.stdin.isatty():
            raise Stop("Say which models to install, or use --list.")
        for number, m in enumerate(models, 1):
            print("  %d. %-18s %-8s replaces %s" % (
                number, m.id, m.name(), ", ".join(NAME_SLOTS[c][0] for c in m.characters())))
        answer = input("Numbers to install (for example: 1 3), or Enter to cancel: ")
        wanted = []
        for word in answer.replace(",", " ").split():
            if not (word.isdigit() and 1 <= int(word) <= len(models)):
                raise Stop("'%s' is not one of the numbers listed." % word)
            wanted.append(models[int(word) - 1].id)
    chosen = []
    for item in wanted:
        model = by_id.get(item.lower())
        if model is None:
            raise Stop("No model called '%s'. Available: %s"
                       % (item, ", ".join(m.id for m in models)))
        if model not in chosen:
            chosen.append(model)
    return chosen


def check_conflicts(chosen):
    """Two models may not replace the same file, or rename the same character."""
    problems = []
    for i, a in enumerate(chosen):
        for b in chosen[i + 1:]:
            files = sorted(set(a.files) & set(b.files))
            people = sorted(set(a.characters()) & set(b.characters()))
            if files:
                shown = "".join("\n      " + f for f in files[:5])
                if len(files) > 5:
                    shown += "\n      ...and %d more" % (len(files) - 5)
                problems.append("  %s and %s both replace %d file(s):%s"
                                % (a.id, b.id, len(files), shown))
            elif people:
                problems.append("  %s and %s both rename %s" % (
                    a.id, b.id, ", ".join(NAME_SLOTS[c][0] for c in people)))
    if problems:
        raise Stop("Conflict, choose only one of these:\n" + "\n".join(problems))


# ---------------------------------------------------------------- title screen

def game_files(data_bp):
    """Names of every file inside every .BPM in DATA.BP."""
    archive = map_archive(data_bp)
    try:
        return {name.upper()
                for bpm, start, _ in entries(archive) if bpm.upper().endswith(".BPM")
                for name, _, _ in entries(archive, start)}
    finally:
        archive.close()


def plan_title_copies(chosen, in_game):
    """Add title screen versions of the main game files to each model.
    Return [(source, copy)] for the files that still need to be written."""
    copies = []
    for m in chosen:
        for internal, source in list(m.files.items()):
            folder, _, rest = internal.partition("\\")
            target = TITLE + "\\" + rest
            if folder not in MAIN_FOLDERS or target not in in_game:
                continue
            # keep the existing copy's file name if there is one
            copy = m.files.get(target, m.folder.joinpath(*target.split("\\")))
            if not copy.is_file() or copy.read_bytes() != source.read_bytes():
                copies.append((source, copy))
            m.files[target] = source
    return copies


# ---------------------------------------------------------------- names

def plan_names(chosen):
    """Return [(offset, slot bytes, description)]."""
    writes = []
    for m in chosen:
        name = m.name()
        try:
            encoded = name.encode("ascii")
        except UnicodeEncodeError:
            raise Stop("%s: the name '%s' must use plain English letters." % (m.id, name))
        for key in m.characters():
            original, offset, slot = NAME_SLOTS[key]
            if not encoded or len(encoded) > slot - 1 or b"\0" in encoded:
                raise Stop("%s: the name '%s' must be 1 to %d letters to fit over %s. "
                           "Put a shorter one in %s" % (m.id, name, slot - 1, original,
                                                        m.folder / "name.txt"))
            writes.append((offset, encoded.ljust(slot, b"\0"),
                           "%s -> %s" % (original, name)))
    return writes


def patch_boot(path, writes):
    data = bytearray(path.read_bytes())
    for offset, new, _ in writes:
        old = bytes(data[offset:offset + len(new)])
        text, _, padding = old.partition(b"\0")
        if len(old) != len(new) or not text or old[-1] != 0 or padding.strip(b"\0"):
            raise Stop("%s does not have a name at 0x%X. Is it the right game file, "
                       "built with this project?" % (path, offset))
        data[offset:offset + len(new)] = new
    return bytes(data)


# ---------------------------------------------------------------- inserting

def bpar_program():
    if WINDOWS:
        exe = ROOT / "tools" / "bpar" / "bpar_cosmo.com"
    else:
        exe = ROOT / "tools" / "bpar" / "bpar"
        if not exe.is_file():
            subprocess.run(["cc", str(exe) + ".c", "-O0", "-o", str(exe)], check=True)
    if not exe.is_file():
        raise Stop("bpar not found at %s" % exe)
    return exe


def run_bpar(exe, archive, internal, cwd):
    # bpar finds the entry by the name it is given. The leading .\ (./ on Linux)
    # is required, or it only matches the last part of the path and asks
    # "is this correct?". Answer "n" to any such question about another file.
    name = ".\\" + internal if WINDOWS else "./" + internal.replace("\\", "/")
    result = subprocess.run([str(exe), "i", str(archive), name], cwd=str(cwd),
                            input=b"n\n" * 200, timeout=600,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode != 0:
        raise Stop("bpar failed (code %d) while inserting %s" % (result.returncode, internal))


def padded(data, old_size, align):
    """bpar only updates the file table when a file GROWS, so never shrink one,
    and grow in whole blocks so the files after it stay aligned."""
    if len(data) <= old_size:
        return data.ljust(old_size, b"\0")
    grow = (len(data) - old_size + align - 1) // align * align
    return data.ljust(old_size + grow, b"\0")


def stage(folder, internal, data):
    path = folder.joinpath(*internal.split("\\"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def insert(chosen, data_bp, work, dry_run):
    """Build the patched archive in work/DATA.BP. Return its path, or None."""
    wanted = {name: path for m in chosen for name, path in m.files.items()}
    archive = map_archive(data_bp)
    try:
        bpms = {}     # BPM name -> (offset, size)
        changes = {}  # BPM name -> {internal name: new bytes}
        found = set()
        for bpm, start, size in entries(archive):
            bpms[bpm] = (start, size)
            if not bpm.upper().endswith(".BPM"):
                continue
            for name, offset, old_size in entries(archive, start):
                key = name.upper()
                if key in wanted:
                    found.add(key)
                    new = padded(wanted[key].read_bytes(), old_size, 16)
                    if new != archive[offset:offset + old_size]:
                        changes.setdefault(bpm, {})[name] = new
        missing = sorted(set(wanted) - found)
        if len(missing) == len(wanted):
            raise Stop("None of the selected files exist in DATA.BP. Check the folder "
                       "layout, for example models/<name>/NEKO/TORO.DVS.")
        for name in missing:
            print("Warning: skipped %s, the game has no file with that name." % name)

        total = sum(len(v) for v in changes.values())
        print("%d file(s) to replace in %d archive(s); %d already up to date."
              % (total, len(changes), len(found) - total))
        if dry_run or not changes:
            return None

        exe = bpar_program()
        out = work / "DATA.BP"
        staging = work / "files"
        shutil.copyfile(data_bp, out)

        # Insert into a small copy of each .BPM first, then put that .BPM into
        # DATA.BP. Much faster than rewriting the 400 MB archive for every file.
        done = 0
        new_bpms = {}
        for bpm, files in changes.items():
            start, size = bpms[bpm]
            small = work / bpm
            small.write_bytes(archive[start:start + size])
            for name, new in files.items():
                stage(staging, name, new)
                run_bpar(exe, small, name, staging)
                done += 1
                if done % 25 == 0 or done == total:
                    print("  %d/%d" % (done, total))
            new_bpms[bpm] = padded(small.read_bytes(), size, 2048)
            stage(staging, bpm, new_bpms[bpm])
            print("Writing %s into DATA.BP..." % bpm)
            run_bpar(exe, out, bpm, staging)

        print("Checking the new DATA.BP...")
        verify(archive, out, changes)
        return out
    finally:
        archive.close()


def verify(old, new_path, changes):
    """Every file must be either the replacement or byte-for-byte unchanged."""
    new = map_archive(new_path)
    try:
        before = list(entries(old))
        after = list(entries(new))
        if [e[0] for e in before] != [e[0] for e in after]:
            raise Stop("Check failed: the list of archives in DATA.BP changed.")
        for (bpm, a, a_size), (_, b, b_size) in zip(before, after):
            if bpm not in changes:
                if old[a:a + a_size] != new[b:b + b_size]:
                    raise Stop("Check failed: %s was damaged. DATA.BP was not changed." % bpm)
                continue
            old_files = list(entries(old, a))
            new_files = list(entries(new, b))
            if [e[0] for e in old_files] != [e[0] for e in new_files]:
                raise Stop("Check failed: the file list in %s changed." % bpm)
            for (name, x, x_size), (_, y, y_size) in zip(old_files, new_files):
                expected = changes[bpm].get(name)
                if expected is None:
                    expected = old[x:x + x_size]
                if new[y:y + y_size] != expected:
                    raise Stop("Check failed: %s is wrong. DATA.BP was not changed." % name)
    finally:
        new.close()


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Insert character models into a built game.")
    ap.add_argument("models", nargs="*", help="folder names inside models/")
    ap.add_argument("--list", action="store_true", help="show the available models")
    ap.add_argument("--dry-run", action="store_true", help="check everything, change nothing")
    ap.add_argument("--build", type=Path, default=ROOT / "build", help="built game folder")
    ap.add_argument("--models-dir", type=Path, default=ROOT / "models")
    args = ap.parse_args()

    models = find_models(args.models_dir)
    if args.list:
        for m in models:
            print("%-18s name %-8s replaces %-8s (%d files)" % (
                m.id, m.name(), ", ".join(NAME_SLOTS[c][0] for c in m.characters()),
                len(m.files)))
        return

    chosen = choose(models, args.models)
    if not chosen:
        print("Nothing selected.")
        return
    writes = plan_names(chosen)

    game = args.build / "PSP_GAME"
    data_bp = game / "USRDIR" / "data" / "DATA.BP"
    boot = game / "SYSDIR" / "BOOT.BIN"
    if not data_bp.is_file() or not boot.is_file():
        raise Stop("No built game in %s. Run build.cmd or build.sh first." % args.build)
    copies = plan_title_copies(chosen, game_files(data_bp))
    check_conflicts(chosen)
    # The Windows build also copies BOOT.BIN to EBOOT.BIN, which is what the game runs
    boots = [p for p in (boot, boot.with_name("EBOOT.BIN")) if p.is_file()]
    patched_boots = [(p, patch_boot(p, writes)) for p in boots]

    if copies:
        print("%s %d file(s) into %s folders for the title screen."
              % ("Would copy" if args.dry_run else "Copying", len(copies), TITLE))
    if not args.dry_run:
        for source, copy in copies:
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, copy)
    with tempfile.TemporaryDirectory(prefix="models-", dir=str(data_bp.parent)) as tmp:
        new_archive = insert(chosen, data_bp, Path(tmp), args.dry_run)
        if args.dry_run:
            for _, _, text in writes:
                print("Would rename " + text)
            print("Dry run: nothing was changed.")
            return
        if new_archive:
            os.replace(new_archive, data_bp)
    for path, data in patched_boots:
        path.write_bytes(data)
    for _, _, text in writes:
        print("Renamed " + text)
    print("Done.")


if __name__ == "__main__":
    try:
        main()
    except Stop as error:
        sys.exit("STOPPED: %s" % error)
    except PermissionError as error:
        sys.exit("STOPPED: could not write %s. Close PPSSPP and try again." % error.filename)
