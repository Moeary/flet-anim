# Distribution notes for FletAnim 0.8

FletAnim's own code, documentation, examples and original assets are licensed under Apache-2.0. See the `LICENSE` file. That license does not extend to the third-party components below. These notes describe the tested packages and flag checks for the distributor. They are not legal advice.

**By downloading, installing or using a desktop wheel containing these runtimes, users and developers agree to the applicable terms.** Read [Cubism Core](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html), [Cubism Framework](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html), [Spine Runtimes](https://esotericsoftware.com/spine-runtimes-license) and [Spine Editor §2](https://esotericsoftware.com/spine-editor-license) first. If you disagree, do not obtain or use those components. Obtain any required editor and publication licenses separately. The portable package contains no such runtimes. Run `python -m flet_anim licenses` to display the links without loading native code.

## What is in each artifact

| Artifact | Contents | Review before sharing |
| --- | --- | --- |
| `flet-anim` portable wheel and source archive | Python code, local build helpers, C++ source of both bridges, notices and a list of checksums for optional examples. No example apps, artwork, SDK binaries or copied Flutter extensions | Keep the Apache-2.0 text. Building or using the bridges also requires compliance with the Spine and Live2D terms |
| `flet-anim` integrated desktop wheel | Python distribution, five Spine bridges, a compiled Cubism Framework bridge, the unmodified platform Core, notices and source records, plus the 12 original sample sets. pip installs the official Rive and rlottie-python packages independently | Review both vendors' licenses, downstream protection and publication conditions. Only package the Core entry listed by the corresponding SDK. Keep every component's notices with it |
| Optional examples | Selected scripts and original samples from the pinned source tree. The examples ZIP also includes the project license and source revision | Apache-2.0 |
| `flet-anim-spine-runtime` local wheel | Five compiled bridges linked with pinned spine-cpp source, each with `LICENSE.spine-runtimes` and `source.txt` | Review the Spine terms for a component intended for other developers. Keep the notices attached |
| Live2D local build | Installed outside the Python package. Compiles our bridge with the official Cubism Native Framework on the user's machine and copies Cubism Core from the SDK the user supplies, with both licenses and `source.txt` | Check the SDK terms and its `RedistributableFiles.txt` before moving files outside the build environment |
| Dynamic websites | Native rendering runs on the host. The browser receives images and any metadata shown by the app. Rive fetches a public asset and its own engine | Review server-side SDK use, public asset access and permitted use of rendered content |
| Static preview website | Flutter Web, Pyodide, browser-compatible packages, a rendered animated WebP and optional structure data | Review browser runtime notices, fonts, model-derived data and the rights to distribute all files delivered to the client |
| Studio and offline developer kit | Include third-party binaries. The kit contains dependency wheels and a Flet client archive. Studio contains the embedded Python and Flutter runtimes, native libraries and selected sample files | Treat the product and the developer kit as separate distributions. Review redistributable lists, notices, source obligations and model rights before release |

The release workflow defaults to the portable package, source archive and examples ZIP. Adding the five integrated wheels requires an explicit distributor decision after reviewing the rights for this distribution. The SDK archive, its headers and the independent runtime package are excluded. Do not attach the hidden local build caches, virtual disks, diagnostic media or user models to a release.

## Cross-compiled libraries

The Windows x64 and manylinux builds use Zig 0.14.1 and include the Zig, libc++, libc++abi and libunwind notices under `flet_anim/_runtimes/licenses/`. Windows also includes the MinGW-w64 notice. The build tools themselves are not installed with the application. The Linux ARM64 Cubism Core comes from the SDK's experimental folder. Keep its original license and inventory record with the library.

## Spine

See the [Spine Runtimes License Agreement](https://esotericsoftware.com/spine-runtimes-license) and [Spine Editor License Agreement §2](https://esotericsoftware.com/spine-editor-license). The terms distinguish evaluation and integration, development of products containing the runtime and distribution of finished products. Section 2.4 explicitly discusses SDK and library users. Confirm the applicable editor licenses, product functionality and restrictions on editor substitutes. Do not assume that a runtime-only wheel qualifies as a finished product. Retain copyright and license texts from the exact [spine-runtimes](https://github.com/EsotericSoftware/spine-runtimes) revisions in `flet_anim/_runtimes/spine/abi2/<family>/` or `flet_anim_spine_runtime/abi2/<family>/`. The five versions (3.8, 4.0, 4.1, 4.2 and 4.3) carry notices from different years. Keep each notice with its own binary.

## Live2D

FletAnim supplies its own C interface. `build-live2d` compiles that interface with the [Cubism Native Framework](https://github.com/Live2D/CubismNativeFramework), pinned by commit and SHA-256, under the [Live2D Open Software License](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html). [Cubism Core](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) is covered by the [Live2D Proprietary Software License](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html). The agreements treat downloading, installing or using the respective software as acceptance. FletAnim requires no separate prompt or stored record. This does not transfer a license or establish permission to redistribute the SDK. Some businesses need a [publication license](https://www.live2d.com/en/sdk/license/) to release an application. Applications that load arbitrary models may fall under the separate [expandable application rules](https://www.live2d.com/en/sdk/license/expandable/).

The bridge loads the Core library at run time and neither links nor modifies it. FletAnim looks for Core only in its runtime folder or at a path given by the application, never in model folders. The desktop wheel contains only the unmodified Core library and the Framework integrated into the bridge, plus notices and provenance. No Core header or SDK archive is shipped. Under sections 5 and 6 of the proprietary agreement, check the specific file list, the use within the application and the required equivalent protections for distributors and end users. A notice alone cannot establish that a particular distribution meets these requirements.

Some control features follow ideas from [live2d-py](https://github.com/EasyLive2D/live2d-py). It is not a dependency and no code from it is included.

## Flet, Rive and rendering

- [Flet](https://github.com/flet-dev/flet/blob/main/LICENSE), the desktop client and [flet-rive 1.1.4](https://pypi.org/project/flet-rive/1.1.4/) carry Apache-2.0 terms. Only the official package installs `flutter/flet_rive`. Review the [Rive Flutter runtime](https://pub.dev/packages/rive/license) and shipped native components separately. Retain Flutter's generated notices and dependency notices.
- [rlottie-python 1.3.8](https://pypi.org/project/rlottie-python/1.3.8/) includes an LGPL 2.1 text. Check the wrapper and its bundled native build individually, including source availability, notices and the user's ability to replace covered libraries where required. Upstream [rlottie COPYING](https://github.com/Samsung/rlottie/blob/master/COPYING) describes separate terms for the renderer and third-party code.
- Check each shipped build of Python, Flutter, GLFW, PyOpenGL, NumPy, Pillow and their bundled dependencies. Preserve the distribution metadata and license files. The presence of a notice in an upstream archive is only part of a release review.

## Sample assets

Lumi, Ray, Scout, Orbit and Orbs are original test data in the repository. The optional examples, Studio and static preview may include them. The portable wheel and source archive contain only the example file names and checksums. No Live2D model or external test skeleton is supplied. A right to use a runtime does not grant a right to publish models, textures, audio or output artwork.

[中文分发检查说明](docs/project/distribution.md)
