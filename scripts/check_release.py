"""Local release checks only. No credential or upload operations."""

import subprocess
import sys

from release_files import MAIN_WHEEL, ROOT, SDIST, runtime_wheel


def main():
    def run(*args):
        subprocess.run([sys.executable, *args], cwd=ROOT, check=True)

    run("-m", "mypy", "src/flet_anim")
    run("scripts/build.py", "--native")
    run("-m", "twine", "check", "--strict", MAIN_WHEEL, SDIST, runtime_wheel())
    run("scripts/check_installation.py", "--desktop", *sys.argv[1:])
    run("scripts/check_examples.py")


if __name__ == "__main__":
    main()
