# FletAnim

Python controls for Live2D, Spine and frame-based animations in Flet desktop and Python-hosted web apps. The base package needs only Flet and Pillow. It ships no demo artwork or platform binaries.

## Work with your own files

```shell
python -m pip install flet-anim "flet[desktop]==1.1.4"
```

Use standard CPython 3.11–3.14. Install the scope you need. `flet-anim[live2d]` and `flet-anim[spine]` add model dependencies. Desktop applications also need a matching desktop client, tested with `flet[desktop]==1.1.4`. For Spine, install the matching local runtime wheel or build the version you need with `python -m flet_anim build-spine 4.2`. For Live2D, download the official Cubism SDK for Native and run `python -m flet_anim build-live2d --sdk PATH`. It asks you to accept the Live2D agreements, then builds the bridge. List the actions in your model before opening a window.

```shell
python -m flet_anim actions character.model3.json --format pairs
python -m flet_anim actions skeleton.json --format dict
```

The example below builds a selector from the model. Change the input path to point to your files.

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

The same interface works for Spine JSON and binary skeletons. Use `anim.list_actions(path)` to get the table without constructing a player. Use `actor.play_action(index)` or `actor.play_action(actions[index], once=True)` to play a selection. JSON action lists require no renderer. Binary Spine inspection needs its native bridge. Only open trusted local files. Renderer worker processes are not a file-access sandbox.

## Optional examples

`python -m flet_anim examples list` shows the available components. Only an explicit `examples fetch` request downloads example files from the [project repository](https://github.com/Moeary/flet-anim), pinned to a commit with SHA-256 checks. You can also import from a matching local checkout with `--source`. Run a fetched example separately with `python -m flet_anim examples run actions`. No sign-in is needed. The example below works offline with a matching ZIP.

```shell
python -m flet_anim examples fetch actions --source ./FletAnim-Examples-0.8.0.zip
python -m flet_anim examples run actions
```

The base package also supports GIF, WebP, APNG, image sequences, sprite sheets, Aseprite and a DragonBones subset. Lottie and Rive are optional. The Rive build extra uses the official Flet 1.1.4 extension. Native SDKs, third-party runtimes and model files have separate distribution requirements. See the notices shipped with this package before redistributing an app.

## Documentation and license

Read the [user guide](https://github.com/Moeary/flet-anim/blob/main/docs/guide/getting-started.md) and [API reference](https://github.com/Moeary/flet-anim/blob/main/docs/reference/api.md), both in Chinese, or the [English README](https://github.com/Moeary/flet-anim#readme). FletAnim is licensed under Apache-2.0. The Spine Runtimes and Live2D Cubism have their own terms.
