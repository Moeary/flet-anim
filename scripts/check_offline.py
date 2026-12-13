"""Check archived wheels without relying on any existing Flet cache."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    kit = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist/offline"
    base = Path(tempfile.gettempdir()).resolve()
    with tempfile.TemporaryDirectory(prefix="flet-anim-kit-", dir=base) as tmp:
        work = Path(tmp).resolve()
        if work.parent != base or not work.name.startswith("flet-anim-kit-"):
            raise ValueError("Unexpected kit environment")
        env = dict(
            os.environ,
            USERPROFILE=str(work),
            HOME=str(work),
            PIP_NO_INDEX="1",
            PIP_DISABLE_PIP_VERSION_CHECK="1",
            PYTHONUTF8="1",
            PIP_NO_CACHE_DIR="1",
            FLET_CLIENT_URL="file:///no-network-client-allowed.zip",
        )
        for k in (
            "PYTHONPATH",
            "PYTHONHOME",
            "PIXI_PROJECT_ROOT",
            "FLET_VIEW_PATH",
            "FLET_SPINE_HOME",
            "FLET_DESKTOP_FLAVOR",
        ):
            env.pop(k, None)
        subprocess.run([sys.executable, "-m", "venv", "venv"], cwd=work, env=env, check=True)
        python = work / "venv/Scripts/python.exe"
        subprocess.run(
            [python, "-I", kit / "install.py"], cwd=work, env=env, check=True, timeout=180
        )
        here = work / "check.py"
        here.write_text(
            """import asyncio,sys
import flet_anim as anim
import flet_desktop
from pathlib import Path

async def main():
    assert Path(flet_desktop.ensure_client_cached()).is_relative_to(Path.cwd())
    for sample in ('spine','lottie','aseprite','dragonbones','webp'):
        async with anim.Player(anim.sample(sample),width=160,height=180).session() as s:
            a=await s.frame()
            b=await s.frame(.2)
            assert a.image().getbbox() and a.pixels!=b.pixels
    import live2d
    assert live2d.Model
    print("OFFLINE OK",sys.version.split()[0],anim.__version__,flush=True)

if __name__=="__main__":asyncio.run(main())
""",
            encoding="utf8",
        )
        subprocess.run([python, "-I", here], cwd=work, env=env, check=True, timeout=90)
        example = kit / "examples" / "companion.py"
        if example.read_bytes() != (ROOT / "examples" / "companion.py").read_bytes():
            raise RuntimeError("The offline starter differs from the tested example")
        subprocess.run(
            [python, "-I", ROOT / "scripts" / "run_example.py", example, "companion-spine"],
            cwd=work,
            env=env,
            check=True,
            timeout=135,
        )


if __name__ == "__main__":
    main()
