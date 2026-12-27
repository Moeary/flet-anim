"""Exercise pip's resolver, package ownership and migration in a disposable venv.

Use --previous /path/to/flet_anim-0.3.0...whl to include the legacy collision.
FLET_ANIM_WHEELHOUSE may point to an offline dependency set. This script
never uninstalls or repairs anything in the invoking Python environment.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

from release_files import DIST, MAIN_WHEEL, ROOT, VERSION, runtime_wheel

OFFICIAL = "flet-rive==1.1.4"
RUNTIME = "flet-anim-spine-runtime"
OWNERSHIP = """
import importlib.metadata as meta, pathlib, sys
from flet_desktop.extensions import find_installed_extensions
expected = {'flutter/flet_rive/' + suffix for suffix in (
    'pubspec.yaml','lib/flet_rive.dart','lib/src/rive.dart','lib/src/extension.dart'
)}
owners = {p: [] for p in expected}
for dist in meta.distributions():
    for item in dist.files or ():
        name=item.as_posix()
        if name in owners:
            assert item.locate().is_file(), (dist.name,name)
            owners[name].append(dist.name)
assert all(ds == ['flet-rive'] for ds in owners.values()), owners
assert [e.distribution for e in find_installed_extensions() if e.package=='flet_rive']==['flet-rive']
from flet_rive import Rive
assert Rive
"""
BASE = """
import importlib.util,sys
from pathlib import Path
import flet_anim as anim
location=Path(anim.__file__).resolve()
assert location.is_relative_to(Path(sys.prefix).resolve()), location
assert not [p for p in location.parent.rglob('*') if p.suffix in {'.so','.dylib','.pyd','.dll'}]
assert not (location.parent / '_samples').exists()
assert not (set(sys.modules) & {'glfw','numpy','OpenGL.GL','rlottie_python'})
"""


def check(work, previous, desktop):
    venv.EnvBuilder(with_pip=True).create(work / "env")
    python = work / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = dict(os.environ, PYTHONUTF8="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
    for name in ("PIXI_PROJECT_ROOT", "PYTHONHOME", "PYTHONPATH", "FLET_SPINE_HOME"):
        env.pop(name, None)

    env.pop("FLET_ANIM_EXAMPLES", None)
    env["FLET_ANIM_CACHE_DIR"] = str(work / "cache")

    def run(*args, expect=0):
        result = subprocess.run(
            # -I ignores PYTHONUTF8. Make pip and child CLI JSON UTF-8 even on Windows ACPs.
            [python, "-I", "-X", "utf8", *args],
            env=env,
            cwd=work,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=240,
        )
        if result.returncode != expect:
            raise RuntimeError(
                f"{args!r} returned {result.returncode}\n{result.stdout}\n{result.stderr}"
            )
        return result.stdout

    actual = Path(run("-c", "import sys; print(sys.prefix)").strip()).resolve()
    if actual != (work / "env").resolve() or actual == Path(sys.prefix).resolve():
        raise RuntimeError("Refusing to change packages outside the disposable environment")

    def play(owner):
        if desktop:
            env.setdefault("FLET_DESKTOP_FLAVOR", "full")
            print(
                run(
                    ROOT / "scripts/tools/check_rive_client.py",
                    owner,
                    ROOT / "examples/samples/orbit.riv",
                ).strip(),
                flush=True,
            )

    def pip(*args):
        return run("-m", "pip", *args)

    def install(*args):
        options = ["--find-links", str(DIST)]
        if path := os.environ.get("FLET_ANIM_WHEELHOUSE"):
            options.extend(["--no-index", "--find-links", str(Path(path).resolve())])
        pip("install", "--quiet", *options, *args)

    def preflight(*, installed):
        result = json.loads(
            run(
                "-m",
                "flet_anim",
                "validate",
                "--sample",
                "spine",
                "--runtime",
                expect=0 if installed else 1,
            )
        )
        assert result["valid"] and result["ok"] == installed and result["family"] == "4.2"
        assert len(result["resources"]) == 3 and not result["issues"]
        assert (result["runtime"]["status"] == "ready") == installed
        if not installed:
            assert result["runtime"]["hint"]

    def doctor(kind, *, success):
        result = json.loads(
            run(
                "-m",
                "flet_anim",
                "doctor",
                "--backend",
                kind,
                "--strict",
                expect=0 if success else 1,
            )
        )
        assert list(result["probes"]) == [kind]
        return result["probes"][kind]

    print(pip("--version").strip(), flush=True)
    plan = json.loads(
        pip(
            "install",
            "--dry-run",
            "--ignore-installed",
            "--no-index",
            "--no-deps",
            "--find-links",
            str(DIST),
            f"flet-anim=={VERSION}",
            "--report",
            "-",
            "-q",
        )
    )
    assert len(plan["install"]) == 1
    assert plan["install"][0]["download_info"]["url"].endswith(MAIN_WHEEL.name)
    # The same version on PyPI can now include a matching native wheel. These
    # tests specifically need the portable file selected by the local dry run.
    install(MAIN_WHEEL)
    run(
        "-c",
        BASE
        + """
for name in ('numpy','glfw','OpenGL','rlottie_python','flet_rive','flet_anim_spine_runtime'):
    assert importlib.util.find_spec(name) is None, name
""",
    )
    # Start with declarations only. The consumer has no SDK, atlas, texture
    # files, Flet desktop client, example cache or editable checkout.
    declarations = {
        "character.model3.json": (
            {
                "FileReferences": {
                    "Moc": "x.moc3",
                    "Textures": ["x.png"],
                    "Motions": {
                        "": [{"File": "a.motion3.json"}],
                        "反应": [{"File": "b.motion3.json"}],
                    },
                }
            },
            {"[0]": 0, "反应[0]": 1},
        ),
        "skeleton.json": (
            {
                "skeleton": {"spine": "4.2.40"},
                "bones": [{"name": "root"}],
                "animations": {"1": {}, "反应": {}},
            },
            {"1": 0, "反应": 1},
        ),
    }
    for filename, (doc, lookup) in declarations.items():
        path = work / filename
        path.write_text(json.dumps(doc), encoding="utf8")
        assert json.loads(run("-m", "flet_anim", "actions", path, "--format", "dict")) == lookup
        run(
            "-c",
            BASE
            + """
model = anim.Model.load(sys.argv[1])
actor = model.player(action=1)
assert model.actions is actor.actions
assert actor.play_action(0) == actor.actions[0]
assert actor.renderer_pid is None and not anim.examples_dir().exists()
""",
            path,
        )
    print("Own Live2D and Spine declarations work without samples or extras", flush=True)
    assert doctor("gif", success=True)["status"] == "rendered"
    assert not (work / "cache").exists()
    status = json.loads(run("-m", "flet_anim", "examples", "list"))
    assert not any(row["ready"] for row in status["components"].values())
    run("-m", "flet_anim", "actions", "--sample", "spine", expect=1)
    assert not (work / "cache").exists()
    run("-m", "flet_anim", "examples", "fetch", "spine", "--source", ROOT)
    assert len([p for p in (work / "cache").rglob("*") if p.is_file()]) == 3
    table = json.loads(run("-m", "flet_anim", "actions", "--sample", "spine", "--format", "dict"))
    assert table == {"idle": 0, "wave": 1}
    preflight(installed=False)
    run(
        "-c",
        "import flet_anim as a; assert len(a.inspect_model(a.sample()).list_layers(bone='arm0')) == 3",
    )
    assert doctor("rive", success=False)["code"] == "rive_extension_missing"
    print("Default resolver selected the portable wheel alone", flush=True)

    install("flet[desktop]==1.1.4", OFFICIAL)
    run("-c", OWNERSHIP)
    pip("uninstall", "-y", "flet-rive")
    run("-c", BASE)
    play("anim")
    assert doctor("rive", success=False)["code"] == "rive_extension_missing"
    pip("uninstall", "-y", "flet-anim")
    install(OFFICIAL)
    install(f"flet-anim[all] @ {MAIN_WHEEL.as_uri()}")
    run("-c", OWNERSHIP)
    pip("check")
    assert doctor("rive", success=True)["client_tested"] is False
    assert doctor("spine", success=False)["code"] == "spine_runtime_missing"
    install(runtime_wheel())
    preflight(installed=True)
    if desktop:
        print(run(ROOT / "scripts/tools/check_action_runtime.py").strip(), flush=True)
    status = doctor("spine", success=True)
    assert status["status"] == "rendered" and status["structure_queries"]
    inventory = json.loads(run("-m", "flet_anim", "inspect", "--sample", "spine", "--structure"))
    assert len(inventory["bones"]) == 19 and len(inventory["layers"]) == 18
    pip("uninstall", "-y", RUNTIME)
    preflight(installed=False)
    run("-c", BASE + "assert not anim.available('spine')")
    assert doctor("spine", success=False)["code"] == "spine_runtime_missing"
    install("--force-reinstall", "--no-deps", MAIN_WHEEL)
    run("-c", OWNERSHIP)
    install("--force-reinstall", "--no-deps", OFFICIAL)
    run("-c", BASE + OWNERSHIP)
    pip("uninstall", "-y", "flet-anim")
    run("-c", OWNERSHIP)
    play("official")
    pip("check")
    print(
        "Both orders, forced reinstalls, runtime removal and independent uninstalls OK", flush=True
    )

    if previous:
        # Exercise both a pre-existing official package and its first installation
        # by the new all extra. Upgrade through pip's normal resolver in both cases.
        for preinstalled in (True, False):
            if not preinstalled:
                pip("uninstall", "-y", "flet-anim", "flet-rive")
            install("--no-deps", previous)
            install("--upgrade", f"flet-anim[all] @ {MAIN_WHEEL.as_uri()}")
            # The 0.3.0 RECORD owns the same Flutter files. pip can remove them
            # despite the official distribution still satisfying pip check.
            pip("check")
            result = json.loads(run("-m", "flet_anim", "doctor", "--backend", "rive"))
            if result["checks"]["rive"]["code"] == "rive_extension_damaged":
                issue = doctor("rive", success=False)
                assert "--force-reinstall" in issue["hint"]
                print("Detected legacy RECORD damage after upgrade", flush=True)
                install("--force-reinstall", "--no-deps", OFFICIAL)
            run("-c", BASE + OWNERSHIP)
            assert doctor("rive", success=True)["status"] == "installed"
            pip("check")
            print("Legacy upgrade and official extension repair OK", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path)
    parser.add_argument(
        "--desktop",
        action="store_true",
        help="Test playback after each uninstall on a full Rive-capable Flet client",
    )
    args = parser.parse_args()
    old = args.previous.resolve(strict=True) if args.previous else None
    if old and (not old.name.startswith("flet_anim-0.3.0-") or old.suffix != ".whl"):
        parser.error("--previous must be a trusted 0.3.0 wheel")
    with tempfile.TemporaryDirectory(prefix="flet-anim-consumer-") as temp:
        check(Path(temp).resolve(), old, args.desktop)


if __name__ == "__main__":
    main()
