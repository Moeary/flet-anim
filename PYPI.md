# FletAnim

Play GIFs, sprite sheets, Spine and Live2D models in Flet desktop apps and Python-hosted websites. The base package uses Flet and Pillow. You can also render frames and export animations without opening a window.

## Play a GIF

Use a fresh 64-bit CPython 3.11–3.14 environment. The desktop example uses the Flet 1.1.4 client.

```shell
python -m pip install flet-anim "flet[desktop]==1.1.4"
python -m flet_anim doctor --backend gif --strict
python -m flet_anim examples fetch gif
python -m flet_anim play --sample gif
```

The check renders a small animation locally. The last two commands download the sample from GitHub and open a player with Play, Pause and Restart buttons. To use your own file instead, run `python -m flet_anim play path/to/animation.gif`.

## Choose a format

| Format | Install | Additional setup |
| --- | --- | --- |
| GIF, WebP, APNG, sequences, sprite sheets, Aseprite and a DragonBones subset | `flet-anim` | No animation SDK needed |
| Lottie JSON, TGS, dotLottie | `flet-anim[lottie]` | Requires rlottie-python for your platform |
| Rive | `flet-anim[rive]` | Full Flet desktop client. The official extension pins Flet to 1.1.4 |
| Spine | `flet-anim[spine]` | Build the bridge for the model's version |
| Live2D Cubism 3–5 | `flet-anim[live2d]` | Supply the Cubism SDK for Native and build the bridge |

`flet-anim[all]` installs all optional Python dependencies. The native bridges, models and sample files are separate. For a Python-hosted website, install `flet[web]==1.1.4` and use `anim.run_web(main)`. See the [web guide](https://github.com/Moeary/flet-anim/blob/main/docs/guide/web.md).

## Set up a model

Choose one of the following backends. Local builds need CMake 3.20 or newer, a C++17 compiler and network access for the first build.

### Spine

The Lumi example uses 4.2. For your own model, match the export version (3.8, 4.0, 4.1, 4.2 or 4.3).

```shell
python -m pip install "flet-anim[spine]"
python -m flet_anim build-spine 4.2
python -m flet_anim examples fetch spine
python -m flet_anim validate --sample spine --runtime --render
python -m flet_anim play --sample spine
```

### Live2D

Download the official [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 or newer. Replace the ZIP path with yours. The build command asks you to review and accept the Live2D agreements before compiling.

```shell
python -m pip install "flet-anim[live2d]"
python -m flet_anim build-live2d --sdk "/path/to/CubismSdkForNative-5-r.5.zip"
python -m flet_anim doctor --backend live2d --strict
```

## Add an action selector to a Flet page

Set up the desktop client and the matching model backend first. Save the code as `main.py`, replace the model path and run `python main.py`. To try Lumi after the Spine steps above, pass `anim.sample("spine")` to `anim.Model.load`.

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page):
    model = anim.Model.load("character.model3.json")
    actions = model.actions
    print(actions.pairs(), actions.as_dict())
    actor = model.player(action=0 if actions else None, loop=True)
    page.add(actor, anim.MotionPlayer(actor), anim.SkinSelector(actor))


if __name__ == "__main__":
    anim.run_desktop(main)
```

Use `anim.list_actions(path)` to read action names without creating a player. You can also run `python -m flet_anim actions character.model3.json --format pairs`. JSON declarations need only the base package. Binary Spine skeletons need a matching bridge. Only open trusted files. Renderer workers do not restrict file access.

## Examples and documentation

Run `python -m flet_anim examples list` to see the available samples. An explicit `examples fetch` downloads files from a pinned commit and checks their SHA-256 hashes. For offline use, supply a matching checkout or the examples ZIP from [GitHub Releases](https://github.com/Moeary/flet-anim/releases).

```shell
python -m flet_anim examples fetch actions --source ./FletAnim-Examples-0.8.0.zip
python -m flet_anim examples run actions
```

[English README](https://github.com/Moeary/flet-anim#readme) · [简体中文](https://github.com/Moeary/flet-anim/blob/main/README.zh-CN.md) · [Getting started (Chinese)](https://github.com/Moeary/flet-anim/blob/main/docs/guide/getting-started.md) · [API reference (Chinese)](https://github.com/Moeary/flet-anim/blob/main/docs/reference/api.md)

FletAnim's own code, documentation and original examples use Apache-2.0. Spine Runtimes, Live2D Cubism and third-party assets have separate terms. Read the [distribution notes](https://github.com/Moeary/flet-anim/blob/main/THIRD_PARTY.md) before shipping an application.
