"""The one place in these scripts that starts another program.

pool_build.py and make_pool_test.py use run() to run this project's own scripts
(ksc_pool.py), and build.py uses launch_ppsspp() to open the finished build in
PPSSPP if installed. Every call passes an argument list with shell=False.
"""
import os
import shutil
import subprocess  # nosec B404 - the only subprocess use in these scripts, argument lists only, no shell
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ALLOWED_DIRS = (os.path.join(ROOT, "scripts") + os.sep,)
_PPSSPP_EXES = {
    "PPSSPPWindows64.exe", "PPSSPPWindows.exe", "PPSSPPSDL.exe",
    "PPSSPPSDL", "PPSSPPQt", "ppsspp", "ppsspp-sdl", "ppsspp-qt",
}


def _is_allowed_ppsspp(args):
    exe = args[0]
    if not os.path.isabs(exe):
        return False
    base = os.path.basename(exe)
    if base in _PPSSPP_EXES:
        return True
    return base == "flatpak" and "org.ppsspp.PPSSPP" in args[1:]


def _check(args):
    if not args or not all(isinstance(a, str) for a in args):
        raise ValueError("run_tool needs a list of strings")
    exe = args[0]
    ok = (
        exe == sys.executable
        or os.path.abspath(exe).startswith(_ALLOWED_DIRS)
        or _is_allowed_ppsspp(args)
    )
    if not ok:
        raise ValueError(f"run_tool will not start {exe!r}: not Python, PPSSPP, or a program in scripts/")


def run(args, **kw):
    """subprocess.run(args, **kw) for a checked argument list. Never uses a shell."""
    args = [str(a) for a in args]
    _check(args)
    kw.pop("shell", None)
    return subprocess.run(args, shell=False, **kw)  # nosec B603 - checked above  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit


def _find_ppsspp():
    if os.name == "nt":
        candidates = (
            r"C:\Program Files\PPSSPP\PPSSPPWindows64.exe",
            r"C:\Program Files\PPSSPP\PPSSPPWindows.exe",
        )
        for path in candidates:
            if os.path.isfile(path):
                return [path]
        for name in ("PPSSPPWindows64", "PPSSPPWindows", "PPSSPPSDL"):
            found = shutil.which(name)
            if found:
                return [found]
        return None

    for name in ("PPSSPPSDL", "PPSSPPQt", "ppsspp", "ppsspp-sdl", "ppsspp-qt"):
        found = shutil.which(name)
        if found:
            return [found]

    mac_app = "/Applications/PPSSPPSDL.app/Contents/MacOS/PPSSPPSDL"
    if os.path.isfile(mac_app):
        return [mac_app]

    flatpak = shutil.which("flatpak")
    if flatpak:
        probe = run(
            [flatpak, "info", "org.ppsspp.PPSSPP"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if probe.returncode == 0:
            return [flatpak, "run"]
    return None


def launch_ppsspp(build_dir):
    """Launch PPSSPP with build_dir if installed. Returns True if started."""
    cmd = _find_ppsspp()
    if not cmd:
        return False
    target = os.path.abspath(os.fspath(build_dir))
    print("Starting the game in PPSSPP...")
    if len(cmd) == 2 and cmd[1] == "run":
        run(
            [cmd[0], "run", f"--filesystem={target}", "org.ppsspp.PPSSPP", target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        run([cmd[0], target], check=False)
    return True
