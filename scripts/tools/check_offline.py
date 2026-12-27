"""Check archived wheels without relying on any existing Flet cache."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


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
            "FLET_ANIM_LIVE2D_HOME",
            "FLET_ANIM_CUBISM_CORE",
            "FLET_DESKTOP_FLAVOR",
        ):
            env.pop(k, None)
        env.pop("FLET_ANIM_EXAMPLES", None)
        env["FLET_ANIM_CACHE_DIR"] = str(work / "cache")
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
    assert not anim.examples_dir().exists()
    results=await anim.probe("spine","lottie","aseprite","dragonbones","webp")
    assert all(row["status"]=="rendered" for row in results.values()),results
    assert not anim.examples_dir().exists()
    assert anim.check_backend("live2d").code=="live2d_runtime_missing"
    print("OFFLINE OK",sys.version.split()[0],anim.__version__,flush=True)

if __name__=="__main__":asyncio.run(main())
""",
            encoding="utf8",
        )
        subprocess.run([python, "-I", here], cwd=work, env=env, check=True, timeout=90)
        assert not (kit / "examples").exists(), (
            "Keep optional demos in the separate examples archive"
        )


if __name__ == "__main__":
    main()
