<div align="center">

# FletAnim

**Interactive 2D animation for [Flet](https://flet.dev/) desktop and web apps**

[![PyPI version](https://img.shields.io/pypi/v/flet-anim?label=PyPI&logo=pypi&logoColor=white&color=007C91)](https://pypi.org/project/flet-anim/)
[![Supported Python versions](https://img.shields.io/pypi/pyversions/flet-anim?label=Python&logo=python&logoColor=white&color=3776AB)](docs/guide/platforms.md)
[![Monthly PyPI downloads](https://pypistats.com/api/badges/flet-anim)](https://pypistats.com/packages/flet-anim)
[![Desktop CI on main](https://img.shields.io/github/actions/workflow/status/Moeary/flet-anim/desktop.yml?branch=main&label=CI)](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml?query=branch%3Amain)
[![License](https://img.shields.io/pypi/l/flet-anim?label=license&color=6554A6)](LICENSE)

[简体中文](README.zh-CN.md) · [Quickstart](#quickstart) · [Docs (中文)](docs/README.md) · [API](docs/reference/api.md) · [Examples](docs/guide/examples.md) · [Changelog](CHANGELOG.md)

</div>

Play GIFs and sprite sheets with Flet and Pillow. Add Lottie or Rive for vector animation, or connect Spine and Live2D characters to clicks, pointer movement and other Flet events.

## Quickstart

### Play Spine and Live2D from one wheel

A [desktop wheel](docs/guide/installation.md#安装桌面-wheel) includes all five Spine runtimes, the Live2D bridge and Cubism Core. pip installs the graphics dependencies, Flet desktop package, Lottie and Rive extensions. You can play models without a compiler, a separate SDK download or a first-run prompt.

**By downloading, installing or using a desktop wheel containing these runtimes, users and developers agree to the applicable terms.** Read [Cubism Core](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html), [Cubism Framework](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html), [Spine Runtimes](https://esotericsoftware.com/spine-runtimes-license) and [Spine Editor §2](https://esotericsoftware.com/spine-editor-license) first. If you disagree, do not obtain or use those components. Obtain any required editor and publication licenses separately.

Starting with 0.9.0, install from PyPI in a fresh 64-bit CPython 3.11–3.14 environment. pip matches the interpreter to Windows x64, Linux x86_64 or ARM64 (glibc 2.28+), or macOS 26+ on Apple Silicon or Intel. The desktop window has [additional system requirements](docs/guide/platforms.md#linux).

To upgrade from 0.8.0, add `--upgrade`. See the [installation guide](docs/guide/installation.md#安装桌面-wheel) for local wheels.

```sh
python -m pip install flet-anim
python -m flet_anim play --sample spine
python -m flet_anim play ./character.model3.json
```

The second command plays the bundled Lumi model. The last one accepts your own Live2D or Spine model. Flet may fetch its window client on first launch. Run `python -m flet_anim licenses` to review the terms at any time.

### Play directly on the desktop

With a desktop wheel installed, run any one of these commands to open a transparent window at the bottom right. In the first example, tap Lumi to wave and return to idle.

```sh
flet-anim play --desktop --sample spine --tap-action 1
flet-anim play --desktop ./character.model3.json
flet-anim play --desktop ./hero.skel --topmost
```

Drag to move, scroll to resize, middle-click to pause or resume, and right-click to close. Other windows can cover the character unless you pass `--topmost`. From source, run `pixi run --locked desktop`. Use `anim.play_desktop(path)` in a standalone script or `await anim.summon(path, mode="desktop")` in an async app. See [desktop playback](docs/guide/pets.md#直接在桌面播放) and [phone preview](docs/guide/web.md).

### Play on the wallpaper layer

```sh
flet-anim play --wallpaper --sample spine
flet-anim play --wallpaper ./character.model3.json --add ./hero.skel --size 384
```

These players sit behind ordinary applications, leave your desktop picture in place and pass clicks through. Stop with Ctrl+C or use the FletAnim menu on macOS. In Python, use `anim.play_wallpaper(path, second_path)` or `await anim.summon(path, mode="wallpaper")`. The [wallpaper guide](docs/guide/wallpaper.md) covers macOS, Windows Explorer, X11 and Wayland layer-shell. Android has a separate [live wallpaper APK](android/wallpaper/README.md) with local ZIP import.

### Install the portable package from PyPI

Use a fresh 64-bit CPython 3.11–3.14 environment. Install FletAnim and the Flet desktop client, then download and play a sample GIF from GitHub.

```sh
python -m pip install --no-binary=flet-anim flet-anim "flet[desktop]==1.1.4"
python -m flet_anim examples fetch gif
python -m flet_anim play --sample gif
```

For offscreen GIF rendering, install the base package with `python -m pip install --no-binary=flet-anim flet-anim`. Run `python -m flet_anim doctor --backend gif --strict` to check rendering without opening a window. See the [installation guide](docs/guide/installation.md) for optional backends and local wheels.

### Add playback controls

Save this as `main.py` and run `python main.py`. It uses the GIF you just downloaded. To play your own file, replace `anim.sample("gif")` with `"animation.gif"` and put the file next to `main.py`.

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    player = anim.Gif(anim.sample("gif"), width=240, height=240)
    page.add(
        player,
        ft.Button("Pause", on_click=lambda e: player.pause()),
        ft.Button("Play", on_click=lambda e: player.play()),
    )


if __name__ == "__main__":
    anim.run_desktop(main)
```

Keep the `if __name__ == "__main__"` guard on every platform. Native players send premultiplied RGBA frames to Flet's `RawImage` through shared memory. Their worker processes can access local files, so only open trusted assets.

FletAnim is in beta. See the [getting started guide](docs/guide/getting-started.md) for more examples and [platform notes](docs/guide/platforms.md) for system requirements.

## Browse and play model actions

`actions = anim.list_actions(path)` reads a Live2D or Spine model. Use `actions.pairs()` for ordered index/value pairs and `actions.as_dict()` for a key-to-index lookup. With `actor = anim.Model.load(path).player()`, select a row using `actor.play_action(row.index)` from your UI. Add `anim.MotionPlayer(actor)` to generate a picker automatically.

```sh
python -m flet_anim actions ./character.model3.json --format pairs
python -m flet_anim actions ./skeleton.json --format dict
```

In a source checkout with Pixi, `pixi run --locked actions` opens the action browser.

![Filter model actions and copy Python calls in the action browser](docs/images/actions.png)

See the [action reference](docs/guide/actions.md) and [standalone selector](examples/minimal.py). The base install reads JSON action names even when textures are missing. A binary Spine skeleton needs its matching bridge. Rendering requires the model files and backend.

## Get just the examples you want

The portable package contains no example apps or character assets. The API for independent pet windows remains available. Existing `sample()` and `--sample` calls need a local copy of the files. A Pixi checkout already has them. The desktop wheel includes all 12 sample assets. Fetch the demo programs separately.

```sh
python -m flet_anim examples list
python -m flet_anim examples fetch actions
python -m flet_anim examples run actions
```

Files come from a pinned commit of this repository, without signing in. If you already have the source tree or the matching examples ZIP, use `--source PATH` to stay offline. Files are checked against a packaged SHA-256 manifest. Importing the library, looking up samples and probing backends never fetch examples. See [components, local paths and migration](docs/guide/examples.md).

## Summon a desktop pet

Run `pixi run --locked pet` for the Flet controller. On Windows, the default pet uses a non-activating layered window with per-pixel transparency. Linux and macOS use a separate local Flet client. See [examples, interaction and platform limits](docs/guide/pets.md).

![Two separate desktop pets alongside Studio](docs/images/pets.png)

Inside an async Flet handler, `pet = await anim.summon(actor)` opens an independent copy of a mounted Spine or Live2D control. You can also pass a trusted model path. Right-click to dismiss or call `await pet.close()`. The optional GIF requires no model SDK.

```sh
pixi run --locked summon --sample gif
python -m flet_anim models ./models
```

## Reuse the controls in your own app

Run `pixi run --locked companion` for a small [standalone app](examples/companion.py). It uses only public APIs. Add an optional trusted model path to try Live2D or Spine. Without a model runtime it starts with the Aseprite file in the companion example.

- Call `anim.Model.load(path)` to read a model snapshot. `model.validate(check_runtime=True)` separates missing assets from unavailable dependencies. Try `python -m flet_anim validate --sample spine` to get a JSON report without starting a renderer.
- Bind `MotionPlayer`, `SkinSelector`, `ParameterEditor`, `AnimationTimeline` or `ModelInspector` to the preview. `actor.subscribe("hit", handler)` returns an unsubscribe function.
- Set up `actor.on_tap("*", motion=actor.actions[1])` on a model with at least two actions. Use `actor.behavior` to select idle motions and schedule reactions while the player is visible.
- Keep an `anim.PetManager(page)` with your app and add `anim.PetController(pets)` to the page. Use `await pets.summon("Lumi", actor)`, `await pets.save(path)` and `await pets.restore(path, replace=True)`. Load trusted local layouts only. Close the manager on application exit.

On Linux, `anim.run_desktop(main)` also handles a Wayland-only GTK session. Offscreen model rendering can use desktop OpenGL through EGL on Mesa without a display server. See the [platform notes](docs/guide/platforms.md) for requirements and test commands.

## Try it in a browser

Install `flet[web]==1.1.4` and use `anim.run_web(main)` for a local server or `anim.web_app(main)` in an ASGI application. The dynamic example binds to loopback, uses one player per page and serves PNG frames over WebSocket. Pass `--web-format webp` for smaller frames with lossy color and preserved alpha. Install a matching Spine runtime or build 4.2 to play Lumi.

```sh
pixi run --locked python -m flet_anim build-spine 4.2
pixi run --locked -e web web
```

For a static site, run `pixi run --locked web-build` with Flutter available, then `pixi run --locked web-preview`. The demo uses Pyodide, an animated WebP and a read-only model inventory. Live2D and Spine need a native host for interactive rendering. See the [web guide](docs/guide/web.md) and [dynamic](examples/web.py) and [static](examples/static_web.py) examples for browser setup and tests.

## Choose a backend

| Installation | Controls | Optional samples |
| --- | --- | --- |
| Base | AnimatedImage, Gif, ImageSequence, SpriteSheet, Aseprite, DragonBones | gif, apng, webp, sequence, sheet, aseprite, dragonbones |
| Desktop wheel or `[lottie]` | Lottie via rlottie-python | lottie, dotlottie, tgs |
| Desktop wheel or `[rive]` | Rive via the official Flutter extension and a full desktop client | rive |
| Desktop wheel or `[spine]` plus the bridge for the model's version | Spine 3.8, 4.0, 4.1, 4.2 and 4.3 | spine |
| Desktop wheel or `[live2d]` plus the local Cubism runtime | Live2D Cubism 3 to 5 | Bring a model you have permission to use |

The base wheel contains the Python API, example checksums and bridge source. `[all]` installs the optional Python packages including `flet-rive==1.1.4`, which requires `flet==1.1.4`. Apps using a different Flet version can choose individual extras. The Rive build files belong exclusively to `flet-rive`. For migration from **0.3.0**, see [the installation guide](docs/guide/installation.md) before upgrading an existing environment.

## Explore a rig

![FletAnim Studio highlighting a bone in the Lumi Spine model](docs/images/inspector.png)

Run `python -m flet_anim inspect --sample spine --tree` or use `anim.inspect_model(path)`. Spine JSON and Cubism display-info files require only the base package. A matching runtime can inspect a standalone Spine binary without an atlas, textures or OpenGL. Live2D lists parts and ArtMeshes separately, and a trusted Cubism Core library can add setup order, parent links and masks.

Add `anim.ModelInspector` to a Flet page or open the structure panel in Studio. The tree icon in the Studio toolbar opens a detached file without replacing the player. Select a joint or mesh to highlight it, hide a bone subtree, or use `await player.get_pose()` to locate a bone on the current frame. The [inspection guide](docs/guide/inspection.md) includes executable examples. Older ABI 2 builds can still play animations. Rebuild the bridge for your model's version to enable the latest queries and controls.

## A Spine app

With a desktop wheel, skip to the Python example. With the portable package, install graphics dependencies and compile the runtime matching your model. This sample needs 4.2. The initial build downloads hash-checked source and needs a C++17 compiler and CMake 3.20+.

```sh
python -m pip install "flet-anim[spine]" "flet[desktop]==1.1.4"
python -m flet_anim build-spine 4.2
python -m flet_anim doctor --backend spine --strict
python -m flet_anim examples fetch spine
python -m flet_anim validate --sample spine --runtime --render
```

If you have a matching local runtime wheel, follow the [local wheel instructions](docs/guide/installation.md#从本地-wheel-安装) to skip compilation. The PyPI package ships bridge source only. The action and skin selectors below populate when the model is ready. Replace `anim.sample("spine")` with the path to your own Spine file.

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    model = anim.Model.load(anim.sample("spine"))
    actions = model.actions
    print(actions.pairs(), actions.as_dict())
    player = model.player(action=0 if actions else None, loop=True, fit=0.73, fps=60)
    page.add(player, anim.MotionPlayer(player), anim.SkinSelector(player))


if __name__ == "__main__":
    anim.run_desktop(main)
```

Use `anim.Player(path, kind="spine")` when a factory is more convenient. A literal kind selects a concrete return type. Automatic detection requires an `isinstance` check before calling format-specific methods.

## Live2D and platform checks

The desktop wheel is ready for Cubism 3–5. For the portable package, build the bridge once with CMake 3.20+, a C++17 compiler and the official [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 or newer. The command shows the agreements and builds without prompting.

```sh
python -m pip install "flet-anim[live2d]" "flet[desktop]==1.1.4"
python -m flet_anim build-live2d --sdk "/path/to/CubismSdkForNative-5-r.5.zip"
python -m flet_anim doctor --backend live2d --strict
python -m flet_anim inspect "/path/to/model.model3.json"
```

The `doctor` command checks SDK startup without a model. The `inspect` command loads your model. Desktop apps can install a missing runtime with `await anim.setup_live2d(page)`, which returns `True` once Live2D is ready. Cubism 2 models (`.moc`) are not supported.

Rive runs in Flutter. On Linux use the full Ubuntu 24.04 x86-64 client with `FLET_DESKTOP_FLAVOR=full`. Rive supports mounted desktop capture. Browser clients need a hosted Rive asset and the Rive WebAssembly engine. The other controls also support standalone sessions and file export. See [platform notes](docs/guide/platforms.md) for client, SDK and compiler requirements.

## Development

Use Pixi 0.86.0 or newer. On Apple Silicon with macOS 26+ and Xcode Command Line Tools, `bash scripts/tools/verify_mac.sh` runs the Mac checks. For the desktop matrix use these tasks from the checkout.

```sh
pixi install --locked --all
pixi run --locked native
pixi run --locked demo
pixi run --locked matrix --desktop
pixi run --locked native-wheel
pixi run --locked install-test
pixi run --locked -e quality pypi-check
pixi run --locked -e quality release-check
```

The local `pypi-check` task verifies the package contents, wheel hashes and metadata. It stages only the portable wheel and sdist under `dist/pypi/0.9.0/`. It never uploads files. The full release checks also exercise the separate native runtime and example programs.

The matrix also checks two lightweight environments. The `minimum` environment uses the fixtures in the source tree with CPython 3.11 and Pillow 11.0.0. The `quality` environment contains the type checker and metadata tools. The desktop release checks need a full Rive-capable client. Browser dependencies are isolated in the `web` Pixi environment.

See the [development notes](docs/project/development.md) for the repository layout and the [release process](docs/project/releasing.md) for publishing.

## License

FletAnim's own code, documentation and original sample assets are available under the [Apache License 2.0](LICENSE). That license does not cover the Spine Runtimes, Live2D Cubism or other third-party components. Developers who integrate Spine need their own Spine Editor license. Check the [third-party notices](THIRD_PARTY.md) before shipping an app. The project is independent of Flet, Live2D and Esoteric Software.
