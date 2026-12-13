"""Opt-in local live2d-py build for older desktop OpenGL implementations.

Build the Python binding with its OpenGL debugging hooks disabled. The
Cubism libraries are used as supplied. No SDK files go into FletAnim wheels.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath

from ..spine.platforms import check_library
from .runtime import VERSION, sdk_home

ARCHIVE = f"live2d_py-{VERSION}.tar.gz"
CONFIG_URL = f"https://raw.githubusercontent.com/EasyLive2D/live2d-py/v{VERSION}/cmake/"
INPUTS = {
    ARCHIVE: (
        "https://files.pythonhosted.org/packages/a2/52/"
        "4655c6d861d0b6ad5984d6bc59a45bac7221bb0c4d8373d971e6e5ee4a1d/" + ARCHIVE,
        "ef3776034a3e0e0b128819e85e6fba875f008f138812f49b164f34505174e7fe",
    ),
    "Config.cmake": (
        CONFIG_URL + "Config.cmake",
        "37a985d7810481c8061368cc4a42faca82274f5483aa928533230313b68dd243",
    ),
    "VersionCheck.cmake": (
        CONFIG_URL + "VersionCheck.cmake",
        "e75b88c02bb8e6ecc301aaadf08b9b50426f771372d956c46841e6415e474aca",
    ),
}


def fetch(cache, name, offline):
    url, expected = INPUTS[name]
    target = cache / name
    if not target.is_file():
        if offline:
            raise FileNotFoundError(target)
        cache.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {url}", flush=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / name
            with urllib.request.urlopen(url, timeout=120) as src, part.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            if name.endswith(".cmake"):
                part.write_bytes(part.read_bytes().rstrip() + b"\n")
            with part.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"Unexpected SHA256 for {url}")
            part.replace(target)
    with target.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected SHA256 for {target}")
    return target


def unpack(archive, root):
    with tarfile.open(archive, "r:gz") as source:
        for member in source:
            if member.isdir():
                continue
            path = PurePosixPath(member.name)
            if (
                not member.isfile()
                or path.is_absolute()
                or ".." in path.parts
                or path.parts[0] != f"live2d_py-{VERSION}"
            ):
                raise ValueError("Unexpected path in source archive")
            # Never take an existing Python binding from the source distribution.
            if path.name in ("_live2d.so", "_live2d.pyd"):
                continue
            target = root.joinpath(*path.parts[1:])
            if not target.resolve().is_relative_to(root.resolve()):
                raise ValueError("Unexpected output path")
            target.parent.mkdir(parents=True, exist_ok=True)
            stream = source.extractfile(member)
            if stream is None:
                raise ValueError("Missing regular file in source archive")
            with stream as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def configure_sources(root):
    # The PyPI sdist omits the test project and formatting targets.
    cmake = root / "CMakeLists.txt"
    lines = cmake.read_text("utf-8").splitlines()
    cmake.write_text(
        "\n".join(
            line
            for line in lines
            if not line.startswith(("add_subdirectory(tests/cpp", "include(cmake/Format.cmake)"))
        )
        + "\n",
        encoding="utf-8",
    )
    if sys.platform == "darwin":
        # The legacy profile can expose the same FBO calls with EXT suffixes only.
        loader = root / "Live2D/Glad/src/glad.c"
        source = loader.read_text("utf-8")
        marker = "load_GL_EXT_framebuffer_object(load);"
        if source.count(marker) != 1:
            raise ValueError("Unexpected OpenGL loader version")
        aliases = [
            f"if (!glad_gl{fn}) glad_gl{fn} = glad_gl{fn}EXT;"
            for fn in (
                "GenFramebuffers",
                "DeleteFramebuffers",
                "BindFramebuffer",
                "CheckFramebufferStatus",
                "FramebufferTexture2D",
                "GenRenderbuffers",
                "DeleteRenderbuffers",
                "BindRenderbuffer",
                "RenderbufferStorage",
                "FramebufferRenderbuffer",
            )
        ]
        loader.write_text(source.replace(marker, "\n".join([marker, *aliases])), encoding="utf-8")


def build(cache: Path, offline: bool, jobs: int) -> Path:
    if sys.platform not in ("darwin", "linux"):
        raise RuntimeError("Use the live2d-py wheel on Windows")
    home = sdk_home()
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="flet-anim-live2d-") as temp:
        base = Path(temp)
        root, out = base / "src", base / "out"
        unpack(fetch(cache, ARCHIVE, offline), root)
        for name in ("Config.cmake", "VersionCheck.cmake"):
            shutil.copy2(fetch(cache, name, offline), root / "cmake" / name)
        configure_sources(root)
        flags: list[str] = []
        if sys.platform == "darwin":
            flags.append("-DCMAKE_SHARED_LINKER_FLAGS=-undefined dynamic_lookup")
        subprocess.run(
            [
                "cmake",
                "-S",
                root,
                "-B",
                out,
                "-DDEBUG_ENABLE_CALLSTACK=OFF",
                "-DCMAKE_BUILD_TYPE=Release",
                f"-DPYTHON_INSTALLATION_PATH={sys.base_prefix}",
                *flags,
            ],
            check=True,
        )
        subprocess.run(
            ["cmake", "--build", out, "--config", "Release", "--parallel", str(jobs)], check=True
        )
        library = root / "package/live2d/_live2d.so"
        check_library(library)
        # Stage the binding without replacing the installed PyPI distribution.
        with tempfile.TemporaryDirectory(dir=home) as temp_package:
            stage = Path(temp_package) / "live2d"
            stage.mkdir()
            for name in ("__init__.py", "_live2d.so"):
                shutil.copy2(library.parent / name, stage / name)
            shutil.copytree(library.parent / "FrameworkShaders", stage / "FrameworkShaders")
            subprocess.run(
                [sys.executable, "-c", f"import live2d; assert live2d.__version__ == '{VERSION}'"],
                cwd=temp_package,
                check=True,
            )
            dest = home / "live2d"
            # Copy the binary last so a failed compiler never clobbers a working SDK.
            dest.mkdir(exist_ok=True)
            shutil.copytree(
                stage / "FrameworkShaders", dest / "FrameworkShaders", dirs_exist_ok=True
            )
            for name in ("__init__.py", "_live2d.so"):
                (stage / name).replace(dest / name)
    return home


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 6))
    parser.add_argument("--cache", type=Path, default=sdk_home() / "cache")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    print("Local Live2D binding installed at", build(args.cache, args.offline, args.jobs))


if __name__ == "__main__":
    main()
