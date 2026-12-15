"""FletAnim local diagnostics and animation preview."""

import argparse
import io
import json
import math
import os
import platform
import sys
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__, check_backend, probe, run_desktop
from .diagnostics import DEFAULT_BACKENDS, PROBE_BACKENDS
from .samples import SAMPLES, examples_dir, sample
from .spine.runtime import LIBRARY, PINS, runtime_dir


def doctor(backends=DEFAULT_BACKENDS, family="4.2"):
    checks = {
        kind: check_backend(
            "lottie" if kind in ("dotlottie", "tgs") else kind,
            family=family if kind == "spine" else None,
        )
        for kind in backends
    }
    deps: dict[str, str | None] = {}
    for name in (
        "flet",
        "Pillow",
        "flet-desktop",
        "flet-rive",
        "flet-anim-spine-runtime",
        "glfw",
        "PyOpenGL",
        "numpy",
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
        "bundled_samples": [],
        "local_samples": [name for name, rel in SAMPLES.items() if (examples_dir() / rel).exists()],
        "backend_dependencies": {name: check.ready for name, check in checks.items()},
        "checks": {name: asdict(check) for name, check in checks.items()},
    }


def _inventory(args, source: Path) -> None:
    from .inspection import inspect_model

    model = inspect_model(
        source, kind=args.kind, atlas=args.atlas, family=args.family, core=args.core
    )
    query = (args.search or "").strip()
    if args.tree:
        for row in model.tree(query):
            label = f"  {row.name}" if row.id != row.name else ""
            print(f"{'  ' * row.depth}{row.kind}  {row.id}{label}")
        return
    selected = any((args.bones, args.layers, args.parts, args.attachments, args.parameters))
    if not selected and not query and not args.bone and not args.part and not args.top_first:
        result = model.to_dict()
    else:
        result = {
            "kind": model.kind,
            "source": model.source,
            "version": model.version,
            "notes": model.notes,
        }
        layers = model.list_layers(query, bone=args.bone, part=args.part, top_first=args.top_first)
        if args.layers or not selected:
            result["layers"] = [asdict(layer) for layer in layers]
        if args.bones or (not selected and query and model.bones):
            result["bones"] = [asdict(b) for b in model.list_bones(query, root=args.bone)]
        if args.parts or (not selected and query and model.parts):
            result["parts"] = [asdict(p) for p in model.list_parts(query)]
        if args.attachments:
            slots = {item.id for item in model.list_layers(bone=args.bone)}
            result["attachments"] = [
                asdict(a)
                for a in model.attachments
                if a.slot in slots
                and any(
                    query.casefold() in s.casefold() for s in (a.slot, a.skin, a.name, a.path or "")
                )
            ]
        if args.parameters:
            result["parameters"] = [
                asdict(p)
                for p in model.parameters
                if any(query.casefold() in s.casefold() for s in (p.name, p.id, p.group or ""))
            ]
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))


def _action_options(args, src, kind):
    from . import list_actions

    choice = args.action if args.action is not None else args.action_key
    if choice is None:
        return {}
    if kind not in {"live2d", "spine"}:
        raise ValueError("Action indices apply to Live2D and Spine")
    try:
        motion = list_actions(src, kind=kind).resolve(choice).motion
    except (KeyError, IndexError) as exc:
        raise ValueError(f"Unknown action {choice!r}. List actions for this file first.") from exc
    return {"animation" if kind == "spine" else "motion": motion, "loop": True}


async def _pet(args):
    import asyncio

    from . import available, detect, summon

    default = "spine" if available("spine", family="4.2") else "aseprite"
    src = args.src or sample(args.sample or default)
    kind = detect(src) if args.kind == "auto" else args.kind
    player_options: dict = {}
    if kind == "spine":
        player_options.update(atlas=args.atlas, animation=args.animation, skin=args.skin)
    elif any((args.skin, args.animation, args.atlas)):
        raise ValueError("--skin, --animation and --atlas apply to Spine")
    if args.motion:
        if kind != "live2d":
            raise ValueError("--motion applies to Live2D")
        player_options.update(motion=(args.motion[0], int(args.motion[1])), loop=True)
    player_options.update(_action_options(args, src, kind))
    if args.seconds is not None and not (math.isfinite(args.seconds) and args.seconds > 0):
        raise ValueError("--seconds must be finite and positive")
    x, y = args.position or (None, None)
    async with await summon(
        src,
        kind=kind,
        width=args.size,
        height=args.size,
        fps=args.fps,
        mode=args.mode,
        backend=args.backend,
        scale=args.scale,
        opacity=args.opacity,
        x=x,
        y=y,
        mirror=args.mirror,
        click_through=args.click_through,
        draggable=not args.lock,
        **player_options,
    ) as pet:
        print(
            f"Pet ready ({pet.backend}, {pet.settings.mode}). Right-click or Ctrl+C to dismiss.",
            flush=True,
        )
        try:
            await asyncio.wait_for(pet.wait_closed(), args.seconds)
        except TimeoutError:
            return
        if pet.last_error:
            raise RuntimeError(pet.last_error)


def main():
    # Model names may not fit the encoding of a console. Escape them instead of stopping.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")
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
    diag.add_argument(
        "--backend",
        action="append",
        choices=PROBE_BACKENDS,
        help="Select one backend. Repeat for multiple checks.",
    )
    diag.add_argument(
        "--family", choices=tuple(PINS), help="Select a Spine family. Defaults to 4.2."
    )
    diag.add_argument("--timeout", type=float, default=30, help="Seconds per renderer request")
    if sys.argv[1:2] == ["build-live2d"]:
        from .live2d.build import main as build_live2d

        return build_live2d(sys.argv[2:])
    commands.add_parser("build-live2d", help="Build the local Live2D bridge")
    commands.add_parser("samples", help="Show local sample paths and missing components")
    examples = commands.add_parser(
        "examples", help="List, retrieve or run optional source examples"
    )
    parts = examples.add_subparsers(dest="operation", required=True)
    index = parts.add_parser("list", help="Show local components and source revision")
    fetch = parts.add_parser("fetch", help="Get selected examples without executing any code")
    fetch.add_argument("components", nargs="*", help="Names from examples list. Default: all.")
    sources = fetch.add_mutually_exclusive_group()
    sources.add_argument("--source", type=Path, help="Import a matching checkout or examples ZIP")
    sources.add_argument(
        "--github-auth",
        action="store_true",
        help="Use a signed-in GitHub CLI (gh) for private access",
    )
    fetch.add_argument("--dest", type=Path, help="Use a separate destination directory")
    fetch.add_argument("--timeout", type=float, default=30)
    start = parts.add_parser("run", help="Run a previously retrieved demo")
    for sub in (index, start):
        sub.add_argument("--root", type=Path, help="Directory containing local example files")
    start.add_argument("demo")
    start.add_argument("arguments", nargs=argparse.REMAINDER)
    models = commands.add_parser("models", help="List local Live2D and Spine entry points")
    models.add_argument("folder", type=Path)
    models.add_argument("--shallow", action="store_true")
    validate = commands.add_parser(
        "validate", help="Preflight trusted Live2D and Spine resources as JSON"
    )
    validate.add_argument("src", type=Path, nargs="?")
    validate.add_argument("--sample", choices=["spine"])
    validate.add_argument("--atlas", action="append", type=Path)
    validate.add_argument("--family", choices=tuple(PINS))
    validate.add_argument("--kind", choices=("auto", "spine", "live2d"), default="auto")
    validate.add_argument(
        "--runtime", action="store_true", help="Also check installed dependencies"
    )
    validate.add_argument(
        "--render",
        action="store_true",
        help="Render a test frame of the supplied model in a worker",
    )
    validate.add_argument("--timeout", type=float, default=30, help="Seconds per renderer request")
    validate.add_argument("--no-images", action="store_true", help="Skip image verification")
    validate.add_argument(
        "--strict", action="store_true", help="Treat optional file warnings as errors"
    )
    actions = commands.add_parser(
        "actions", help="List Live2D or Spine actions as JSON without rendering"
    )
    actions.add_argument("src", type=Path, nargs="?")
    actions.add_argument("--sample", choices=["spine"])
    actions.add_argument("--kind", choices=["auto", "spine", "live2d"], default="auto")
    actions.add_argument("--family", choices=tuple(PINS))
    actions.add_argument("--timeout", type=float, default=30)
    actions.add_argument("--format", choices=["list", "pairs", "dict"], default="list")
    for name in ("play", "inspect", "pet"):
        cmd = commands.add_parser(name)
        cmd.add_argument("src", type=Path, nargs="?")
        cmd.add_argument("--sample", choices=list(SAMPLES))
        cmd.add_argument("--atlas", type=Path)
        cmd.add_argument("--kind", default="auto")
        if name in ("pet", "play"):
            initial = cmd.add_mutually_exclusive_group()
            initial.add_argument(
                "--action", type=int, metavar="INDEX", help="Zero-based action index"
            )
            initial.add_argument("--action-key", metavar="KEY", help="Exact action key")
        if name == "pet":
            cmd.add_argument(
                "--mode", choices=("floating", "desktop", "compatible", "panel"), default="floating"
            )
            cmd.add_argument("--backend", choices=("auto", "win32", "flet"), default="auto")
            cmd.add_argument("--position", nargs=2, metavar=("X", "Y"), type=int)
            cmd.add_argument("--size", type=int, default=320)
            cmd.add_argument("--fps", type=float, default=30)
            cmd.add_argument("--scale", type=float, default=1)
            cmd.add_argument("--opacity", type=float, default=1)
            cmd.add_argument("--click-through", action="store_true")
            cmd.add_argument("--lock", action="store_true", help="Lock dragging")
            cmd.add_argument("--mirror", action="store_true")
            initial.add_argument("--animation", help="Initial Spine animation")
            cmd.add_argument("--skin", help="Initial Spine skin")
            initial.add_argument("--motion", nargs=2, metavar=("GROUP", "INDEX"))
            cmd.add_argument(
                "--seconds", type=float, help="Dismiss automatically after this interval"
            )
        if name == "inspect":
            cmd.add_argument(
                "--structure", action="store_true", help="Read setup data without OpenGL"
            )
            cmd.add_argument(
                "--tree", action="store_true", help="Print the parent hierarchy as text"
            )
            for field in ("bones", "layers", "parts", "attachments", "parameters"):
                cmd.add_argument("--" + field, action="store_true", help=f"List {field} as JSON")
            cmd.add_argument("--search", help="Case-insensitive name, ID or attachment search")
            relation = cmd.add_mutually_exclusive_group()
            relation.add_argument("--bone", help="Filter layers by Spine bone subtree")
            relation.add_argument("--part", help="Filter ArtMeshes by Cubism part subtree")
            cmd.add_argument("--top-first", action="store_true", help="List front layers first")
            cmd.add_argument("--family", choices=tuple(PINS))
            cmd.add_argument("--core", type=Path, help="Trusted local Cubism Core library")
    if sys.argv[1:2] == ["build-spine"]:
        from .spine.build import main as build

        return build(sys.argv[2:])
    commands.add_parser("build-spine", help="Build a local Spine runtime. Try build-spine --help")
    args = parser.parse_args()
    if args.cmd == "examples":
        from .examples import _run, example_status, fetch_examples

        try:
            if args.operation == "fetch":
                directory = fetch_examples(
                    *args.components,
                    source=args.source,
                    destination=args.dest,
                    github_auth=args.github_auth,
                    timeout=args.timeout,
                )
                print(directory)
            elif args.operation == "run":
                root = args.root.expanduser().resolve() if args.root else examples_dir()
                raise SystemExit(_run(args.demo, args.arguments, root))
            else:
                print(json.dumps(example_status(root=args.root), indent=2))
        except (ValueError, OSError, RuntimeError) as exc:
            examples.exit(1, f"Examples: {exc}\n")
        return
    if args.cmd == "actions":
        from . import list_actions

        if bool(args.src) == bool(args.sample):
            actions.error("Choose one model file or --sample spine")
        try:
            table = list_actions(
                args.src or sample(args.sample),
                kind=args.kind,
                family=args.family,
                timeout=args.timeout,
            )
        except (ValueError, RuntimeError, OSError, TypeError) as exc:
            actions.exit(1, f"Could not list actions: {exc}\n")
        data = (
            table.pairs()
            if args.format == "pairs"
            else table.as_dict()
            if args.format == "dict"
            else table.to_list()
        )
        print(json.dumps(data, allow_nan=False, indent=2))
        return
    if args.cmd == "validate":
        import asyncio

        from . import probe_model, validate_model

        if bool(args.src) == bool(args.sample):
            validate.error("Choose one model file or --sample spine")
        try:
            source = args.src or sample(args.sample)
            options = dict(
                kind=args.kind,
                atlas=args.atlas,
                family=args.family,
                check_images=not args.no_images,
            )
            if args.render:
                result = asyncio.run(probe_model(source, timeout=args.timeout, **options))
            else:
                result = validate_model(source, check_runtime=args.runtime, **options)
        except (OSError, ValueError) as exc:
            validate.error(str(exc))
        print(json.dumps(result.to_dict(), allow_nan=False, indent=2))
        if not result.ok or (args.strict and result.warnings):
            raise SystemExit(1)
        return
    if args.cmd == "models":
        from . import find_models

        try:
            files = find_models(args.folder, recursive=not args.shallow)
        except NotADirectoryError:
            parser.error(f"Expected a folder: {args.folder}")
        except OSError as exc:
            parser.error(str(exc))
        print(json.dumps([asdict(m) for m in files], default=str, indent=2))
        return
    if args.cmd == "pet":
        import asyncio

        try:
            asyncio.run(_pet(args))
        except KeyboardInterrupt:
            return
        except (ValueError, RuntimeError, OSError, TypeError) as exc:
            parser.exit(1, f"Could not summon desktop pet: {exc or type(exc).__name__}\n")
        return
    if args.cmd == "doctor":
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            diag.error("--timeout must be finite and positive")
        targets = tuple(
            dict.fromkeys(args.backend or (("spine",) if args.family else DEFAULT_BACKENDS))
        )
        if args.family and "spine" not in targets:
            diag.error("--family requires a Spine check")
        family = args.family or "4.2"
        report = doctor(targets, family)
        if args.probe or args.strict:
            import asyncio

            report["probes"] = asyncio.run(probe(*targets, family=family, timeout=args.timeout))
        print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
        if args.strict and any(
            item["status"] not in {"rendered", "initialized", "installed"}
            for item in report["probes"].values()
        ):
            raise SystemExit(1)
        return
    if args.cmd == "samples":
        for k in SAMPLES:
            try:
                print(k, sample(k))
            except FileNotFoundError:
                print(f"{k}   python -m flet_anim examples fetch {k}")
        return

    if args.cmd == "inspect" and any(
        (
            args.structure,
            args.tree,
            args.bones,
            args.layers,
            args.parts,
            args.parameters,
            args.attachments,
            args.search is not None,
            args.bone,
            args.part,
            args.top_first,
            args.family,
            args.core,
        )
    ):
        if args.tree and any(
            (
                args.layers,
                args.bones,
                args.parts,
                args.parameters,
                args.attachments,
                args.bone,
                args.part,
                args.top_first,
            )
        ):
            parser.error("Use --tree with --search, or select JSON lists instead")
        try:
            _inventory(args, args.src or sample(args.sample or "spine"))
        except (ValueError, RuntimeError, OSError, KeyError) as exc:
            parser.exit(1, f"Could not inspect model: {exc}\n")
        return

    import flet as ft

    from . import Player, Rive, detect

    try:
        source = args.src or sample(args.sample or "aseprite")
        kind = detect(source) if args.kind == "auto" else args.kind
    except json.JSONDecodeError as exc:
        parser.exit(1, f"{source} is not valid JSON: {exc}\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    options = {"atlas": args.atlas} if args.atlas else {}
    if args.cmd == "inspect":
        import asyncio

        async def inspect():
            ctrl = Player(source, kind=kind, **options)
            if isinstance(ctrl, Rive):
                return {"kind": "rive", "renderer": "Flutter"}
            async with ctrl.session() as s:
                return {"kind": kind, **s.info}

        try:
            result = asyncio.run(inspect())
        except (ValueError, RuntimeError, OSError, TypeError) as exc:
            parser.exit(1, f"{exc}\n")
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
        return

    try:
        options.update(_action_options(args, source, kind))
    except (ValueError, RuntimeError, OSError, TypeError) as exc:
        parser.exit(1, f"Could not select action: {exc}\n")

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

    run_desktop(app)


if __name__ == "__main__":
    main()
