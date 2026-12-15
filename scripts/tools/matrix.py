"""Run the same source against each locked Pixi Python environment."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    env = dict(os.environ)
    env.pop("REQUIRE_SPINE", None)
    # Avoid inheriting a parent's Python search path while changing environments.
    env.pop("PYTHONPATH", None)
    failed = []
    for name in ("py311", "py312", "default", "py314", "py315", "lite", "minimum"):
        full = name not in ("lite", "minimum")
        test_env = dict(env, REQUIRE_SPINE="1") if full else env
        cmd = ["pixi", "run", "--locked", "-e", name, "python"]
        print(f"\n=== {name} ===", flush=True)
        subprocess.run(cmd + ["--version"], cwd=ROOT, env=env, check=True)
        if subprocess.run(cmd + ["-m", "pytest", "-q"], cwd=ROOT, env=test_env).returncode:
            failed.append(name)
            continue
        if full and "--desktop" in sys.argv:
            for script in ("scripts/tools/desktop_smoke.py", "examples/gallery_check.py"):
                if subprocess.run(cmd + [script], cwd=ROOT, env=env, timeout=130).returncode:
                    failed.append(name)
                    break
    if failed:
        raise SystemExit("Failed environments: " + ", ".join(failed))


if __name__ == "__main__":
    main()
