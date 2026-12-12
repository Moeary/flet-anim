"""FletAnim local diagnostics and animation preview."""

import argparse
import json
import os
import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__, available
from .samples import SAMPLES, sample
from .spine.runtime import LIBRARY, PINS, runtime_dir


def doctor():
    deps = {}
    for name in (
        "flet",
        "Pillow",
        "flet-desktop",
        "glfw",
        "PyOpenGL",
        "numpy",
        "live2d-py",
        "rlottie-python",
    ):
        try:
            deps[name] = version(name)
        except PackageNotFoundError:
            deps[name] = None
    return {
        "flet-anim": __version__,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "packages": deps,
        "spine": {
            family: str(runtime_dir(family) / LIBRARY)
            if (runtime_dir(family) / LIBRARY).is_file()
            else None
            for family in PINS
        },
        "bundled_samples": list(SAMPLES),
        "backend_dependencies": {
            name: available(name)
            for name in ("live2d", "spine", "lottie", "aseprite", "dragonbones")
        },
    }


def main():
    parser = argparse.ArgumentParser(prog="flet-anim", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    diag = commands.add_parser("doctor", help="Show installed packages and native runtimes")
    diag.add_argument(
        "--probe",
        action="store_true",
        help="Test real renderer initialization in isolated processes",
    )
    diag.add_argument(
        "--strict", action="store_true", help="Probe and fail if any backend is unavailable"
    )
    if sys.argv[1:2] == ["build-live2d"]:
        from .live2d.build import main as build_live2d

        return build_live2d(sys.argv[2:])
    commands.add_parser("build-live2d", help="Build a local compatibility SDK on macOS or Linux")
    commands.add_parser("samples", help="List included example files")
    for name in ("play", "inspect"):
        cmd = commands.add_parser(name)
        cmd.add_argument("src", type=Path, nargs="?")
        cmd.add_argument("--sample", choices=list(SAMPLES), default="aseprite")
        cmd.add_argument("--atlas", type=Path)
        cmd.add_argument("--kind", default="auto")
    if sys.argv[1:2] == ["build-spine"]:
        from .spine.build import main as build

        return build(sys.argv[2:])
    commands.add_parser("build-spine", help="Build a local Spine runtime. Try build-spine --help")
    args = parser.parse_args()
    if args.cmd == "doctor":
        report = doctor()
        if args.probe or args.strict:
            import asyncio

            from .diagnostics import probe

            report["probes"] = asyncio.run(probe())
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if args.strict and any(
            item["status"] not in {"rendered", "initialized"} for item in report["probes"].values()
        ):
            raise SystemExit(1)
        return
    if args.cmd == "samples":
        for k in SAMPLES:
            print(k, sample(k))
        return

    import flet as ft

    from . import Player, Rive, detect

    source = args.src or sample(args.sample)
    kind = detect(source) if args.kind == "auto" else args.kind
    options = {"atlas": args.atlas} if args.atlas else {}
    if args.cmd == "inspect":
        import asyncio

        async def inspect():
            ctrl = Player(source, kind=kind, **options)
            if isinstance(ctrl, Rive):
                return {"kind": "rive", "renderer": "Flutter"}
            async with ctrl.session() as s:
                return {"kind": kind, **s.info}

        print(json.dumps(asyncio.run(inspect()), ensure_ascii=False, indent=2))
        return

    if kind == "rive" and sys.platform == "linux":
        os.environ.setdefault("FLET_DESKTOP_FLAVOR", "full")

    def app(page):
        page.title = "FletAnim"
        status = ft.Text(source.name)

        def error(e):
            status.value = e.data
            page.update()

        if kind != "rive":
            options["on_error"] = error
        player = Player(source, kind=kind, **options)
        page.add(
            status,
            player,
            ft.Row(
                [
                    ft.Button("Play", on_click=lambda e: player.play()),
                    ft.Button("Pause", on_click=lambda e: player.pause()),
                    ft.Button("Restart", on_click=lambda e: player.restart()),
                ]
            ),
        )

    ft.run(app)


if __name__ == "__main__":
    main()
