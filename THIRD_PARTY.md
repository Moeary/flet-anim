# FletAnim dependency notices

This is a local development build. It does not grant rights to commercial SDKs, third-party code or model assets. Review the terms for the particular use and distribution channel before releasing binaries.

## Included sources and runtimes

- **Flet Rive** — the unmodified Flutter binding from the Flet contributors' [flet-rive 1.1.4 wheel](https://pypi.org/project/flet-rive/1.1.4/). The Dart files, Flutter manifest, Apache-2.0 license and provenance notice are in `flutter/flet_rive` in the wheel and `src/flutter/flet_rive` in the repository. They are used for Flet desktop builds. Rive support also depends on the [Rive Flutter runtime](https://pub.dev/packages/rive/license).
- **Spine** — each platform-specific wheel contains four bridges compiled from pinned [Esoteric Software spine-cpp](https://github.com/EsotericSoftware/spine-runtimes) revisions. Each runtime has its own `LICENSE.spine-runtimes` and `source.txt` next to its shared library under `flet_anim/spine/runtime/abi2/<version>`. The portable wheel includes the C++ bridge source and build tool. Check the [Spine Runtimes License Agreement](https://esotericsoftware.com/spine-runtimes-license) and the accompanying version-specific notices.

## External dependencies

- **Live2D** — [live2d-py](https://github.com/EasyLive2D/live2d-py) 1.1.x provides Python bindings and native support. The optional `build-live2d` command compiles the binding on the user’s machine from pinned sources. It disables OpenGL debug callbacks and adapts legacy framebuffer entry points on macOS. The FletAnim wheels include neither the Live2D binding nor Cubism Core. The wrapper's license does not replace terms for Cubism SDK components. See the [Live2D Cubism licensing information](https://www.live2d.com/en/sdk/license/).
- **Lottie** — [rlottie-python](https://pypi.org/project/rlottie-python/1.3.8/) provides the ctypes interface to [rlottie](https://github.com/Samsung/rlottie). Consult the license and source for both the Python wrapper and its included native code. The Python wrapper ships an LGPL 2.1 license.
- **Flet and rendering** — [Flet](https://github.com/flet-dev/flet), Flutter, GLFW, PyOpenGL, Pillow and NumPy have independent licenses. The offline kit preserves dependency wheels and the Flet desktop archive as originally distributed. The packaged Studio uses the Flet toolchain's embedded runtime and dependencies. Keep all applicable notices.

## Samples

The Lumi, Ray, Scout, Orbit and Orbs sample files are generated locally by the scripts in `examples/`. They contain no user-provided artwork or commercial character models. No Live2D model is supplied. Use appropriate local test data.
