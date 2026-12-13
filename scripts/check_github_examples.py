"""Fetch a small pinned subset with gh. Never execute downloaded code in this step."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    with tempfile.TemporaryDirectory(prefix="flet-anim-github-") as tmp:
        root = Path(tmp) / "selected"
        command = [sys.executable, "-I", "-X", "utf8", "-m", "flet_anim", "examples"]

        def fetch(name, env=None):
            subprocess.run(
                [*command, "fetch", name, "--github-auth", "--dest", str(root)],
                check=True,
                env=env,
                cwd=tmp,
                timeout=180,
            )

        fetch("minimal")
        assert {p.name for p in root.iterdir()} == {"minimal.py"}
        fetch("actions")
        assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == {
            "minimal.py",
            "actions.py",
            "lumi/lumi.json",
            "lumi/lumi.atlas",
            "lumi/lumi.png",
        }
        # A cache hit must work with neither the CLI nor a token.
        offline = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
        offline["PATH"] = ""
        fetch("actions", env=offline)
        status = json.loads(
            subprocess.check_output(
                [*command, "list", "--root", str(root)], env=offline, cwd=tmp, timeout=60
            )
        )
        assert not status["changed"]
        for name, component in status["components"].items():
            assert component["ready"] == (name in {"minimal", "actions", "spine"})
        print(f"GitHub {status['revision']}: 5 files verified, offline cache OK")


if __name__ == "__main__":
    main()
