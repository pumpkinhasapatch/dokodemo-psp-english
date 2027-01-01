"""The one place in these scripts that starts another program.

pool_build.py and make_pool_test.py use it to run this project's own tools (bpar, ksc_pool.py).
It always runs an argument list (never a shell), and refuses anything that is not
the running Python, `sh`, `wine` (only to run a program inside tools/), `pngquant`
from the system PATH, or a program inside this project's tools/ or scripts/ folder.
"""
import os
import subprocess  # nosec B404 - the only subprocess use in these scripts, argument lists only, no shell

PIPE = subprocess.PIPE
STDOUT = subprocess.STDOUT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ALLOWED_DIRS = tuple(os.path.join(ROOT, d) + os.sep for d in ("tools", "scripts"))


def _check(args):
    if not args or not all(isinstance(a, str) for a in args):
        raise ValueError("run_tool needs a list of strings")
    import sys
    exe = args[0]
    ok = exe in (sys.executable, "sh", "wine", "pngquant") or os.path.abspath(exe).startswith(_ALLOWED_DIRS)
    if not ok:
        raise ValueError(f"run_tool will not start {exe!r}: not Python, sh, wine, pngquant, or a program in tools/ or scripts/")
    if exe in ("sh", "wine") and not (len(args) > 1 and os.path.abspath(args[1]).startswith(_ALLOWED_DIRS)):
        raise ValueError(f"run_tool only runs {exe} on a program inside tools/ or scripts/")


def run(args, **kw):
    """subprocess.run(args, **kw) for a checked argument list. Never uses a shell."""
    args = [str(a) for a in args]
    _check(args)
    kw.pop("shell", None)
    return subprocess.run(args, shell=False, **kw)  # nosec B603 - checked above  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
