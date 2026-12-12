"""Stage the studio with the platform wheel and build a local Windows application."""

import hashlib
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    wheel = ROOT / "dist" / f"flet_anim-{version}-py3-none-win_amd64.whl"
    if not wheel.exists():
        raise SystemExit("Run pixi run build --native first")
    stage = ROOT / "build" / "desktop"
    # Changing wheel bytes must invalidate Flet's dependency cache even
    # during iterative local builds of the same version.
    cache = stage / "wheels" / hashlib.sha256(wheel.read_bytes()).hexdigest()[:16]
    cache.mkdir(parents=True, exist_ok=True)
    wheel = Path(shutil.copy2(wheel, cache / wheel.name))
    source = stage / "src"
    source.mkdir(parents=True, exist_ok=True)
    for name in ("studio.py", "gallery_check.py"):
        shutil.copy2(ROOT / "examples" / name, source / name)
    (source / "assets").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "examples/icon.png", source / "assets/icon.png")
    shutil.copy2(ROOT / "scripts/desktop_smoke.py", source / "desktop_smoke.py")
    (source / "main.py").write_text(
        """import os
from pathlib import Path
import flet as ft

def main(page):
    from studio import Studio, SAMPLE
    app = Studio(page)
    page.add(app.root)
    app.load(SAMPLE)

if __name__ == "__main__":
    if os.getenv("FLET_ANIM_GALLERY_CHECK"):
        from gallery_check import main as verify
        ft.run(verify)
    elif os.getenv("FLET_ANIM_SMOKE"):
        import desktop_smoke
        async def test(page):
            try:
                await desktop_smoke.main(page)
            finally:
                Path(os.environ["FLET_ANIM_SMOKE"]).write_text("PASS" if desktop_smoke.success else "FAIL")
        ft.run(test)
    else:
        ft.run(main)
""",
        encoding="utf-8",
    )
    (stage / "pyproject.toml").write_text(
        f'''[project]
name="flet_anim_studio"
version="{version}"
requires-python=">=3.13,<3.14"
dependencies=["flet==1.1.4","flet-anim[all] @ {wheel.as_uri()}"]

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
            "-v",
            *sys.argv[1:],
        ],
        cwd=stage,
        env=env,
        check=True,
    )


if __name__ == "__main__":
    main()
