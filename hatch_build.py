"""Local platform wheels are opt-in. The portable wheel needs no compiler."""

import os
import runpy
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if os.environ.get("FLET_ANIM_BUNDLE_SPINE") != "1":
            return
        src = Path(self.root) / "src/flet_anim/spine"
        runtime = runpy.run_path(str(src / "runtime.py"))
        platform = runpy.run_path(str(src / "platforms.py"))
        tag = platform["native_tag"]()
        abi = f"abi{runtime['ABI']}"
        base = Path(os.environ.get("FLET_SPINE_HOME", Path(self.root) / ".native")) / abi
        for family in runtime["PINS"]:
            for file in (runtime["LIBRARY"], "LICENSE.spine-runtimes", "source.txt"):
                path = base / family / file
                if not path.is_file():
                    raise FileNotFoundError(f"Build all Spine bridges first. Missing {path}")
                if file == runtime["LIBRARY"]:
                    platform["check_library"](path)
                build_data["force_include"][str(path)] = (
                    f"flet_anim/spine/runtime/{abi}/{family}/{file}"
                )
        build_data["pure_python"] = False
        build_data["tag"] = "py3-none-" + tag
