"""Stage the studio with the platform wheel and build a local Windows application."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from offline import FLET_VERSION, dependencies, digest, download
from release_files import (
    MAIN_WHEEL,
    ROOT,
    STUDIO,
    VERSION,
    notices,
    runtime_wheel,
    studio_assets,
    verify_studio_payload,
    wheel_hashes,
)


def main():
    stage = STUDIO

    # Pin the Python payload to the checked Pixi artifacts. Named dependencies
    # from a local wheelhouse keep machine paths out of direct_url.json.
    inputs = [MAIN_WHEEL, runtime_wheel()]
    inputs.extend(download(item) for item in sorted(set(dependencies(environment="default"))))
    hashes = {p.name: digest(p) for p in inputs}
    fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
    cache = stage / "wheelhouse" / fingerprint
    cache.mkdir(parents=True, exist_ok=True)
    for path in inputs:
        output = cache / path.name
        if not output.is_file() or digest(output) != hashes[path.name]:
            shutil.copy2(path, output)
    if {p.name for p in cache.glob("*.whl")} != set(hashes):
        raise RuntimeError("Unexpected files in the Studio wheelhouse")
    # Flet hashes the requirements file, including the wheelhouse fingerprint.
    (stage / "requirements.txt").write_text(
        f"--no-index\n--find-links {cache.as_uri()}\nflet=={FLET_VERSION}\n"
        f"flet-anim[all]=={VERSION}\nflet-anim-spine-runtime=={VERSION}\n",
        encoding="utf-8",
    )
    source = stage / "src"
    source.mkdir(parents=True, exist_ok=True)
    for rel, data in studio_assets():
        path = source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for name in ("studio.py", "pet_panel.py", "gallery_check.py"):
        shutil.copy2(ROOT / "examples" / name, source / name)
    (source / "assets").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "examples/icon.png", source / "assets/icon.png")
    for name in ("desktop_smoke.py", "check_pet.py"):
        shutil.copy2(ROOT / "scripts/tools" / name, source / name)
    (source / "main.py").write_text(
        """import os
from pathlib import Path
import flet as ft

os.environ["FLET_ANIM_EXAMPLES"]=str(Path(__file__).resolve().parent)

def main(page):
    from studio import Studio, SAMPLE
    app = Studio(page)
    page.add(app.root)
    app.load(SAMPLE)

if __name__ == "__main__":
    if os.getenv("FLET_ANIM_GALLERY_CHECK"):
        from gallery_check import main as verify
        ft.run(verify)
    elif os.getenv("FLET_ANIM_SMOKE") or os.getenv("FLET_ANIM_PET_CHECK"):
        if os.getenv("FLET_ANIM_PET_CHECK"):
            import check_pet as checks
            report=os.environ["FLET_ANIM_PET_CHECK"]
        else:
            import desktop_smoke as checks
            report=os.environ["FLET_ANIM_SMOKE"]
        async def test(page):
            try:
                await checks.main(page)
            finally:
                Path(report).write_text("PASS" if checks.success else "FAIL")
        ft.run(test)
    else:
        ft.run(main)
""",
        encoding="utf-8",
    )
    (stage / "pyproject.toml").write_text(
        f'''[project]
name="flet_anim_studio"
version="{VERSION}"
requires-python=">=3.13,<3.14"

[tool.flet]
product = "FletAnim Studio"
org = "dev.fletanim"
company = "FletAnim"

[tool.flet.app]
path = "src"
''',
        encoding="utf-8",
    )
    env = dict(
        os.environ,
        FLUTTER_SUPPRESS_ANALYTICS="true",
        GIT_TERMINAL_PROMPT="0",
        FLET_CLI_NO_RICH_OUTPUT="1",
        PYTHONUTF8="1",
    )
    # The Dart native setup invokes Windows PowerShell, whose Archive module
    # cannot load when a PowerShell 7 module of the same name shadows it.
    if os.name == "nt":
        env["PSModulePath"] = str(
            Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/Modules"
        )
    exe = shutil.which("flet")
    if not exe:
        raise SystemExit("Use the default Pixi environment")
    subprocess.run(
        [
            exe,
            "build",
            "windows",
            "--yes",
            "--skip-flutter-doctor",
            "--no-rich-output",
            "--no-compile-app",
            "--no-compile-packages",
            "--cleanup-package-files",
            "bin/*.exe",
            "-v",
            *sys.argv[1:],
        ],
        cwd=stage,
        env=env,
        check=True,
    )
    generated = (stage / "build/flutter/lib/flet_generated.dart").read_text("utf-8")
    if generated.count("flet_rive.Extension()") != 1:
        raise RuntimeError("Expected a single official Rive extension registration")
    output = stage / "build/windows"
    site = output / "site-packages"
    for family in ("3.8", "4.0", "4.1", "4.2"):
        folder = site / "flet_anim_spine_runtime/abi2" / family
        for name in ("flet_spine.dll", "LICENSE.spine-runtimes", "source.txt"):
            if not (folder / name).is_file():
                raise RuntimeError(f"Missing runtime payload: {family}/{name}")
    for pattern in (
        "flet_rive-*.dist-info/licenses/LICENSE",
        "live2d_py-*.dist-info/licenses/LICENSE",
        "rlottie_python-*.dist-info/LICENSE",
    ):
        if not any(site.glob(pattern)):
            raise RuntimeError(f"Missing Python runtime notice: {pattern}")
    if not (output / "data/flutter_assets/NOTICES.Z").is_file():
        raise RuntimeError("Missing Flutter notices")
    verify_studio_payload(output)
    notices(output)
    (output / "FLETANIM-BUILD.json").write_text(
        json.dumps({"version": VERSION, "wheels": wheel_hashes()}, indent=2) + "\n",
        encoding="utf-8",
    )
    print("Verified one Rive registration, four Spine libraries and runtime notices.")


if __name__ == "__main__":
    main()
