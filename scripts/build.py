"""Build one portable Python distribution and an optional local runtime wheel."""

import argparse
import hashlib
import runpy
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from release_files import DIST, MAIN_WHEEL, ROOT, SDIST, VERSION, runtime_wheel

NATIVE = (".dll", ".so", ".dylib", ".pyd", ".a", ".lib", ".exe")
PRIVATE = (".moc", ".moc3", ".lpk", ".wpk", ".iso", ".qcow2", ".pem", ".key", ".log")


def check_paths(names):
    for name in names:
        path = PurePosixPath(name)
        if (
            path.suffix.lower() in PRIVATE
            or path.is_absolute()
            or set(path.parts) & {"..", ".native", ".local", ".pixi", "flutter", "__pycache__"}
        ):
            raise ValueError(f"Unintended distribution member {name}")


def check_main(path):
    with zipfile.ZipFile(path) as z:
        if z.testzip() or len(z.namelist()) != len(set(z.namelist())):
            raise RuntimeError(f"Invalid zip members in {path.name}")
        check_paths(z.namelist())
        for name in (
            "flet_anim/__init__.py",
            "flet_anim/pet/__init__.py",
            "flet_anim/pet/_win32.py",
            "flet_anim/pet/_x11.py",
            "flet_anim/pet/_flet.py",
            "flet_anim/catalog.py",
            "flet_anim/model.py",
            "flet_anim/_assets.py",
            "flet_anim/browser.py",
            "flet_anim/widgets.py",
            "flet_anim/behavior.py",
            "flet_anim/desktop.py",
            "flet_anim/core/_egl.py",
            "flet_anim/pet/manager.py",
            "flet_anim/pet/controller.py",
            "flet_anim/pet/_profile.py",
            "flet_anim/spine/native/bridge.cpp",
            "flet_anim/spine/native/CMakeLists.txt",
            "flet_anim/py.typed",
            "flet_anim/_samples/lumi/lumi.json",
            "flet_anim/_samples/formats/orbit.riv",
            "flet_anim/_samples/formats/scout.aseprite",
            "flet_anim/THIRD_PARTY.md",
        ):
            z.getinfo(name)
        for entry in z.namelist():
            if entry.endswith(NATIVE) or not entry.startswith(
                ("flet_anim/", f"flet_anim-{VERSION}.dist-info/")
            ):
                raise RuntimeError(f"Foreign or native file in the base wheel: {entry}")
        return set(z.namelist())


def check_runtime(path, base_members):
    rt = runpy.run_path(str(ROOT / "src/flet_anim/spine/runtime.py"))
    prefix = f"flet_anim_spine_runtime/abi{rt['ABI']}"
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if z.testzip() or len(names) != len(z.namelist()) or names & base_members:
            raise RuntimeError("Duplicate, shared or corrupt paths in the runtime wheel")
        check_paths(names)
        expected = {"flet_anim_spine_runtime/__init__.py"}
        for family in rt["PINS"]:
            for name in (rt["LIBRARY"], "source.txt", "LICENSE.spine-runtimes"):
                expected.add(f"{prefix}/{family}/{name}")
            commit, sha = rt["PINS"][family]
            record = z.read(f"{prefix}/{family}/source.txt").decode("utf-8")
            if commit not in record or sha not in record:
                raise ValueError(f"Incorrect source provenance for Spine {family}")
            if not z.read(f"{prefix}/{family}/LICENSE.spine-runtimes").strip():
                raise ValueError(f"Empty Spine license for {family}")
        contents = {
            p for p in names if not p.startswith(f"flet_anim_spine_runtime-{VERSION}.dist-info/")
        }
        if contents != expected:
            raise ValueError(f"Unexpected runtime contents: {contents ^ expected}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", help="Also build the runtime wheel")
    args = parser.parse_args()
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as tmp:
        stage = Path(tmp)
        cmd = [sys.executable, "-m", "build", "--no-isolation", "--outdir", tmp]
        subprocess.run(cmd, cwd=ROOT, check=True)
        with tarfile.open(stage / SDIST.name) as t:
            check_paths(t.getnames())
            if any(name.endswith(NATIVE) for name in t.getnames()):
                raise RuntimeError("Native file in the source distribution")
        base_members = check_main(stage / MAIN_WHEEL.name)
        files = [MAIN_WHEEL, SDIST]
        if args.native:
            subprocess.run([*cmd, "--wheel"], cwd=ROOT / "runtime", check=True)
            files.append(runtime_wheel())
            check_runtime(stage / files[-1].name, base_members)
        checksums = []
        for dest in files:
            source = stage / dest.name
            checksums.append(hashlib.sha256(source.read_bytes()).hexdigest() + "  " + source.name)
            source.replace(dest)
        (DIST / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="ascii")
    print(f"Validated {len(files)} distinct FletAnim artifacts")


if __name__ == "__main__":
    main()
