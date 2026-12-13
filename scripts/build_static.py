"""Build a local Pyodide website. Flet receives only a staged preview and optional inventory."""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path

from release_files import DIST, ROOT, VERSION

import flet_anim as anim

SITE = ROOT / "build" / "static-web"
NAME = f"FletAnim-Web-{VERSION}"


async def prepare(source, model=None, *, animation=None, duration=None, structure=False):
    src = model or anim.sample("spine")
    kind = anim.detect(src)
    if kind == "spine":
        player = anim.Spine(
            src,
            width=352,
            height=352,
            animation=animation,
            action=0 if not model and animation is None else None,
            fit=0.78,
        )
    elif kind == "live2d":
        if animation:
            raise ValueError("--animation selects a Spine track")
        player = anim.Live2D(src, width=352, height=352)
        if duration is None:
            duration = 3.0
    else:
        raise ValueError("Use a trusted local Spine skeleton or Live2D model settings file")
    await player.export(source / "preview.webp", duration=duration, fps=20, loop=True)
    if model is None or structure:
        data = player.inspect().to_dict()
        (source / "structure.json").write_text(
            json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8"
        )
    shutil.copyfile(ROOT / "examples/static_web.py", source / "main.py")


def verify(site, source, wheel):
    for filename in (
        "index.html",
        "assets/NOTICES",
        "pyodide/python_stdlib.zip",
        "python-worker.js",
    ):
        if not (site / filename).is_file():
            raise RuntimeError(f"Missing web asset: {filename}")
    with zipfile.ZipFile(site / "assets/app/app.zip") as app, zipfile.ZipFile(wheel) as package:
        expected = {"main.py", "preview.webp"}
        if (source / "structure.json").is_file():
            expected.add("structure.json")
        files = {n for n in app.namelist() if not n.endswith("/")}
        if {n for n in files if not n.startswith("__pypackages__/")} != expected:
            raise RuntimeError("Unexpected web application payload")
        for name in expected:
            if app.read(name) != (source / name).read_bytes():
                raise RuntimeError(f"Stale preview file: {name}")
        paths = (str(ROOT).encode(), ROOT.as_posix().encode(), ROOT.as_uri().encode())
        for n in files:
            payload = app.read(n)
            if any(path in payload for path in paths):
                raise RuntimeError(f"Workspace path found in {n}")
            if n.endswith(
                (
                    ".dll",
                    ".dylib",
                    ".exe",
                    ".pyd",
                    ".moc3",
                    ".moc",
                    ".lpk",
                    ".wpk",
                    "direct_url.json",
                )
            ) or (n.endswith(".so") and "wasm32-emscripten" not in n):
                raise RuntimeError(f"Unexpected native or machine-specific file: {n}")
        for n in package.namelist():
            if (
                n.startswith("flet_anim/")
                and n.endswith(".py")
                and app.read("__pypackages__/" + n) != package.read(n)
            ):
                raise RuntimeError(f"Flet did not use the current wheel: {n}")


def archive(site):
    DIST.mkdir(exist_ok=True)
    out = DIST / f"{NAME}.zip"
    with tempfile.TemporaryDirectory(dir=DIST) as work:
        candidate = Path(work) / out.name
        with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED) as output:
            for path in sorted(site.rglob("*")):
                # The Pyodide npm archive contains a Node command-line launcher.
                if not path.is_file() or path.name in {
                    "python.exe",
                    "python.bat",
                    "python",
                    ".last_build_id",
                }:
                    continue
                output.write(path, path.relative_to(site).as_posix())
        candidate.replace(out)
    with out.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    out.with_suffix(".zip.sha256").write_text(f"{digest}  {out.name}\n", encoding="ascii")
    print(f"Local static demo: {out}")


@contextmanager
def unpack_demo():
    target = DIST / f"{NAME}.zip"
    if not target.is_file():
        raise SystemExit("Create the demo first with pixi run --locked web-build")
    with target.open("rb") as data:
        digest = hashlib.file_digest(data, "sha256").hexdigest()
    if target.with_suffix(".zip.sha256").read_text("ascii").strip() != f"{digest}  {target.name}":
        raise RuntimeError("Static archive digest mismatch")
    with tempfile.TemporaryDirectory(prefix="FletAnim Web - ") as tmp:
        site = Path(tmp).resolve()
        with zipfile.ZipFile(target) as archive:
            for name in archive.namelist():
                if not (site / name).resolve().is_relative_to(site) or name.endswith(
                    (".bat", ".exe", ".dll", ".moc3", ".lpk")
                ):
                    raise RuntimeError(f"Unexpected archive member {name}")
            archive.extractall(site)
        yield site


def serve():
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    with unpack_demo() as site:
        handler = partial(SimpleHTTPRequestHandler, directory=str(site))
        with ThreadingHTTPServer(("127.0.0.1", 8551), handler) as server:
            print("Open http://127.0.0.1:8551/ in a browser. Press Ctrl+C to stop.", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


def build():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", type=Path, help="Render a trusted local model in a separate directory"
    )
    parser.add_argument("--animation", help="Spine animation to sample")
    parser.add_argument("--duration", type=float, help="Seconds of source animation")
    parser.add_argument(
        "--include-structure",
        action="store_true",
        help="Include readable IDs, paths and model metadata in the client download",
    )
    parser.add_argument(
        "--serve", action="store_true", help="Open the checked demo archive on loopback"
    )
    args = parser.parse_args()
    if args.serve:
        if args.model or args.animation or args.duration is not None or args.include_structure:
            parser.error("--serve only opens the built-in demo archive")
        serve()
        return
    flet = shutil.which("flet")
    if not flet:
        raise SystemExit("Run pixi run --locked web-build")
    SITE.parent.mkdir(exist_ok=True)
    # Keep personal previews out of the default demo and its distribution archive.
    stage = Path(tempfile.mkdtemp(prefix="preview-", dir=SITE.parent)) if args.model else SITE
    stage.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=stage) as tmp:
        source = Path(tmp) / "src"
        source.mkdir()
        site = stage / "site" if args.model else Path(tmp) / "site"
        asyncio.run(
            prepare(
                source,
                args.model,
                animation=args.animation,
                duration=args.duration,
                structure=args.include_structure,
            )
        )
        wheelhouse = stage / "wheels"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "build",
                "--no-isolation",
                "--wheel",
                "--outdir",
                str(wheelhouse),
            ],
            cwd=ROOT,
            check=True,
        )
        wheel = wheelhouse / f"flet_anim-{VERSION}-py3-none-any.whl"
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        (stage / "requirements.txt").write_text(
            f"flet==1.1.4\nflet-anim @ {wheel.as_uri()}\n# {digest}\n", encoding="utf8"
        )
        (stage / "pyproject.toml").write_text(
            f"""[project]
name="flet_anim_preview"
version="{VERSION}"
requires-python=">=3.14,<3.15"

[tool.flet]
product="FletAnim Preview"
org="dev.fletanim"
[tool.flet.app]
path="{source.relative_to(stage).as_posix()}"
""",
            encoding="utf8",
        )
        env = dict(
            os.environ,
            FLUTTER_SUPPRESS_ANALYTICS="true",
            DART_SUPPRESS_ANALYTICS="true",
            FLET_CLI_NO_RICH_OUTPUT="1",
        )
        subprocess.run(
            [
                flet,
                "build",
                "web",
                "--output",
                str(site),
                "--python-version",
                "3.14",
                "--no-compile-app",
                "--no-compile-packages",
                "--no-cdn",
                "--no-wasm",
                "--yes",
                "--cleanup-package-files",
                "bin/*.exe",
                "*.dist-info/direct_url.json",
                "--skip-flutter-doctor",
            ],
            check=True,
            cwd=stage,
            env=env,
        )
        verify(site, source, wheel)
        if args.model:
            print(f"Private preview: {site}")
        else:
            archive(site)


if __name__ == "__main__":
    build()
