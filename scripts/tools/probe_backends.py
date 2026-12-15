"""Probe every backend. Live2D needs Cubism Core, so it is optional unless REQUIRE_LIVE2D is set."""

import os
import subprocess
import sys

import flet_anim as anim
from flet_anim.diagnostics import DEFAULT_BACKENDS

if __name__ == "__main__":
    names = list(DEFAULT_BACKENDS)
    if not anim.available("live2d") and not os.getenv("REQUIRE_LIVE2D"):
        names.remove("live2d")
        print("Skipping Live2D:", anim.check_backend("live2d").message, file=sys.stderr)
    command = [sys.executable, "-m", "flet_anim", "doctor", "--probe", "--strict"]
    raise SystemExit(subprocess.run([*command, *(f"--backend={n}" for n in names)]).returncode)
