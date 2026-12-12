"""Build FletAnim wheels and inspect their contents. No upload step."""

import hashlib
import os
import runpy
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    native = "--native" in sys.argv
    env = dict(os.environ)
    env.pop("FLET_ANIM_BUNDLE_SPINE", None)
    with tempfile.TemporaryDirectory(dir=dist) as tmp:
        cmd = [sys.executable, "-m", "build", "--no-isolation", "--outdir", tmp]
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)
        if native:
            env["FLET_ANIM_BUNDLE_SPINE"] = "1"
            subprocess.run([*cmd, "--wheel"], cwd=ROOT, env=env, check=True)
        stage = Path(tmp)
        with tarfile.open(stage / f"flet_anim-{version}.tar.gz") as t:
            if any(
                Path(n).suffix in (".dll", ".so", ".dylib", ".pyd", ".moc", ".moc3", ".lpk", ".wpk")
                for n in t.getnames()
            ):
                raise RuntimeError("Native file in the source distribution")
        tags = runpy.run_path(str(ROOT / "src/flet_anim/spine/platforms.py"))
        for platform in ["any", tags["native_tag"]()] if native else ["any"]:
            with zipfile.ZipFile(stage / f"flet_anim-{version}-py3-none-{platform}.whl") as z:
                if z.testzip():
                    raise RuntimeError("Corrupt wheel")
                for name in (
                    "flet_anim/__init__.py",
                    "flet_anim/spine/native/bridge.cpp",
                    "flet_anim/spine/native/CMakeLists.txt",
                    "flet_anim/py.typed",
                    "flet_anim/_samples/lumi/lumi.json",
                    "flet_anim/_samples/formats/orbit.riv",
                    "flet_anim/_samples/formats/scout.aseprite",
                    "flet_anim/THIRD_PARTY.md",
                    "flutter/flet_rive/pubspec.yaml",
                    "flutter/flet_rive/LICENSE",
                ):
                    z.getinfo(name)
                if sum(n.endswith((".dll", ".so", ".dylib")) for n in z.namelist()) != (
                    4 if platform != "any" else 0
                ):
                    raise RuntimeError("Unexpected bundle contents")
                if any(
                    ".local/" in n or "examples/" in n or n.endswith(".moc3") for n in z.namelist()
                ):
                    raise RuntimeError("Unexpected assets in the wheel")
        checksums = []
        for f in sorted(stage.iterdir()):
            checksums.append(hashlib.sha256(f.read_bytes()).hexdigest() + "  " + f.name)
            f.replace(dist / f.name)
        (dist / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="ascii")
    print(f"Validated {len(checksums)} FletAnim artifacts")


if __name__ == "__main__":
    main()
