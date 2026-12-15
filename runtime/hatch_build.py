"""Include only the native bridges and their exact notices in the runtime wheel."""

import os
import runpy
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        repo = Path(self.root).resolve().parent
        src = repo / "src/flet_anim/spine"
        runtime = runpy.run_path(str(src / "runtime.py"))
        platform = runpy.run_path(str(src / "platforms.py"))
        tag = platform["native_tag"]()
        abi = f"abi{runtime['ABI']}"
        base = (
            Path(os.environ.get("FLET_SPINE_HOME") or repo / ".native").expanduser().resolve() / abi
        )
        for family in runtime["PINS"]:
            for file in (runtime["LIBRARY"], "LICENSE.spine-runtimes", "source.txt"):
                path = base / family / file
                if not path.is_file():
                    raise FileNotFoundError(f"Build all Spine bridges first. Missing {path}")
                if file == runtime["LIBRARY"]:
                    platform["check_wheel_library"](path, tag)
                    exports = path.read_bytes()
                    if not all(
                        symbol in exports
                        for symbol in (
                            b"fs_inspect_version",
                            b"fs_inspect_source",
                            b"fs_inspect_setup",
                            b"fs_inspect_pose",
                            b"fs_control_version",
                        )
                    ):
                        raise RuntimeError(
                            f"Outdated Spine {family} bridge. Rebuild with "
                            f"python -m flet_anim build-spine {family}."
                        )
                build_data["force_include"][str(path)] = (
                    f"flet_anim_spine_runtime/{abi}/{family}/{file}"
                )
        build_data["pure_python"] = False
        build_data["tag"] = "py3-none-" + tag
