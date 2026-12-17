# Distribution notes for FletAnim 0.8

FletAnim's own code, documentation, examples and original assets are licensed under Apache-2.0. See the `LICENSE` file. That license does not extend to the third-party components below. These notes describe the tested packages and flag checks for the distributor. They are not legal advice.

## What is in each artifact

| Artifact | Contents | Review before sharing |
| --- | --- | --- |
| `flet-anim` portable wheel and source archive | Python code, local build helpers, C++ source of both bridges, notices and a list of checksums for optional examples. No example apps, artwork, SDK binaries or copied Flutter extensions | Keep the Apache-2.0 text. Building or using the bridges also requires compliance with the Spine and Live2D terms |
| Optional examples | Selected scripts and original samples from the pinned source tree. The examples ZIP also includes the project license and source revision | Apache-2.0 |
| `flet-anim-spine-runtime` local wheel | Five compiled bridges linked with pinned spine-cpp source, each with `LICENSE.spine-runtimes` and `source.txt` | Review the Spine terms for a component intended for other developers. Keep the notices attached |
| Live2D local build | Installed outside both wheels. Compiles our bridge with the official Cubism Native Framework on the user's machine and copies Cubism Core from the SDK the user supplies, with both licenses and `source.txt` | Check the SDK terms and its `RedistributableFiles.txt` before moving files outside the build environment |
| Dynamic websites | Native rendering runs on the host. The browser receives images and any metadata shown by the app. Rive fetches a public asset and its own engine | Review server-side SDK use, public asset access and permitted use of rendered content |
| Static preview website | Flutter Web, Pyodide, browser-compatible packages, a rendered animated WebP and optional structure data | Review browser runtime notices, fonts, model-derived data and the rights to distribute all files delivered to the client |
| Studio and offline developer kit | Include third-party binaries. The kit contains dependency wheels and a Flet client archive. Studio contains the embedded Python and Flutter runtimes, native libraries and selected sample files | Treat the product and the developer kit as separate distributions. Review redistributable lists, notices, source obligations and model rights before release |

The repo's desktop workflow builds and tests locally on each runner. A separate release workflow publishes only the portable package, its source archive and the examples ZIP. Do not attach the hidden local build caches, virtual disks, diagnostic media or user models to a release.

## Spine

See the [Spine Runtimes License Agreement](https://esotericsoftware.com/spine-runtimes-license) and [Spine Editor License Agreement `2](https://esotericsoftware.com/spine-editor-license). The terms distinguish evaluation and integration, development of products containing the runtime and distribution of finished products. Section 2.4 explicitly discusses SDK and library users. Confirm the applicable editor licenses, product functionality and restrictions on editor substitutes. Do not assume that a runtime-only wheel qualifies as a finished product. Retain copyright and license texts from the exact [spine-runtimes](https://github.com/EsotericSoftware/spine-runtimes) revisions in `flet_anim_spine_runtime/abi2/<family>/`. The five versions (3.8, 4.0, 4.1, 4.2 and 4.3) carry notices from different years. Keep each notice with its own binary.

## Live2D

FletAnim contains its own C interface and no Live2D code. `build-live2d` compiles that interface with the [Cubism Native Framework](https://github.com/Live2D/CubismNativeFramework), pinned by commit and SHA-256, under the [Live2D Open Software License](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html). [Cubism Core](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) is covered by the [Live2D Proprietary Software License](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html). Each user accepts both agreements personally, in `build-live2d` or the `setup_live2d()` dialog, before anything is downloaded, built or loaded. Some businesses need a [publication license](https://www.live2d.com/en/sdk/license/) to release an application. Applications that load arbitrary models may fall under the separate [expandable application rules](https://www.live2d.com/en/sdk/license/expandable/).

The bridge loads the Core library at run time and neither links nor modifies it. FletAnim looks for Core only in its runtime folder or at a path given by the application, never in model folders. The SDK, Core and its headers, the Framework and compiled bridges are excluded from every FletAnim package.

Some control features follow ideas from [live2d-py](https://github.com/EasyLive2D/live2d-py). It is not a dependency and no code from it is included.

## Flet, Rive and rendering

- [Flet](https://github.com/flet-dev/flet/blob/main/LICENSE), the desktop client and [flet-rive 1.1.4](https://pypi.org/project/flet-rive/1.1.4/) carry Apache-2.0 terms. Only the official package installs `flutter/flet_rive`. Review the [Rive Flutter runtime](https://pub.dev/packages/rive/license) and shipped native components separately. Retain Flutter's generated notices and dependency notices.
- [rlottie-python 1.3.8](https://pypi.org/project/rlottie-python/1.3.8/) includes an LGPL 2.1 text. Check the wrapper and its bundled native build individually, including source availability, notices and the user's ability to replace covered libraries where required. Upstream [rlottie COPYING](https://github.com/Samsung/rlottie/blob/master/COPYING) describes separate terms for the renderer and third-party code.
- Check each shipped build of Python, Flutter, GLFW, PyOpenGL, NumPy, Pillow and their bundled dependencies. Preserve the distribution metadata and license files. The presence of a notice in an upstream archive is only part of a release review.

## Sample assets

Lumi, Ray, Scout, Orbit and Orbs are original test data in the repository. The optional examples, Studio and static preview may include them. The main wheel and source archive contain only the example file names and checksums. No Live2D model or external test skeleton is supplied. A right to use a runtime does not grant a right to publish models, textures, audio or output artwork.

[中文分发检查说明](docs/project/distribution.md)
