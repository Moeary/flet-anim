"""Build a local Android live wallpaper APK with the project's pinned C++ runtimes."""

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from release_files import DIST, ROOT, VERSION

from flet_anim.live2d import build as cubism
from flet_anim.spine import build as spine
from flet_anim.spine.platforms import digest

SOURCE = ROOT / "android/wallpaper"
NATIVE = ROOT / ".native"
HOME = NATIVE / "android"
ABIS = ("arm64-v8a", "x86_64")
CORE = "libLive2DCubismCore.so"


def run(*args: str | Path) -> None:
    subprocess.run(list(map(str, args)), check=True)


def dependencies(sdk: Path, offline: bool) -> Path:
    """Only public, hash-checked runtime sources and an explicitly supplied Cubism SDK."""
    cache = NATIVE / "cache"
    framework = cache / f"{cubism.FRAMEWORK}.zip"
    previous = cubism.runtime_home() / "cache" / framework.name
    framework = cubism.fetch(
        cubism.FRAMEWORK_URL,
        previous if previous.exists() else framework,
        offline,
        cubism.FRAMEWORK_SHA256,
    )
    pins = {family: spine.fetch(family, cache, offline) for family in spine.PINS}
    with tempfile.TemporaryDirectory(dir=HOME) as scratch:
        path = Path(scratch)
        if sdk.is_file():
            cubism.unpack(sdk, path / "core", lambda parts: cubism._core_member(parts, CORE))
            sdk = path / "core"
        core = cubism.find_core(sdk)
        paths = [
            Path("include/Live2DCubismCore.h"),
            Path("LICENSE.md"),
            Path("RedistributableFiles.txt"),
            *(Path("dll/android") / abi / CORE for abi in ABIS),
        ]
        allowed = (core / "RedistributableFiles.txt").read_text(encoding="utf-8-sig").splitlines()
        for name in paths:
            if name.suffix == ".so" and f"- {name.as_posix()}" not in allowed:
                raise ValueError(f"{name} is missing from Core/RedistributableFiles.txt")
        identity = (cubism.FRAMEWORK, spine.PINS, [digest(core / name) for name in paths])
        key = hashlib.sha256(repr(identity).encode()).hexdigest()[:16]
        deps = HOME / f"deps-{key}"
        if not deps.is_dir():
            out = path / "deps"
            cubism.unpack(framework, out / "framework", cubism._framework_member)
            for family, archive in pins.items():
                spine.unpack(archive, out / ("spine" + family.replace(".", "")))
            for name in paths:
                dest = out / "core" / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(core / name, dest)
            out.rename(deps)
        return deps


def native(ndk: Path, deps: Path, abi: str, lib: Path, jobs: int) -> None:
    obj = HOME / f"obj-{abi}"
    run(
        "cmake",
        "-G",
        "Ninja",
        "-S",
        SOURCE,
        "-B",
        obj,
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_TOOLCHAIN_FILE={ndk / 'build/cmake/android.toolchain.cmake'}",
        f"-DANDROID_ABI={abi}",
        "-DANDROID_PLATFORM=android-28",
        "-DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON",
        f"-DDEPS={deps}",
    )
    run("cmake", "--build", obj, "--parallel", str(jobs))
    suffix = ".exe" if sys.platform == "win32" else ""
    (strip,) = (ndk / "toolchains/llvm/prebuilt").glob(f"*/bin/llvm-strip{suffix}")
    lib.mkdir(parents=True)
    for name in ("wall", *("spine" + family.replace(".", "") for family in spine.PINS)):
        src = obj / f"libflet{name}.so"
        run(strip, "--strip-unneeded", "-o", lib / src.name, src)
    shutil.copyfile(deps / "core/dll/android" / abi / CORE, lib / CORE)
    for library in lib.glob("*.so"):
        check_elf(library, abi)


def check_elf(path: Path, abi: str) -> None:
    from elftools.elf.elffile import ELFFile

    with path.open("rb") as handle:
        elf = ELFFile(handle)
        expected = {"arm64-v8a": "EM_AARCH64", "x86_64": "EM_X86_64"}[abi]
        if elf.header.e_machine != expected:
            raise ValueError(f"Wrong architecture for {path}")
        for segment in elf.iter_segments():
            if segment["p_type"] == "PT_LOAD" and segment["p_align"] < 16384:
                raise ValueError(f"Expected 16 KiB load alignment in {path}")


def assets(deps: Path, ndk: Path, out: Path) -> None:
    out.mkdir()
    with zipfile.ZipFile(out / "lumi.zip", "w", zipfile.ZIP_DEFLATED) as zip_file:
        for name in ("lumi.json", "lumi.atlas", "lumi.png"):
            zip_file.write(ROOT / "examples/lumi" / name, name)
    notices = {
        f"FletAnim {VERSION}": ROOT / "LICENSE",
        "Third-party terms": ROOT / "THIRD_PARTY.md",
        f"Cubism Native Framework {cubism.FRAMEWORK}": deps / "framework/LICENSE.md",
        "Cubism Core": deps / "core/LICENSE.md",
    }
    for family, (commit, _) in spine.PINS.items():
        path = deps / ("spine" + family.replace(".", ""))
        notices[f"Spine {family} {commit}"] = path / "LICENSE.spine-runtimes"
    lines = [f"{name}\n\n{path.read_text(encoding='utf-8-sig')}" for name, path in notices.items()]
    lines.append("Additional Android NDK notices are in assets/NOTICE and assets/NOTICE.toolchain.")
    (out / "licenses.txt").write_text("\n\n".join(lines), encoding="utf-8")
    for name in ("NOTICE", "NOTICE.toolchain"):
        shutil.copyfile(ndk / name, out / name)


def package(sdk: Path, tools: Path, work: Path) -> Path:
    def program(name: str) -> Path:
        suffix = ".bat" if name in ("d8", "apksigner") else ".exe"
        return tools / (name + suffix if sys.platform == "win32" else name)

    android = sdk / "platforms/android-35/android.jar"
    resources = work / "res"
    shutil.copytree(SOURCE / "res", resources)
    (resources / "drawable-nodpi").mkdir()
    shutil.copyfile(ROOT / "examples/icon.png", resources / "drawable-nodpi/icon.png")
    compiled = work / "resources.zip"
    java = work / "gen"
    classes = work / "classes"
    dex = work / "dex"
    for folder in (java, classes, dex):
        folder.mkdir()
    apk = work / "unsigned.apk"
    run(program("aapt2"), "compile", "--dir", resources, "-o", compiled)
    major, minor, patch = map(int, VERSION.split("."))
    run(
        program("aapt2"),
        "link",
        "-I",
        android,
        "-o",
        apk,
        "--manifest",
        SOURCE / "AndroidManifest.xml",
        "--min-sdk-version",
        "28",
        "--target-sdk-version",
        "35",
        "--version-name",
        VERSION,
        "--version-code",
        str(10000 * major + 100 * minor + patch),
        "-A",
        work / "assets",
        "--java",
        java,
        compiled,
    )
    run(
        "javac",
        "-encoding",
        "UTF-8",
        "-source",
        "8",
        "-target",
        "8",
        "-bootclasspath",
        os.pathsep.join(map(str, (android, tools / "core-lambda-stubs.jar"))),
        "-d",
        classes,
        *sorted(java.rglob("*.java")),
        *sorted((SOURCE / "src").rglob("*.java")),
    )
    run(
        program("d8"),
        "--min-api",
        "28",
        "--lib",
        android,
        "--output",
        dex,
        *sorted(classes.rglob("*.class")),
    )
    with zipfile.ZipFile(apk, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.write(dex / "classes.dex", "classes.dex")
        for path in sorted((work / "lib").rglob("*.so")):
            archive.write(path, path.relative_to(work).as_posix())
    aligned = work / "aligned.apk"
    run(program("zipalign"), "-P", "16", "4", apk, aligned)
    # Only a throwaway, project-local debug identity. Never read a user's signing keys.
    key = HOME / "debug.jks"
    if not key.exists():
        run(
            "keytool",
            "-genkeypair",
            "-keystore",
            key,
            "-alias",
            "debug",
            "-storepass",
            "android",
            "-keypass",
            "android",
            "-keyalg",
            "RSA",
            "-keysize",
            "3072",
            "-validity",
            "3650",
            "-dname",
            "CN=FletAnim Local Debug",
        )
    signed = work / "signed.apk"
    run(
        program("apksigner"),
        "sign",
        "--ks",
        key,
        "--ks-pass",
        "pass:android",
        "--v4-signing-enabled",
        "false",
        "--out",
        signed,
        aligned,
    )
    run(program("apksigner"), "verify", "--verbose", signed)
    run(program("zipalign"), "-c", "-P", "16", "4", signed)
    return signed


def verify_payload(apk: Path, targets: tuple[str, ...]) -> None:
    """Check the signed APK, including the source of the only bundled model."""
    libraries = {CORE, "libfletwall.so"}
    libraries.update("libfletspine" + family.replace(".", "") + ".so" for family in spine.PINS)
    expected = {f"lib/{abi}/{name}" for abi in targets for name in libraries}
    with zipfile.ZipFile(apk) as package:
        names = package.namelist()
        if len(names) != len(set(names)) or package.testzip():
            raise ValueError("Broken APK or duplicate entries")
        if not {"AndroidManifest.xml", "classes.dex", "resources.arsc"}.issubset(names):
            raise ValueError("Incomplete Android application")
        if {name for name in names if name.startswith("lib/")} != expected:
            raise ValueError("Unexpected Android runtime set")
        if {name for name in names if name.startswith("assets/")} != {
            "assets/NOTICE",
            "assets/NOTICE.toolchain",
            "assets/licenses.txt",
            "assets/lumi.zip",
        }:
            raise ValueError("Unexpected Android assets")
        for name in ("NOTICE", "NOTICE.toolchain", "licenses.txt"):
            if not package.getinfo(f"assets/{name}").file_size:
                raise ValueError(f"Empty Android notice: {name}")
        with zipfile.ZipFile(io.BytesIO(package.read("assets/lumi.zip"))) as model:
            if sorted(model.namelist()) != ["lumi.atlas", "lumi.json", "lumi.png"]:
                raise ValueError("Unexpected files in the Android sample")
            for name in model.namelist():
                if model.read(name) != (ROOT / "examples/lumi" / name).read_bytes():
                    raise ValueError(f"Sample changed during APK build: {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sdk",
        type=Path,
        default=os.getenv("CUBISM_SDK"),
        help="Cubism SDK for Native 5-r.5 or newer (ZIP, SDK or Core directory)",
    )
    parser.add_argument("--abi", choices=("universal", *ABIS), default="universal")
    parser.add_argument("--build-tools", default="35.0.0")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if not args.sdk or not args.sdk.exists():
        parser.error("Set CUBISM_SDK or pass --sdk pointing to your Cubism SDK for Native")
    if not os.getenv("ANDROID_HOME") or not os.getenv("ANDROID_NDK_HOME"):
        parser.error("Set ANDROID_HOME and ANDROID_NDK_HOME (SDK 35 and NDK r27c or newer)")
    if args.jobs < 1:
        parser.error("--jobs must be a positive number")
    sdk = Path(os.environ["ANDROID_HOME"]).resolve()
    ndk = Path(os.environ["ANDROID_NDK_HOME"]).resolve()
    tools = sdk / "build-tools" / args.build_tools
    if not (sdk / "platforms/android-35/android.jar").is_file() or not tools.is_dir():
        parser.error("Install Android SDK Platform 35 and Build Tools " + args.build_tools)
    if not (ndk / "build/cmake/android.toolchain.cmake").is_file():
        parser.error("ANDROID_NDK_HOME must point to the NDK installation")
    HOME.mkdir(parents=True, exist_ok=True)
    deps = dependencies(args.sdk.resolve(), args.offline)
    with tempfile.TemporaryDirectory(dir=HOME) as scratch:
        work = Path(scratch)
        targets = ABIS if args.abi == "universal" else (args.abi,)
        for abi in targets:
            native(ndk, deps, abi, work / "lib" / abi, args.jobs)
        assets(deps, ndk, work / "assets")
        apk = package(sdk, tools, work)
        verify_payload(apk, targets)
        DIST.mkdir(exist_ok=True)
        out = DIST / f"FletAnim-Wallpaper-{VERSION}-{args.abi}-debug.apk"
        apk.replace(out)
        checksum = digest(out)
        out.with_suffix(".apk.sha256").write_text(f"{checksum}  {out.name}\n", encoding="ascii")
        print(f"{out}\nSHA256 {checksum}")


if __name__ == "__main__":
    main()
