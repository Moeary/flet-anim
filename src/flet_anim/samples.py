"""Local lookup for optional examples. Nothing is fetched or created here."""

import os
import sys
from pathlib import Path

_BUNDLED = Path(__file__).resolve().with_name("_samples")

SAMPLES = {
    "spine": "lumi/lumi.json",
    "dragonbones": "samples/ray_ske.json",
    "aseprite": "samples/scout.aseprite",
    "sheet": "samples/sprites.json",
    "sequence": "samples/sequence",
    "gif": "samples/orbit.gif",
    "apng": "samples/orbit.apng",
    "webp": "samples/orbit.webp",
    "lottie": "samples/orbs.json",
    "dotlottie": "samples/orbs.lottie",
    "tgs": "samples/orbs.tgs",
    "rive": "samples/orbit.riv",
}


def _present(name: str, path: Path) -> bool:
    return path.is_dir() if name == "sequence" else path.is_file()


def bundled_samples() -> tuple[str, ...]:
    """Self-contained sample sets installed by the platform wheel."""
    return tuple(name for name, rel in SAMPLES.items() if _present(name, _BUNDLED / rel))


def _cache() -> Path:
    from . import __version__

    if override := os.getenv("FLET_ANIM_CACHE_DIR"):
        base = Path(override).expanduser()
    elif sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ["LOCALAPPDATA"]) / "flet-anim"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches" / "flet-anim"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "flet-anim"
    return base.resolve() / "examples" / __version__


def examples_dir() -> Path:
    """Select an explicitly configured directory, editable checkout or versioned cache."""
    if path := os.environ.get("FLET_ANIM_EXAMPLES"):
        return Path(path).expanduser().resolve()
    src = Path(__file__).resolve().parent.parent
    if (
        src.name == "src"
        and (src.parent / "pyproject.toml").is_file()
        and (src.parent / "examples").is_dir()
    ):
        return src.parent / "examples"
    return _cache()


def sample(name: str = "spine", *, root: str | Path | None = None) -> Path:
    """Resolve an explicit location, a local sample or the desktop wheel's copy."""
    if name not in SAMPLES:
        raise ValueError(f"Unknown sample {name!r}. Choose from {', '.join(SAMPLES)}")
    base = Path(root).expanduser().resolve() if root is not None else examples_dir()
    path = base / SAMPLES[name]
    if (
        root is None
        and not os.getenv("FLET_ANIM_EXAMPLES")
        and not path.exists()
        and _present(name, _BUNDLED / SAMPLES[name])
    ):
        return _BUNDLED / SAMPLES[name]
    if not _present(name, path):
        raise FileNotFoundError(
            f"Example {name!r} is unavailable at {path}. Use your own file, run "
            f"'python -m flet_anim examples fetch {name}', or set FLET_ANIM_EXAMPLES to a local examples directory."
        )
    return path
