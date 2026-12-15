"""Pin the curated examples to an existing local commit. Never pushes or fetches."""

import hashlib
import json
import subprocess
from pathlib import Path

from flet_anim.examples import _ALL, _canonical

ROOT = Path(__file__).resolve().parents[2]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main():
    revision = git("log", "-1", "--format=%H", "HEAD", "--", "examples").decode("ascii").strip()
    if len(revision) != 40:
        raise RuntimeError("Commit the examples before pinning")
    files = {}
    for name in _ALL:
        relative = f"examples/{name}"
        data = git("show", f"{revision}:{relative}")
        if data != _canonical(name, (ROOT / relative).read_bytes()):
            raise RuntimeError(f"Uncommitted or noncanonical file: {relative}")
        files[name] = [len(data), hashlib.sha256(data).hexdigest()]
    manifest = ROOT / "src/flet_anim/_examples.json"
    manifest.write_text(
        json.dumps({"revision": revision, "files": files}, sort_keys=True, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )
    print(f"Pinned {len(files)} source files to {revision}")


if __name__ == "__main__":
    main()
