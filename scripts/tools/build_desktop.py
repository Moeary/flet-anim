"""Build one desktop wheel from checked local runtimes without publishing it."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from dataclasses import dataclass
from email.parser import BytesParser
from pathlib import Path

from check_pypi import INFO, INFO_FILES, check_record, package_sources
from hatchling.builders.wheel import WheelBuilder
from packaging.requirements import Requirement
from release_files import DIST, ROOT, VERSION

from flet_anim import examples, samples
from flet_anim.live2d import build as cubism
from flet_anim.live2d import runtime as live2d
from flet_anim.spine import platforms
from flet_anim.spine import runtime as spine

OUTPUT = DIST / "desktop"
PACKAGE = ROOT / "src/flet_anim"
LICENSE = (
    "Apache-2.0 AND LicenseRef-Spine-Runtimes AND "
    "LicenseRef-Live2D-Proprietary AND LicenseRef-Live2D-Open"
)


@dataclass(frozen=True)
class DesktopBuild:
    target: platforms.BuildTarget
    spine_home: Path
    cubism_home: Path
    zig: bool = False

    @classmethod
    def host(cls):
        return cls(platforms.BuildTarget(), spine.runtime_home(), live2d.runtime_home())

    @property
    def core(self) -> Path:
        return self.cubism_home / live2d.core_filename(self.target.system)

    @property
    def runtime_name(self) -> str:
        return f"cubism-{self.target.system}-{self.target.machine}"

    @property
    def tag(self) -> str:
        os_name, arch = self.target.system, self.target.machine
        tag = platforms.native_tag(os_name, arch)
        if os_name == "darwin":
            # pip generates only major.0 tags from macOS 11 on. A universal
            # Core can have a different deployment floor in each slice.
            major, minor, patch = platforms.macos_minimum(self.core, arch)
            floor = max(int(tag.split("_")[1]), major + bool(minor or patch))
            if 16 <= floor <= 25:  # The successor of macOS 15 is macOS 26.
                floor = 26
            tag = f"macosx_{floor}_0_{arch}"
        elif os_name == "linux" and self.zig:
            # Provisional until auditwheel checks the finished archive.
            tag = tag.replace("linux_", "manylinux_2_28_")
        return f"py3-none-{tag}"


def wheel_path(build: DesktopBuild | None = None) -> Path:
    return OUTPUT / f"flet_anim-{VERSION}-{(build or DesktopBuild.host()).tag}.whl"


def install_notes(wheel: Path | None = None) -> str:
    """Use the same pre-download notice and install command in both locations."""
    template = Path(__file__).with_name("desktop_install.md").read_text("utf8")
    local = f"./{wheel.name}" if wheel else f'--find-links=. "flet-anim=={VERSION}"'
    return template.replace("{local_install}", local)


def check_binary(path: Path, tag: str, build: DesktopBuild, *symbols: bytes) -> None:
    target = build.target
    platforms.check_wheel_library(
        path, tag.removeprefix("py3-none-"), system=target.system, machine=target.machine
    )
    data = path.read_bytes()
    # A generic /tmp path is valid in a runtime. Look for this project's
    # temporary build trees and absolute source paths, with either separator.
    tmp = Path(tempfile.gettempdir())
    prefixes = {
        str(parent / prefix) if prefix else str(parent) + os.sep
        for root, prefix in (
            (ROOT, ""),
            (Path.home(), ""),
            (tmp, "flet-live2d-"),
            (tmp, "flet-spine-"),
        )
        for parent in (root, root.resolve())
        if prefix or len(parent.parts) > 1
    }
    if any(p.encode() in data or p.replace(os.sep, "/").encode() in data for p in prefixes):
        raise ValueError(f"Build machine path embedded in {path.name}")
    if build.zig and target.system == "win32":
        import pefile

        with pefile.PE(str(path)) as pe:
            imports = {entry.dll.decode("ascii").lower() for entry in pe.DIRECTORY_ENTRY_IMPORT}
            extra = {
                item
                for item in imports
                if item not in {"kernel32.dll", "ucrtbase.dll"}
                and not item.startswith("api-ms-win-crt-")
            }
            if extra:
                raise ValueError(f"Unexpected Windows dependencies of {path.name}: {extra}")
            found = {item.name for item in pe.DIRECTORY_ENTRY_EXPORT.symbols}
        missing = set(symbols) - found
    elif build.zig and target.system == "linux":
        from elftools.elf.elffile import ELFFile

        with path.open("rb") as stream:
            exports = ELFFile(stream).get_section_by_name(".dynsym")
            if exports is None:
                raise ValueError(f"Missing ELF dynamic symbol table in {path.name}")
            found = {
                item.name.encode()
                for item in exports.iter_symbols()
                if item["st_shndx"] != "SHN_UNDEF"
                and item["st_other"]["visibility"] in {"STV_DEFAULT", "STV_PROTECTED"}
                and item["st_info"]["bind"] in {"STB_GLOBAL", "STB_WEAK"}
            }
        missing = set(symbols) - found
    elif target.system == sys.platform == "darwin":
        result = subprocess.run(["nm", "-arch", target.machine, "-gU", path], capture_output=True)
        if result.returncode:
            raise ValueError(f"Cannot read {target.machine} exports from {path.name}")
        found = {
            line.split()[-1].removeprefix(b"_")
            for line in result.stdout.splitlines()
            if line.strip()
        }
        missing = set(symbols) - found
    else:
        missing = {symbol for symbol in symbols if symbol not in data}
    if missing:
        raise ValueError(f"Outdated runtime {path}, missing {missing}")


def audit_linux(wheel: Path) -> None:
    """Allow a manylinux tag only after an independent check of the compiled ELF files."""
    result = subprocess.run(
        [sys.executable, "-m", "auditwheel", "show", "--json", str(wheel)],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError(f"auditwheel failed for {wheel.name}: {result.stderr}")
    report = json.loads(result.stdout)
    match = re.fullmatch(r"manylinux_2_(\d+)_(x86_64|aarch64)", report["overall_tag"])
    if (
        not match
        or int(match[1]) > 28
        or not wheel.name.endswith(f"_{match[2]}.whl")
        or report["external_libs"]
        or report["unsupported_isa"]
    ):
        raise ValueError(f"Cannot ship {wheel.name} as manylinux_2_28: {report}")
    print(f"auditwheel: {report['overall_tag']}, no unbundled dependencies outside the policy")


def toolchain_notices(system: str) -> dict[str, Path]:
    import ziglang

    base = Path(ziglang.__file__).parent
    notices = {"LICENSE.zig": base / "LICENSE"}
    for library in ("libcxx", "libcxxabi", "libunwind"):
        notices[f"LICENSE.{library}"] = base / "lib" / library / "LICENSE.TXT"
    if system == "win32":
        notices["LICENSE.mingw-w64"] = base / "lib/libc/mingw/COPYING"
    return {f"flet_anim/_runtimes/licenses/{name}": src for name, src in notices.items()}


def payload(tag: str, build: DesktopBuild | None = None) -> dict[str, Path]:
    """Enumerate exact destinations. Never collect SDK folders or the model cache."""
    build = build or DesktopBuild.host()
    files = toolchain_notices(build.target.system) if build.zig else {}
    library = build.target.library("flet_spine")
    for family, (commit, digest) in spine.PINS.items():
        relative = f"abi{spine.ABI}/{family}"
        folder = build.spine_home / relative
        check_binary(
            folder / library,
            tag,
            build,
            b"fs_control_version",
            b"fs_inspect_version",
            b"fs_inspect_pose",
            b"fs_local_pose",
            b"fs_seek_tracks",
        )
        notice = folder / "LICENSE.spine-runtimes"
        record = platforms.bridge_record(
            PACKAGE / "spine/native", folder / library, {notice.name: notice}
        )
        source = (folder / "source.txt").read_text("utf8").splitlines()
        if source != [
            f"https://github.com/EsotericSoftware/spine-runtimes/commit/{commit}",
            f"SHA256 {digest}",
            *record.splitlines(),
        ]:
            raise ValueError(f"Incorrect Spine {family} provenance")
        for name in (library, "LICENSE.spine-runtimes", "source.txt"):
            files[f"flet_anim/_runtimes/spine/{relative}/{name}"] = folder / name

    folder = build.cubism_home
    bridge = f"abi{live2d.ABI}/{build.target.library('flet_cubism')}"
    core = build.core
    check_binary(folder / bridge, tag, build, b"fc_abi", b"fc_reset_dynamics", b"fc_start_renderer")
    check_binary(core, tag, build, b"csmGetRenderOrders")
    lines = (folder / "source.txt").read_text("utf8").splitlines()
    notices = {
        name: folder / name for name in ("LICENSE.cubism-framework.md", "LICENSE.cubism-core.md")
    }
    record = platforms.bridge_record(PACKAGE / "live2d/native", folder / bridge, notices)
    if len(lines) > 2 and re.fullmatch(r"SDK archive SHA256 [0-9a-f]{64}", lines[2]):
        lines.pop(2)
    allowed = {
        f"Cubism Core dll/{platform}/{core.name} SHA256 {platforms.digest(core)}"
        for platform in cubism._candidates(build.target.system, build.target.machine)
    }
    if not any(
        lines
        == [
            f"https://github.com/Live2D/CubismNativeFramework/commit/{cubism.FRAMEWORK}",
            f"SHA256 {cubism.FRAMEWORK_SHA256}",
            entry,
            "Listed in RedistributableFiles.txt: yes",
            *record.splitlines(),
        ]
        for entry in allowed
    ):
        raise ValueError("Rebuild Live2D with the SDK, including its RedistributableFiles.txt")
    for name in (bridge, core.name, *notices, "source.txt"):
        files[f"flet_anim/_runtimes/{build.runtime_name}/{name}"] = folder / name
    for name in examples._selection(tuple(samples.SAMPLES)):
        examples._read(ROOT / "examples", name)  # Verify pinned sizes and hashes before inclusion.
        files[f"flet_anim/_samples/{name}"] = ROOT / "examples" / name
    for path in files.values():
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or invalid desktop wheel input: {path}")
    return files


class DesktopWheel(WheelBuilder):
    def __init__(self, *args, platform_tag: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.platform_tag = platform_tag

    def get_default_build_data(self):
        return {**super().get_default_build_data(), "tag": self.platform_tag, "pure_python": False}


def check_wheel(path: Path, extra: dict[str, Path], build: DesktopBuild) -> None:
    files = package_sources() | extra
    for name in ("THIRD_PARTY.md", "docs/project/distribution.md"):
        files["flet_anim/" + name] = ROOT / name
    for name in ("LICENSE", "THIRD_PARTY.md"):
        files[f"{INFO}/licenses/{name}"] = ROOT / name
    with zipfile.ZipFile(path) as archive:
        check_record(archive)
        expected = set(files) | {f"{INFO}/{name}" for name in INFO_FILES}
        if set(archive.namelist()) != expected:
            raise ValueError(
                f"Unexpected desktop package files: {expected ^ set(archive.namelist())}"
            )
        tags = BytesParser().parsebytes(archive.read(f"{INFO}/WHEEL"))
        if tags.get_all("Tag") != [build.tag] or tags["Root-Is-Purelib"] != "false":
            raise ValueError("Desktop wheel must carry the target platform tag")
        info = BytesParser().parsebytes(archive.read(f"{INFO}/METADATA"))
        if (info["Name"], info["Version"], info["License-Expression"]) != (
            "flet-anim",
            VERSION,
            LICENSE,
        ):
            raise ValueError("Incorrect desktop package identity or licensing")
        if set(info.get_all("License-File", [])) != {"LICENSE", "THIRD_PARTY.md"}:
            raise ValueError("Missing desktop license metadata")
        if info.get_payload(decode=True).decode("utf8").strip() != install_notes(path).strip():
            raise ValueError("Desktop wheel installation notice is missing or outdated")
        requirements = [Requirement(item) for item in info.get_all("Requires-Dist")]
        base = {
            r.name.lower(): r
            for r in requirements
            if r.marker is None
            or r.marker.evaluate({"extra": "", "sys_platform": build.target.system})
        }
        required = {"flet", "pillow", "pyopengl", "numpy", "flet-rive", "rlottie-python"}
        if build.target.system != "darwin":
            required.add("glfw")
        else:
            required.add("pyobjc-framework-cocoa")
        if (
            set(base) != required
            or "desktop" not in base["flet"].extras
            or any(r.url for r in requirements)
        ):
            raise ValueError(f"Unexpected desktop requirements: {base}")
        for name, source in files.items():
            if archive.read(name) != source.read_bytes():
                raise ValueError(f"Payload differs from input: {name}")


def assemble(build: DesktopBuild) -> Path:
    target = wheel_path(build)
    extra = payload(build.tag, build)
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))
    project = config["project"]
    project["license"] = LICENSE
    project["license-files"] = ["LICENSE", "THIRD_PARTY.md"]
    project["readme"] = {"text": install_notes(target), "content-type": "text/markdown"}
    project["description"] = "FletAnim for desktop with Live2D Cubism and five Spine runtimes."
    project["dependencies"] = [
        "flet[desktop]==1.1.4" if Requirement(dep).name == "flet" else dep
        for dep in project["dependencies"]
    ]
    for kind in ("spine", "live2d", "lottie", "rive", "wallpaper"):
        for dep in project["optional-dependencies"][kind]:
            # This wheel can only be installed on its named target. Resolve
            # platform markers here so cross-platform pip downloads are also
            # independent of the OS used to assemble an offline wheelhouse.
            requirement = Requirement(dep)
            if requirement.marker and not requirement.marker.evaluate(
                {"sys_platform": build.target.system}
            ):
                continue
            requirement.marker = None
            if str(requirement) not in project["dependencies"]:
                project["dependencies"].append(str(requirement))
    includes = config["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    includes.update({str(src): name for name, src in extra.items()})
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as tmp:
        (wheel,) = DesktopWheel(str(ROOT), config=config, platform_tag=build.tag).build(
            directory=tmp
        )
        path = Path(wheel)
        if path.name != target.name:
            raise ValueError(f"Unexpected wheel name: {path.name}")
        check_wheel(path, extra, build)
        if "manylinux" in build.tag:
            audit_linux(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        path.replace(target)
        sums = Path(tmp) / (target.name + ".sha256")
        sums.write_text(f"{digest}  {target.name}\n", encoding="ascii")
        sums.replace(OUTPUT / sums.name)
        notes = Path(tmp) / target.with_suffix(".md").name
        notes.write_text(install_notes(target), encoding="utf8")
        notes.replace(OUTPUT / notes.name)
    print(f"Verified desktop wheel ({target.stat().st_size:,} bytes)\n{target}")
    return target


def main() -> None:
    try:
        assemble(DesktopBuild.host())
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(
            f"{exc}\nBuild the current bridges first with build-spine all and build-live2d --sdk PATH."
        ) from exc
    print("Review THIRD_PARTY.md before sharing. Nothing was uploaded.")


if __name__ == "__main__":
    main()
