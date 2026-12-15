"""Package and validate local Windows deliverables. No publication or uploads."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from release_files import (
    DIST,
    MAIN_WHEEL,
    ROOT,
    SDIST,
    STUDIO,
    VERSION,
    notices,
    runtime_wheel,
    verify_studio_payload,
    wheel_hashes,
)


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _check_certificate(archive, name, member):
    """Only the unchanged public CA bundle from the dependency wheel may be shipped."""
    if member != f"{name}/site-packages/certifi/cacert.pem":
        raise ValueError(f"Unrecognized certificate file: {member}")
    data = archive.read(member)
    if b"PRIVATE KEY" not in data and b"BEGIN CERTIFICATE" in data:
        for dependency in (DIST / "offline").glob("certifi-*.whl"):
            with zipfile.ZipFile(dependency) as source:
                if data == source.read("certifi/cacert.pem"):
                    return
    raise ValueError("Studio CA data does not match the verified certifi wheel")


def archive(directory, name):
    out = DIST / f"{name}.zip"
    bz = shutil.which("bz")
    with tempfile.TemporaryDirectory(prefix="fletanim-bundle-", dir=ROOT / "build") as temp:
        work = Path(temp).resolve()
        if work.parent != (ROOT / "build").resolve():
            raise RuntimeError("Unexpected archive stage")
        stage = work / name
        shutil.copytree(directory, stage, ignore=shutil.ignore_patterns("__pycache__"))
        if directory == STUDIO / "build/windows":
            notices(stage, include_guides=True)
        target = work / out.name
        if bz:
            subprocess.run(
                [bz, "c", "-l:5", target, name], cwd=work, check=True, stdout=subprocess.DEVNULL
            )
        else:
            shutil.make_archive(str(target.with_suffix("")), "zip", work, name)
        with zipfile.ZipFile(target) as z:
            names = z.namelist()
            if not names or z.testzip():
                raise RuntimeError(f"Corrupt archive {name}")
            for entry in names:
                if entry.lower().endswith(".pem"):
                    _check_certificate(z, name, entry)
                if (
                    not entry.startswith(name + "/")
                    or ".." in Path(entry).parts
                    or entry.lower().endswith(
                        (".moc3", ".lpk", ".wpk", ".moc", ".key", ".pfx", ".qcow2", ".iso")
                    )
                    or {".local", ".native", ".pixi"}.intersection(Path(entry).parts)
                ):
                    raise RuntimeError(f"Unexpected file in archive: {entry}")
        target.replace(out)
    print(out, out.stat().st_size, flush=True)
    return out


def verify(path, script):
    base = Path(tempfile.gettempdir()).resolve()
    with tempfile.TemporaryDirectory(prefix="动画 验证-", dir=base) as tmp:
        work = Path(tmp).resolve()
        if work.parent != base or not work.name.startswith("动画 验证-"):
            raise RuntimeError("Invalid test directory")
        bz = shutil.which("bz")
        if bz:
            subprocess.run(
                [bz, "x", "-y", f"-o:{work}", path], cwd=work, check=True, stdout=subprocess.DEVNULL
            )
        else:
            shutil.unpack_archive(path, work)
        target = work / path.stem
        if script == "check_windows.py":
            target = target / "flet_anim_studio.exe"
        subprocess.run(
            [sys.executable, ROOT / "scripts/tools" / script, target], check=True, timeout=480
        )


def main():
    v = VERSION
    desktop = STUDIO / "build/windows"
    if (
        not (desktop / "flet_anim_studio.exe").exists()
        or not (DIST / "offline/install.py").exists()
    ):
        raise SystemExit("Build the windows and offline targets first.")
    manifest = json.loads((desktop / "FLETANIM-BUILD.json").read_text(encoding="utf-8"))
    if manifest != {"version": VERSION, "wheels": wheel_hashes()}:
        raise RuntimeError("Studio was built with different wheels. Run pixi run windows.")
    for name, digest in wheel_hashes().items():
        if checksum(DIST / "offline" / name) != digest:
            raise RuntimeError("Offline kit has stale wheels. Run pixi run offline.")
    if (DIST / "offline" / "examples").exists():
        raise RuntimeError("Regenerate the kit without demo content")
    verify_studio_payload(desktop)
    studio = archive(desktop, f"FletAnim-Studio-{v}-win-x64")
    wheels = archive(DIST / "offline", f"FletAnim-Offline-{v}-win-x64")
    files = [MAIN_WHEEL, runtime_wheel(), SDIST, studio, wheels]
    (DIST / "SHA256SUMS").write_text(
        "".join(f"{checksum(p)}  {p.name}\n" for p in files), encoding="ascii"
    )
    if "--verify" in sys.argv:
        verify(studio, "check_windows.py")
        verify(wheels, "check_offline.py")


if __name__ == "__main__":
    main()
