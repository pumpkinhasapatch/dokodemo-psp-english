#!/bin/sh
# Stop when a command returns a non zero status
set -e

# Doko Demo Issyo PSP English Translation Project - Linux build script
# Copyright (C) 2024 PumpkinhasaPatch <https://github.com/pumpkinhasapatch>

# Change to the directory where this script is stored so every relative path
# below works no matter where the script was started from
baseDir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$baseDir"

# Optional ISO path. If omitted, look for an .iso in the project folder,
# otherwise use the game files already in build/.
iso=${1:-}

# MD5 hash from an original Doko Demo Issyo PSP ISO http://redump.org/disc/39834/
expectedhash=a7d8ff8050ac0d1fd6b0d5970eecbd8d

# Compare a game ISO against the checksum of an original, unmodified disc image.
# Returns 0 when the build may continue, 1 when the user wants to stop.
verify_iso() {
  printf 'Checking %s...\n' "$1"

  if "$py" scripts/iso_extract.py "$1" --md5 "$expectedhash"; then
    echo "Checksum is correct"
    echo " "
    return 0
  fi

  echo "The ISO file was found but the checksum is incorrect."
  echo "You may have the wrong game or a modified ISO that was already run through the patcher."
  printf 'Make sure %s is an original, unmodified copy of Doko Demo Issyo for PSP.\n' "$1"
  echo "Other games like Doko Demo Issyo: Rettsu Gakkou or Doko Demo Issyo for PS1 are not supported."
  echo " "

  # Only ask when the script is run interactively, otherwise stop
  if [ -t 0 ]; then
    printf 'Continue anyway? (may cause errors) [y/n] '
    read -r yn
    echo " "
    case "$yn" in
      [Yy]*) return 0 ;;
    esac
  fi

  return 1
}

echo ========================================================
echo "     ~ Doko Demo Issyo PSP Patcher (Shell script) ~"
echo https://github.com/pumpkinhasapatch/dokodemo-psp-english
echo ========================================================
echo ""


if [ ! -d build ]; then mkdir build; fi
if [ ! -d extract ]; then mkdir extract; fi
if [ ! -d insert ]; then mkdir insert; fi
if [ ! -d patches ]; then mkdir patches; fi
if [ ! -d textures ]; then mkdir textures; fi

error=0
echo Checking for required programs...

# Report a missing program and tell the user how to install it.
missing_program() {
  printf '%s was not found. %s\n' "$1" "$2"
  echo " "
  error=1
}

# Python 3.8+ (standard library only) runs every step of the build
py=""
for candidate in python3 python; do
  if command -v "$candidate" > /dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' > /dev/null 2>&1; then
    py=$candidate
    break
  fi
done
if [ -z "$py" ]; then
  missing_program "Python 3.8 or newer" "It runs the build scripts (standard library only). Install it using 'sudo apt install python3' or your package manager."
fi

# Stop before touching the build folder if Python 3.8+ is missing.
# Use a POSIX-compatible numeric comparison because this script runs with sh.
if [ "$error" -eq 1 ]; then
  echo "Some required programs are missing. Please install them and run the build script again."
  exit 1
fi

# Look for a game ISO in the project folder when none was passed in
if [ -z "$iso" ]; then
  for found_iso in ./*.iso; do
    [ -f "$found_iso" ] || continue
    iso=$found_iso
    break
  done
fi

if [ -z "$iso" ]; then
  echo Command argument is empty. Use a Dokodemo UMD .iso file with './build.sh path/to/ddipsp.iso' or extract it to the 'build' folder to apply game patches.
  echo " "

  if [ ! -f ./build/PSP_GAME/USRDIR/data/DATA.BP ]; then
    echo "Game files are missing from the 'build' folder or are not from Doko Demo Issyo."
    echo "Please extract your game ISO and place the PSP_GAME folder and UMD_DATA.BIN inside the 'build' folder."
    echo "You can use PeaZip, 7-Zip, Windows Explorer and many other programs to open or extract an ISO."
    echo "Note that some Linux software extracts the game with lowercase file names which will not work."
    echo " "
    exit 1
  else
    echo Patching on top of existing build folder. You should delete the build folder first if your game is corrupted.
  fi
elif [ -f "$iso" ]; then
  # Stop if the ISO is not an original, unmodified copy of the game
  if ! verify_iso "$iso"; then
    exit 1
  fi

  # Clear the folder from previous builds so old or corrupted game files
  # are never patched twice
  echo Clearing the build folder from previous builds
  rm -rf build
  mkdir build

  echo Trying to extract game into build folder
  # Extract from the project directory so both relative and absolute ISO paths work
  # Quote the path to preserve spaces in filenames
  "$py" scripts/iso_extract.py "$iso" -o build --overwrite
else
  printf 'ISO file not found: %s\n' "$iso" >&2
  exit 1
fi

# # Verify the expected game files before modifying the extracted build
for file in \
  build/PSP_GAME/USRDIR/data/DATA.BP \
  build/PSP_GAME/SYSDIR/BOOT.BIN \
  build/PSP_GAME/PARAM.SFO
do
  if [ ! -f "$file" ]; then
    printf 'Required game file is missing: %s\n' "$file" >&2
    exit 1
  fi
done

echo All checks passed successfully.
echo " "

# Replace game artwork that appears on the XMB/PPSSPP menu.
# -f overwrites the original files extracted from the game ISO.
echo Replacing game icon...
cp -f xmb/ICON0.png build/PSP_GAME/ICON0.PNG
cp -f xmb/PIC0.png build/PSP_GAME/PIC0.PNG
# Animated game icon made with PSMF Stream Composer Suite
cp -f xmb/ICON1.PMF build/PSP_GAME/ICON1.PMF

echo Apply IME patch
"$py" scripts/armips_patch.py --base-dir build/PSP_GAME/SYSDIR patches/ime/boot_ime_patch.asm
mv -f build/PSP_GAME/SYSDIR/BOOT.patched.BIN build/PSP_GAME/SYSDIR/BOOT.BIN
"$py" scripts/bpar_tool.py inject build/PSP_GAME/USRDIR/data/DATA.BP \
  --map 'patches/ime/GUI/DIC/NJBASE.A=GUI\DIC\NJBASE.A' \
  --map 'patches/ime/GUI/DIC/NJLEARN.A=GUI\DIC\NJLEARN.A' \
  --deep

echo Writing patches/boot.txt to build/PSP_GAME/SYSDIR/BOOT.BIN...
"$py" scripts/atlas_patch.py build/PSP_GAME/SYSDIR/BOOT.BIN patches/boot.txt

# Write the build date into the game title shown on the XMB/PPSSPP menu.
echo Writing build date to build/PSP_GAME/PARAM.SFO...
"$py" scripts/atlas_patch.py build/PSP_GAME/PARAM.SFO --param-sfo

# Replace EBOOT.BIN (encrypted boot) to make the game launch our modified BOOT.BIN.
cp -f build/PSP_GAME/SYSDIR/BOOT.BIN build/PSP_GAME/SYSDIR/EBOOT.BIN

# Check the source files in /extract, since /insert contains working copies
# that are overwritten before applying the text patches
if [ ! -f ./extract/NEKO.KSC ] ||
   [ ! -f ./extract/ROBO.KSC ] ||
   [ ! -f ./extract/USAGI.KSC ] ||
   [ ! -f ./extract/INU.KSC ] ||
   [ ! -f ./extract/KAERU.KSC ]; then
  echo Extracting original KSC/DIC files from DATA.BP...
  "$py" scripts/bpar_tool.py extract build/PSP_GAME/USRDIR/data/DATA.BP \
    -o extract --deep --bpm "KS*.BPM"
fi

# Copy original KSC and DIC files to insert folder
rm -rf insert
mkdir insert
cp -f ./extract/*.KSC ./insert
cp -f ./extract/*.DIC ./insert

# Patch KSC files in insert folder

for name in NEKO ROBO USAGI INU KAERU; do
  case "$name" in
    NEKO)   patch=toro ;;
    ROBO)   patch=suzuki ;;
    USAGI)  patch=jun ;;
    INU)    patch=pierre ;;
    KAERU)  patch=ricky ;;
  esac

  for patch_file in "patches/$patch"*.txt; do
    [ -f "$patch_file" ] || continue
    # Dictionary patches (e.g. toro_dictionary.txt) write to the .DIC word list
    case "$patch_file" in
      "patches/${patch}_dictionary.txt") target="insert/$name.DIC" ;;
      *)                                 target="insert/$name.KSC" ;;
    esac
    echo "Applying $patch_file to $target..."
    "$py" scripts/atlas_patch.py "$target" "$patch_file" || exit 1
  done
done

echo "Writing patched KSC/DIC files to build/PSP_GAME/USRDIR/data/DATA.BP..."
"$py" scripts/bpar_tool.py inject build/PSP_GAME/USRDIR/data/DATA.BP \
  --from-dir insert --glob "*.KSC" --glob "*.DIC" --deep

gim_tmp=$(mktemp -d)
trap 'rm -rf "$gim_tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo Converting .png textures to .GIM format...
"$py" scripts/png_to_gim.py --batch-dir textures --out-dir "$gim_tmp"

echo Inserting GIM textures...
"$py" scripts/bpar_tool.py inject build/PSP_GAME/USRDIR/data/DATA.BP \
  --from-dir "$gim_tmp" --deep

rm -rf "$gim_tmp"
trap - EXIT INT TERM

# Long text pool, 16-character typed words and the extra Toro translations
# (Atlas cannot make a line longer than the Japanese original)
echo Applying long text and the typed-word limit...
"$py" "$baseDir/scripts/pool_build.py" || {
  echo "scripts/pool_build.py failed, see the message above. If PPSSPP is open, close it and run this script again."
  exit 1
}

echo All done! Check for any errors above, then find your patched Doko Demo Issyo game files in the build folder.

# If PPSSPP is installed, try to start the patched game from the build folder
ppsspp=""
for emulator in PPSSPPSDL PPSSPPQt ppsspp ppsspp-sdl ppsspp-qt; do
  if command -v "$emulator" > /dev/null 2>&1; then
    ppsspp=$emulator
    break
  fi
done

if [ -n "$ppsspp" ]; then
  echo Starting the game in PPSSPP...
  "$ppsspp" "$baseDir/build" &
elif command -v flatpak > /dev/null 2>&1 &&
     flatpak info org.ppsspp.PPSSPP > /dev/null 2>&1; then
  echo Starting the game in PPSSPP...
  # Pass the build folder as a plain path and grant the sandbox access to it.
  # --file-forwarding cannot be used here because the document portal only
  # forwards single files and fails on a folder with "Invalid fd passed".
  # Hide the emulator log so it does not flood the build output.
  flatpak run --filesystem="$baseDir/build" org.ppsspp.PPSSPP \
    "$baseDir/build" > /dev/null 2>&1 &
fi
