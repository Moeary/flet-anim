"""Package and validate local Windows deliverables. No publication or uploads."""

import hashlib
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive(directory, name):
    out = DIST / f"{name}.zip"
    bz = shutil.which("bz")
    with tempfile.TemporaryDirectory(prefix="fletanim-bundle-", dir=ROOT / "build") as temp:
        work = Path(temp).resolve()
        if work.parent != (ROOT / "build").resolve():
            raise RuntimeError("Unexpected archive stage")
        stage = work / name
        shutil.copytree(directory, stage, ignore=shutil.ignore_patterns("__pycache__"))
        for filename in ("THIRD_PARTY.md", "README.zh-CN.md", "CHANGELOG.md", "README.md"):
            shutil.copy2(ROOT / filename, stage / filename)
        shutil.copytree(ROOT / "docs", stage / "docs", dirs_exist_ok=True)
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
                if (
                    not entry.startswith(name + "/")
                    or ".." in Path(entry).parts
                    or entry.endswith((".moc3", ".lpk", ".wpk", ".moc"))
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
        subprocess.run([sys.executable, ROOT / "scripts" / script, target], check=True, timeout=480)


def main():
    v = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    desktop = ROOT / "build/desktop/build/windows"
    if (
        not (desktop / "flet_anim_studio.exe").exists()
        or not (DIST / "offline/install.py").exists()
    ):
        raise SystemExit("Build the windows and offline targets first.")
    studio = archive(desktop, f"FletAnim-Studio-{v}-win-x64")
    wheels = archive(DIST / "offline", f"FletAnim-Offline-{v}-win-x64")
    files = [p for p in sorted(DIST.glob("flet_anim-*")) if p.is_file()] + [studio, wheels]
    (DIST / "SHA256SUMS").write_text(
        "".join(f"{checksum(p)}  {p.name}\n" for p in files), encoding="ascii"
    )
    if "--verify" in sys.argv:
        verify(studio, "check_windows.py")
        verify(wheels, "check_offline.py")


if __name__ == "__main__":
    main()
