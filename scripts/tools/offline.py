"""Build an offline install set from the runtime subset of the Pixi lock."""

import concurrent.futures
import hashlib
import shutil
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

import yaml
from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from release_files import MAIN_WHEEL, ROOT, VERSION, notices, runtime_wheel

FLET_VERSION = "1.1.4"
CLIENT_SHA = "f0bfde08366ba8995b3a5048a29c7af5703bb17e0ef99ee8537be799adc62448"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dependencies(*, environment=None):
    lock = yaml.safe_load((ROOT / "pixi.lock").read_text(encoding="utf-8"))
    artifacts = {pkg["pypi"]: pkg for pkg in lock["packages"] if "pypi" in pkg}
    for env, minor in (
        ("py311", "3.11"),
        ("py312", "3.12"),
        ("default", "3.13"),
        ("py314", "3.14"),
    ):
        if environment is not None and env != environment:
            continue
        items = lock["environments"][env]["packages"]["win-64"]
        by_name = {
            canonicalize_name(artifacts[p["pypi"]]["name"]): artifacts[p["pypi"]]
            for p in items
            if "pypi" in p
        }
        stack = [
            Requirement("flet-anim[live2d,spine,lottie,rive,wallpaper]"),
            Requirement("flet[desktop]==" + FLET_VERSION),
        ]
        seen = set()
        while stack:
            req = stack.pop()
            key = canonicalize_name(req.name)
            pkg = by_name[key]
            if key != "flet-anim" and str(pkg["version"]) not in req.specifier:
                raise RuntimeError(f"Incorrect pin for {req}")
            for extra in req.extras or {""}:
                if (key, extra) in seen:
                    continue
                seen.add((key, extra))
                context = default_environment()
                context.update(
                    python_version=minor,
                    python_full_version=minor + ".0",
                    sys_platform="win32",
                    platform_system="Windows",
                    platform_machine="AMD64",
                    os_name="nt",
                    extra=extra,
                )
                for item in pkg.get("requires_dist", []):
                    sub = Requirement(item)
                    if sub.marker is None or sub.marker.evaluate(context):
                        stack.append(sub)
            if key != "flet-anim":
                yield pkg["pypi"], pkg["sha256"]


def download(item):
    url, sha = item
    if not url.startswith(
        ("https://files.pythonhosted.org/", "https://github.com/flet-dev/flet/releases/download/")
    ):
        raise ValueError(url)
    name = Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name
    if not name.endswith((".whl", ".zip")):
        raise ValueError(name)
    cache = ROOT / ".local" / "download-cache"
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / name
    if not out.exists() or digest(out) != sha:
        for attempt in range(3):
            try:
                with tempfile.TemporaryDirectory(dir=cache) as tmp:
                    part = Path(tmp) / "partial"
                    with urllib.request.urlopen(url, timeout=120) as src, part.open("wb") as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
                    if digest(part) != sha:
                        raise ValueError(f"Checksum mismatch for {name}")
                    part.replace(out)
                break
            except OSError:
                if attempt == 2:
                    raise
    return out


def main():
    local = [MAIN_WHEEL, runtime_wheel()]
    for path in local:
        if not path.is_file():
            raise FileNotFoundError("Build with pixi run native-wheel first")
    urls = set(dependencies())
    urls.add(
        (
            f"https://github.com/flet-dev/flet/releases/download/v{FLET_VERSION}/flet-windows.zip",
            CLIENT_SHA,
        )
    )
    print(f"Verifying {len(urls)} upstream archives", flush=True)
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        files = list(pool.map(download, sorted(urls)))
    target = ROOT / "dist" / "offline"
    target.mkdir(parents=True, exist_ok=True)
    permitted = {p.name for p in [*local, *files]}
    extra = [p.name for p in target.glob("*.whl") if p.name not in permitted]
    if extra:
        raise ValueError(f"Unexpected wheels in offline staging directory: {extra}")
    for source in [*local, *files]:
        shutil.copy2(source, target / source.name)
    script = """from pathlib import Path
import hashlib,sys,subprocess,os
root=Path(__file__).resolve().parent
if sys.platform!='win32' or not (3,11)<=sys.version_info[:2]<=(3,14) or sys.maxsize<=2**32:
    raise SystemExit("Use 64-bit Windows CPython 3.11-3.14.")
for line in (root/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
    expected,name=line.split('  ',1)
    with (root/name).open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=expected:raise ValueError(name)
subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','--no-index','--find-links',str(root),
    'flet-anim[all]==VERSION','flet-anim-spine-runtime==VERSION','flet[desktop]==FLETVER'],check=True)
subprocess.run([sys.executable,'-m','pip','check'],check=True)
os.environ['FLET_CLIENT_URL']=(root/'flet-windows.zip').as_uri()
subprocess.run([sys.executable,'-c','import flet_desktop;print(flet_desktop.ensure_client_cached())'],check=True)
print('Ready. Try python -m flet_anim doctor --strict')
"""
    (target / "install.py").write_text(
        script.replace("VERSION", VERSION).replace("FLETVER", FLET_VERSION), encoding="utf8"
    )
    (target / "README.txt").write_text(
        "FletAnim for Windows x64 / standard CPython 3.11-3.14\n\n"
        "Use a clean virtual environment with pip. No compiler is required.\n"
        "  python -m venv .venv\n  .venv\\Scripts\\python.exe install.py\n"
        "  .venv\\Scripts\\python.exe -m flet_anim doctor --strict\n"
        "\nNo demo assets are installed. Use your own model, or explicitly fetch examples.\n"
        "  .venv\\Scripts\\python.exe -m flet_anim examples fetch companion --source PATH_TO_CHECKOUT\n"
        "  .venv\\Scripts\\python.exe -m flet_anim examples run companion\n"
        "\nInstall.py checks the included files, installs into the selected Python and prepares the local Flet client.\n"
        "See the project notices and the individual third-party licenses before redistribution.\n",
        encoding="utf-8",
    )
    if (target / "examples").exists() or any(target.glob("**/*.png")):
        raise ValueError(
            "Choose a clean offline stage. Examples belong in the optional source archive."
        )
    notices(target)
    (target / "SHA256SUMS").write_text(
        "".join(
            f"{digest(p)}  {p.relative_to(target).as_posix()}\n"
            for p in sorted(target.rglob("*"))
            if p.is_file() and p.name != "SHA256SUMS"
        ),
        encoding="utf-8",
    )
    print(target)


if __name__ == "__main__":
    main()
