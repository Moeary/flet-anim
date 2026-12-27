"""Explicit, checksummed imports of selected FletAnim examples. No import-time I/O."""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any

from . import samples
from .samples import SAMPLES, _cache, examples_dir

# Names here are a closed list. Never treat a command argument as a URL or an archive path.
_ASSETS: dict[str, tuple[str, ...]] = {name: (path,) for name, path in SAMPLES.items()}
_ASSETS.update(
    {
        "spine": ("lumi/lumi.json", "lumi/lumi.atlas", "lumi/lumi.png"),
        "dragonbones": ("samples/ray_ske.json", "samples/ray_tex.json", "samples/ray_tex.png"),
        "sheet": ("samples/sprites.json", "samples/sheet.png"),
        "sequence": tuple(f"samples/sequence/orbit{i}.png" for i in range(24)),
    }
)
_DEMOS = {
    "minimal": ("minimal.py",),
    "actions": ("actions.py", *_ASSETS["spine"]),
    "companion": ("companion.py", *_ASSETS["spine"], *_ASSETS["aseprite"]),
    "export": ("export_preview.py", *_ASSETS["spine"]),
    "web": ("web.py", *(p for n, files in _ASSETS.items() if n != "rive" for p in files)),
    "studio": (
        "studio.py",
        "pet_panel.py",
        "pet.py",
        *(p for files in _ASSETS.values() for p in files),
    ),
}
_GROUPS = {
    **_ASSETS,
    **_DEMOS,
    "pet": ("pet.py", *_DEMOS["studio"]),
    "live2d": ("minimal.py", "actions.py", "companion.py"),
    "static": ("static_web.py",),
}
_ALL = tuple(
    sorted({"README.md", "gallery_check.py", *(p for files in _GROUPS.values() for p in files)})
)
_GROUPS["all"] = _ALL


@lru_cache(maxsize=1)
def _manifest() -> dict[str, Any]:
    data = json.loads(Path(__file__).with_name("_examples.json").read_bytes())
    revision = data["revision"]
    if (
        not isinstance(revision, str)
        or len(revision) != 40
        or any(c not in "0123456789abcdef" for c in revision)
        or set(data["files"]) != set(_ALL)
    ):
        raise ValueError("Invalid packaged example manifest")
    return data


_TEXT = (".py", ".md", ".json", ".atlas")


def _read_limit(name: str) -> int:
    # All transports accept Windows text checkouts. Allow a CR before every
    # LF, plus one byte to reject overflow. Never expand the binary allowance.
    length = _manifest()["files"][name][0]
    return length * (2 if name.endswith(_TEXT) else 1) + 1


def _canonical(name: str, content: bytes) -> bytes:
    if name.endswith(_TEXT):
        return content.replace(b"\r\n", b"\n")
    return content


def _checked(name: str, content: bytes) -> bytes:
    length, digest = _manifest()["files"][name]
    data = _canonical(name, content)
    if len(data) != length or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Example checksum mismatch: {name}")
    return data


def _read(base: Path, name: str) -> bytes:
    path = base / name
    if not path.resolve().is_relative_to(base):
        raise ValueError(f"Example outside its selected directory: {name}")
    if not path.is_file():
        raise FileNotFoundError(path)
    with path.open("rb") as f:
        return _checked(name, f.read(_read_limit(name)))


def _archive(path: Path | BytesIO, names: list[str]) -> dict[str, bytes]:
    """Read allowlisted members only. Never extract or execute archive contents."""
    from zipfile import BadZipFile, ZipFile

    try:
        with ZipFile(path) as archive:
            members = archive.namelist()
            prefixes = {"", "examples/"}
            for item in members:
                if not item.endswith("/" + names[0]):
                    continue
                prefix = item[: -len(names[0])]
                parts = prefix[:-1].split("/")
                if (len(parts) == 1 or len(parts) == 2 and parts[1] == "examples") and all(
                    p not in ("", ".", "..") and "\\" not in p and ":" not in p for p in parts
                ):
                    prefixes.add(prefix)
            available = set(members)
            candidates = {p for p in prefixes if all(p + n in available for n in names)}
            if len(candidates) != 1:
                raise ValueError("Expected a single matching examples directory in the ZIP")
            prefix = candidates.pop()
            out = {}
            for name in names:
                item = prefix + name
                if members.count(item) != 1:
                    raise ValueError(f"Duplicate example ZIP member: {name}")
                with archive.open(item) as f:
                    out[name] = _checked(name, f.read(_read_limit(name)))
            return out
    except BadZipFile as exc:
        source = path.name if isinstance(path, Path) else "GitHub"
        raise ValueError(f"Invalid examples ZIP: {source}") from exc


_ARCHIVE_LIMIT = 16 * 1024 * 1024


class _RawUnavailable(OSError):
    """GitHub's individual file service reported a temporary server failure."""


def _download_archive(names: list[str], timeout: float) -> dict[str, bytes]:
    from http.client import HTTPException
    from urllib.request import urlopen

    revision = _manifest()["revision"]
    url = f"https://codeload.github.com/Moeary/flet-anim/zip/{revision}"
    try:
        with urlopen(url, timeout=timeout) as response:
            data = response.read(_ARCHIVE_LIMIT + 1)
    except (HTTPException, OSError) as exc:
        raise OSError(
            f"Could not fetch the GitHub archive at {revision[:12]}. "
            f"Use --source with a matching checkout or examples ZIP. {exc}"
        ) from exc
    if len(data) > _ARCHIVE_LIMIT:
        raise ValueError("GitHub archive exceeds the download limit")
    return _archive(BytesIO(data), names)


def _download(name: str, timeout: float) -> bytes:
    from http.client import HTTPException
    from urllib.error import HTTPError
    from urllib.request import urlopen

    meta = _manifest()
    url = f"https://raw.githubusercontent.com/Moeary/flet-anim/{meta['revision']}/examples/{name}"
    try:
        with urlopen(url, timeout=timeout) as response:
            return response.read(_read_limit(name))
    except (HTTPException, OSError) as exc:
        if isinstance(exc, HTTPError):
            exc.close()
            if exc.code in (500, 502, 503, 504):
                raise _RawUnavailable(str(exc)) from exc
        raise OSError(
            f"Could not fetch {name} from GitHub at {meta['revision'][:12]}. "
            f"For private access, use --github-auth or --source with a matching checkout. {exc}"
        ) from exc


def _github_file(name: str, timeout: float) -> bytes:
    """Get one pinned file through gh without putting credentials in command arguments."""
    import base64
    import shutil
    import subprocess

    cli = shutil.which("gh")
    if not cli:
        raise OSError(
            "Install and sign in to GitHub CLI (gh), or use --source with a local checkout."
        )
    rev = _manifest()["revision"]
    path = f"examples/{name}"
    endpoint = f"repos/Moeary/flet-anim/contents/{path}?ref={rev}"
    try:
        result = subprocess.run(
            [cli, "api", "--hostname", "github.com", "--method", "GET", endpoint],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            env=dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1"),
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError(
            f"GitHub CLI timed out fetching {name}. Check access or use --source."
        ) from None
    if result.returncode:
        raise OSError(
            f"GitHub CLI could not read {name} at {rev[:12]}. Check gh auth status and repository "
            "read access, or use --source."
        )
    # Raw gh output can transcode binary bytes on Windows. The Contents
    # endpoint returns base64 inside JSON, then the normal manifest check runs.
    try:
        data = json.loads(result.stdout)
        if data["type"] != "file" or data["path"] != path or data["encoding"] != "base64":
            raise ValueError
        content = base64.b64decode("".join(data["content"].split()), validate=True)
        if len(content) != data["size"] or len(content) >= _read_limit(name):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError(f"Invalid GitHub file response for {name}") from None
    return content


def _selection(components: tuple[str, ...]) -> tuple[str, ...]:
    names: dict[str, None] = {}
    for component in components or ("all",):
        if component not in _GROUPS:
            raise ValueError(f"Unknown example {component!r}. Choose from {', '.join(_GROUPS)}")
        names.update(dict.fromkeys(_GROUPS[component]))
    return tuple(names)


def _target(root: Path, name: str) -> Path:
    path = root / name
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError(f"Refusing a redirected example path: {name}")
    return path


def fetch_examples(
    *components: str,
    source: str | Path | None = None,
    destination: str | Path | None = None,
    github_auth: bool = False,
    timeout: float = 30,
) -> Path:
    """Fetch named components from a pinned GitHub commit, or import a local checkout.

    Installs only the selected examples. An empty selection means all examples.
    Temporary GitHub server errors trigger a single bounded archive download.
    No scripts are imported or executed. Existing edits are preserved.
    Use github_auth=True to request private files through a signed-in GitHub CLI.
    """
    if not isinstance(github_auth, bool):
        raise TypeError("github_auth must be a boolean")
    if github_auth and source is not None:
        raise ValueError("Choose github_auth or a local source")
    if type(timeout) not in (float, int) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    names = _selection(components)
    chosen = destination if destination is not None else os.environ.get("FLET_ANIM_EXAMPLES")
    root = Path(chosen).expanduser().resolve() if chosen else _cache()
    base = Path(source).expanduser().resolve(strict=True) if source is not None else None
    if base and (base / "examples").is_dir():
        base = (base / "examples").resolve()
    if base and not base.is_dir() and base.suffix.lower() != ".zip":
        raise ValueError("Expected a checkout, examples directory or ZIP")
    missing = []
    for name in names:
        path = _target(root, name)
        if path.exists():
            try:
                _read(root, name)
            except (OSError, ValueError) as exc:
                raise FileExistsError(
                    f"Will not overwrite {path}. Choose a new destination."
                ) from exc
        else:
            missing.append(name)
    # The full set is small. Verify every byte before touching the target.
    if not missing:
        return root
    if base and base.is_file():
        pending = _archive(base, missing)
    else:
        download = _github_file if github_auth else _download
        bundled = _selection(tuple(SAMPLES))
        pending = {}
        remote = []
        for name in missing:
            if base:
                pending[name] = _read(base, name)
            elif name in bundled and (samples._BUNDLED / name).is_file():
                pending[name] = _read(samples._BUNDLED, name)
            else:
                remote.append(name)
        for index, name in enumerate(remote):
            try:
                pending[name] = _checked(name, download(name, timeout))
            except _RawUnavailable:
                pending.update(_download_archive(remote[index:], timeout))
                break
    for name, content in pending.items():
        target = _target(root, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("xb") as f:
                f.write(content)
        except FileExistsError:
            _read(root, name)  # Concurrent imports must agree.
    return root


def example_status(*, root: str | Path | None = None) -> dict[str, Any]:
    """List available component names, local completeness and the pinned source revision."""
    base = examples_dir() if root is None else Path(root).expanduser().resolve()
    present = set()
    changed = []
    for name in _ALL:
        if not (base / name).is_file():
            continue
        try:
            _read(base, name)
        except (ValueError, OSError):
            changed.append(name)
        else:
            present.add(name)
    bundled: set[str] = set()
    if root is None and not os.getenv("FLET_ANIM_EXAMPLES"):
        for key in samples.bundled_samples():
            if (base / SAMPLES[key]).exists():
                continue
            try:
                for name in _ASSETS[key]:
                    _read(samples._BUNDLED, name)
            except (ValueError, OSError):
                changed.append(name)
            else:
                bundled.add(key)
    return {
        "directory": str(base),
        "changed": changed,
        "revision": _manifest()["revision"],
        "components": {
            key: {
                "ready": key in bundled or all(p in present for p in group),
                "files": len(set(group)),
                "bundled": key in bundled,
            }
            for key, group in _GROUPS.items()
        },
    }


def _run(name: str, args: list[str], root: Path) -> int:
    """Only an explicit CLI run may start a previously verified example."""
    import subprocess
    import tempfile

    if name not in _DEMOS and name != "pet":
        raise ValueError(f"Not a runnable example: {name}")
    names = _selection((name,))
    if name == "actions" or (name in ("companion", "export") and args):
        # The action browser can open a file picker without any sample files.
        # Other demos accept a user model on the command line.
        names = tuple(n for n in names if n.endswith(".py") or (root / n).is_file())
    try:
        sources = {n: _read(root, n) for n in names}
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Run 'python -m flet_anim examples fetch {name}' first.") from exc
    # Stage only authenticated files. An unrelated module in the download
    # directory cannot shadow imports made by a demo.
    with tempfile.TemporaryDirectory(prefix="flet-anim-demo-") as work:
        stage = Path(work)
        for relative, data in sources.items():
            dest = stage / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        env = dict(os.environ, FLET_ANIM_EXAMPLES=str(stage))
        for key in ("PYTHONPATH", "GH_TOKEN", "GITHUB_TOKEN"):
            env.pop(key, None)
        return subprocess.run(
            [sys.executable, str(stage / names[0]), *args], env=env, check=False
        ).returncode
