#!/bin/sh
# Doko Demo Issyo PSP English Translation Project - Linux / macOS build wrapper
set -e

baseDir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

py=""
for candidate in python3 python; do
  if command -v "$candidate" > /dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' > /dev/null 2>&1; then
    py=$candidate
    break
  fi
done

if [ -z "$py" ]; then
  printf 'Python 3.8 or newer is required. Install Python 3 and run this script again.\n' >&2
  exit 1
fi

exec "$py" "$baseDir/build.py" "$@"
