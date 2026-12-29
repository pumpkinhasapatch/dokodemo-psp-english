#!/bin/sh
# Doko Demo Issyo PSP English Translation Project - Linux/macOS build script
# Copyright (C) 2024 PumpkinhasaPatch <https://github.com/pumpkinhasapatch>
#
# The real build script is build.py (Python 3.8 or newer), shared with Windows.
# This file only finds Python and starts it, so './build.sh [game.iso]' keeps working.
# Extra arguments are passed on, for example: ./build.sh game.iso --skip-textures

baseDir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$baseDir" || exit 1

for candidate in python3 python; do
  if command -v "$candidate" > /dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' > /dev/null 2>&1; then
    exec "$candidate" "$baseDir/build.py" "$@"
  fi
done

echo "Python 3.8 or newer was not found. It runs the build script (build.py)."
echo "Install it using 'sudo apt install python3' or your package manager."
exit 1
