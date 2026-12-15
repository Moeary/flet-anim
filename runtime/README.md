# FletAnim Spine runtime

This local, platform-specific wheel provides Spine bridges for the matching version of FletAnim. It has no user-facing Python API. Install it alongside `flet-anim[spine]` or `flet-anim[all]` if you prefer prebuilt local libraries. The alternative is `python -m flet_anim build-spine 4.2` for an individual runtime.

Build from the parent checkout with `pixi run native` followed by `pixi run native-wheel`. The source distribution of FletAnim includes the build scripts. The runtime wheel includes version-specific Spine notices and source provenance. Consult the [Spine Runtimes License Agreement](https://esotericsoftware.com/spine-runtimes-license) and the accompanying terms before use or distribution. The bridge source is Apache-2.0. That license does not cover the linked Spine Runtimes.
