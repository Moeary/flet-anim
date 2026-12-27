"""Type-check README examples against installed wheels, then drive their Flet buttons."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

from release_files import MAIN_WHEEL, ROOT, runtime_wheel


def check(work: Path):
    env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONUTF8="1")
    for key in ("PIXI_PROJECT_ROOT", "PYTHONPATH", "PYTHONHOME", "FLET_SPINE_HOME"):
        env.pop(key, None)
    venv.EnvBuilder(with_pip=True).create(work / "venv")
    python = work / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    files = {"gif": [], "spine": []}
    for lang, readme in (("en", "README.md"), ("zh", "README.zh-CN.md")):
        text = (ROOT / readme).read_text(encoding="utf8")
        blocks = re.findall(r"^```python\n(.*?)^```", text, re.M | re.S)
        for kind, source in zip(files, blocks, strict=True):
            path = work / f"{lang}_{kind}.py"
            path.write_text(source, encoding="utf8")
            files[kind].append(path)
    # Run both PyPI examples using the bundled sample instead of external models.
    desktop = work / "pypi_desktop.py"
    pypi = work / "pypi_selector.py"
    player, example = re.findall(
        r"^```python\n(.*?)^```", (ROOT / "PYPI.md").read_text("utf8"), re.M | re.S
    )
    assert player.count('"hero.skel"') == 1
    desktop.write_text(player.replace('"hero.skel"', 'anim.sample("spine"), seconds=0.6'), "utf8")
    assert example.count('"character.model3.json"') == 1
    pypi.write_text(example.replace('"character.model3.json"', 'anim.sample("spine")'), "utf8")
    runner = Path(shutil.copy2(ROOT / "scripts/tools/run_example.py", work))
    annotations = Path(shutil.copy2(ROOT / "scripts/tests/typing/consumer.py", work))

    env.pop("FLET_ANIM_EXAMPLES", None)
    env["FLET_ANIM_CACHE_DIR"] = str(work / "cache")
    dest = work / "examples"
    companion = dest / "companion.py"
    snippets = []
    # Web entry points run in browser tests. Check their annotations against
    # the same clean consumer installation without starting a web server here.
    web = [
        Path(shutil.copy2(ROOT / "examples" / name, work)) for name in ("web.py", "static_web.py")
    ]
    guides = (
        "getting-started",
        "installation",
        "inspection",
        "actions",
        "examples",
        "pets",
        "web",
        "wallpaper",
    )
    for relative in ("reference/api.md", *(f"guide/{name}.md" for name in guides)):
        document = Path(relative).stem
        text = (ROOT / "docs" / relative).read_text(encoding="utf8")
        for idx, block in enumerate(re.findall(r"^```python\n(.*?)^```", text, re.M | re.S)):
            path = work / f"doc_{document}_{idx}.py"
            if document == "pets" and "anim.play_desktop(" in block:
                block = block.replace("tap_action=1)", "tap_action=1, seconds=0.6)")
                assert "seconds=0.6" in block
            path.write_text(block, encoding="utf8")
            # These examples require a browser, a real desktop layer or external models.
            (web if document in ("web", "getting-started", "wallpaper") else snippets).append(path)

    def run(program, *args):
        subprocess.run(
            [program, "-I", "-X", "utf8", *args], check=True, env=env, cwd=work, timeout=240
        )

    pip_options = []
    if wheelhouse := os.getenv("FLET_ANIM_WHEELHOUSE"):
        pip_options = ["--no-index", "--find-links", str(Path(wheelhouse).resolve())]
    for kind, paths in files.items():
        requirements = (
            [MAIN_WHEEL, "flet[desktop]==1.1.4"]
            if kind == "gif"
            else [f"flet-anim[spine] @ {MAIN_WHEEL.as_uri()}", runtime_wheel()]
        )
        run(python, "-m", "pip", "install", "-q", *pip_options, *requirements)
        run(python, "-m", "pip", "check")
        if kind == "gif":
            run(
                python,
                "-m",
                "flet_anim",
                "examples",
                "fetch",
                "all",
                "--source",
                ROOT,
                "--dest",
                dest,
            )
            shutil.copy2(dest / "samples" / "orbit.gif", work / "animation.gif")
            env["FLET_ANIM_EXAMPLES"] = str(dest)
        run(python, ROOT / "scripts/tools" / "check_actions.py", dest / "actions.py")
        run(
            sys.executable,
            "-m",
            "mypy",
            "--python-executable",
            python,
            "--check-untyped-defs",
            "--follow-imports=silent",
            *paths,
            desktop,
            pypi,
            annotations,
            companion,
            dest / "actions.py",
            dest / "minimal.py",
            dest / "export_preview.py",
        )
        run(python, runner, companion, "companion-base" if kind == "gif" else "companion-spine")
        for path in paths:
            run(python, runner, path, kind)
        if kind == "spine":
            run(python, desktop)
            run(python, runner, pypi, "pypi")
            run(python, runner, dest / "minimal.py", "minimal")

    run(
        sys.executable,
        "-m",
        "mypy",
        "--python-executable",
        python,
        "--check-untyped-defs",
        "--follow-imports=silent",
        *snippets,
        *web,
    )
    for script in snippets:
        if "ft.run(main)" in script.read_text("utf8"):
            run(
                python,
                runner,
                script,
                "pet" if script.name.startswith("doc_pets_") else "inspector",
            )
        else:
            run(python, script)
        print("Documentation example OK", script.name, flush=True)
    for name in ("pose.png", "idle.webp"):
        if not (work / name).is_file() or (work / name).stat().st_size < 100:
            raise RuntimeError(f"Missing export from the documented offscreen session: {name}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="flet-anim-examples-") as folder:
        check(Path(folder).resolve())
