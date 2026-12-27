"""Location and selection of an ABI-matched Spine runtime."""

import os
import sys
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
from pathlib import Path

ABI = 2
REINSTALL = (
    "Reinstall from the same index or local wheel directory with "
    "python -m pip install --force-reinstall flet-anim "
    "(add --find-links=PATH for a local directory)."
)
NOTICE = (
    "Downloading, installing or using the Spine components means you agree to the "
    "applicable Spine terms. This does not grant a Spine Editor license.\n"
    "Spine Runtimes License Agreement\n  https://esotericsoftware.com/spine-runtimes-license\n"
    "Spine Editor License Agreement (section 2)\n  https://esotericsoftware.com/spine-editor-license"
)
PINS = {
    "3.8": (
        "c0699e23a0c8799710323bdf0e076e18f6ba41a2",
        "a1e130bd8a01f06aedc52887b37cc61ca7cddb7ba9e842bf870b5756f2598ffe",
    ),
    "4.0": (
        "425ce416bb218b28caeec47b317aa57cd7140375",
        "b273c58cf318c0018415d55c926d1ead9362e59d3db7e51d1a4e86f53a9af3a6",
    ),
    "4.1": (
        "77a5db0ec6d16331f5efbaa7662bba9355bd3424",
        "e1f690112fac802b5a0e016aeb4243243243844aaa44d6b61ef459862ec9dedd",
    ),
    "4.2": (
        "5cb78e77d3711ddcd80c7bd043bb11cf70fcc88c",
        "3a6c3d93bb316641373904ffd1be4fa52299dbf4d71b26504b462265a187fedf",
    ),
    "4.3": (
        "da86deae15579e7fa2a04fe976f6013e5ebf4fe0",
        "d84faa10fa4a50b62576ff39c3aadb28e40c3f4a0e00f23032492d10e9282bc8",
    ),
}
LIBRARY = "flet_spine" + {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
_BUNDLED = Path(__file__).resolve().parents[1] / "_runtimes" / "spine"


def bundled_home(root: str, name: str) -> Path:
    """Where a packaged application keeps a native runtime, below its own files."""
    return Path(root) / "share" / name


def runtime_home() -> Path:
    """Writable target for local builds, separate from installed packages."""
    override = os.environ.get("FLET_SPINE_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if root := getattr(sys, "_MEIPASS", None):
        return bundled_home(root, "flet-spine")
    if os.environ.get("PIXI_PROJECT_ROOT"):
        return Path(os.environ["PIXI_PROJECT_ROOT"]) / ".native"
    if sys.prefix != sys.base_prefix:
        return Path(sys.prefix) / "share" / "flet-spine"
    return Path.home() / ".cache" / "flet-spine"


def uses_bundled() -> bool:
    """Treat a missing family as damage to the desktop install, even with a local cache."""
    return (
        not os.getenv("FLET_SPINE_HOME")
        and not getattr(sys, "_MEIPASS", None)
        and _BUNDLED.parent.is_dir()
    )


def repair_hint(family: str) -> str:
    return REINSTALL if uses_bundled() else f"python -m flet_anim build-spine {family}"


def runtime_dir(family: str) -> Path:
    if family not in PINS:
        raise ValueError(f"Unsupported Spine version {family!r}. Supported: {', '.join(PINS)}")
    if uses_bundled():
        return _BUNDLED / f"abi{ABI}" / family
    location = runtime_home() / f"abi{ABI}" / family
    if os.getenv("FLET_SPINE_HOME") or getattr(sys, "_MEIPASS", None):
        return location
    spec = find_spec("flet_anim_spine_runtime")
    if spec and spec.origin:
        runtime = Path(spec.origin).resolve().parent / f"abi{ABI}" / family
        if (runtime / LIBRARY).is_file():
            # A local rebuild must be able to supersede a 0.4 companion wheel
            # that predates the optional inventory entry points.
            if (location / LIBRARY).is_file():
                try:
                    if version("flet-anim-spine-runtime").startswith("0.4."):
                        return location
                except PackageNotFoundError:
                    pass
            return runtime
    return location
