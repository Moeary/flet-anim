"""Local release checks only. No credential or upload operations."""

import subprocess
import sys

from release_files import ROOT, runtime_wheel


def main():
    def run(*args):
        subprocess.run([sys.executable, *args], cwd=ROOT, check=True)

    run("-m", "mypy", "src/flet_anim")
    run("scripts/tools/build.py", "--native")
    run("scripts/tools/check_pypi.py")
    run("-m", "twine", "check", "--strict", runtime_wheel())
    run("scripts/tools/check_installation.py", "--desktop", *sys.argv[1:])
    run("scripts/tools/check_examples.py")


if __name__ == "__main__":
    main()
