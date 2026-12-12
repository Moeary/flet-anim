"""Built-in examples. No network, externally licensed models or private user assets."""

from pathlib import Path

SAMPLES = {
    "spine": "lumi/lumi.json",
    "dragonbones": "formats/ray_ske.json",
    "aseprite": "formats/scout.aseprite",
    "sheet": "formats/sprites.json",
    "sequence": "formats/sequence",
    "gif": "formats/orbit.gif",
    "apng": "formats/orbit.apng",
    "webp": "formats/orbit.webp",
    "lottie": "formats/orbs.json",
    "dotlottie": "formats/orbs.lottie",
    "tgs": "formats/orbs.tgs",
    "rive": "formats/orbit.riv",
}


def sample(name: str = "spine") -> Path:
    """Find an original demo asset inside the wheel or an editable checkout."""
    if name not in SAMPLES:
        raise ValueError(f"Unknown sample {name!r}. Choose from {', '.join(SAMPLES)}")
    root = Path(__file__).resolve().parent
    path = root / "_samples" / SAMPLES[name]
    if not path.exists():
        path = root.parents[1] / "examples" / SAMPLES[name].replace("formats/", "samples/")
    if not path.exists():
        raise FileNotFoundError(path)
    return path
