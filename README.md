# FletAnim

Interactive Live2D and Spine players for Flet, with a shared playback API for sprite sheets, image sequences, animated images, DragonBones, Aseprite, Lottie and Rive.

[简体中文](README.zh-CN.md) · [Platforms](docs/platforms.md) · [API](docs/api.md) · [Verification](docs/verification.md) · [Third-party notices](THIRD_PARTY.md)

![FletAnim Studio with the bundled Lumi skeleton](docs/studio.png)

## Quick start

This is a desktop development preview. The repository targets Windows, macOS and Linux with CPython 3.11–3.14 and Flet 1.1.4. No external Flet animation packages are needed. FletAnim has not been published to PyPI.

For **Apple Silicon with macOS 26 or later**, install Pixi, CMake 3.26+ and the Xcode Command Line Tools, then run `bash scripts/verify_mac.sh` from a graphical login. For other platforms see the [setup and verification guide](docs/platforms.md).

To try an included animation from a source checkout on any supported desktop, use a fresh virtual environment.

```sh
python -m pip install -e . "flet[desktop]==1.1.4"
python -m flet_anim play --sample aseprite
```

From a checkout with the local Windows wheel in `dist`, run the following in a clean virtual environment.

```powershell
python -m pip install --find-links .\dist "flet-anim[all]==0.3.0" "flet[desktop]==1.1.4"
python -m flet_anim doctor
python -m flet_anim play --sample spine
```

For an offline installation, extract the developer kit and run `python install.py` using a clean virtual environment. The kit includes the Windows desktop client, dependency wheels and the four prebuilt Spine bridges.

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page):
    player = anim.Player(anim.sample("spine"), animation="idle", fit=0.73, fps=60)
    page.add(
        player,
        ft.Row([
            ft.Button("Wave", on_click=lambda e: player.set_animation("wave")),
            ft.Button("Peach", on_click=lambda e: player.set_skin("peach")),
            ft.Button("Pause", on_click=lambda e: player.pause()),
            ft.Button("Play", on_click=lambda e: player.play()),
        ]),
    )


if __name__ == "__main__":
    ft.run(main)
```

Use a guarded entry point on every platform. Each native model lives in its own spawned process. The parent transfers one frame at a time through shared memory and Flet's `RawImage`. No Qt dependency or browser is required.

## Choose the features you need

| Install | Controls | Examples |
| --- | --- | --- |
| `flet-anim` | `AnimatedImage`, `Gif`, `ImageSequence`, `SpriteSheet`, `Aseprite`, `DragonBones` | `gif`, `apng`, `webp`, `sequence`, `sheet`, `aseprite`, `dragonbones` |
| `flet-anim` with full Flet desktop client | `Rive` via Flutter, Dart extension included for Flet builds | `rive` |
| `flet-anim[live2d]` | `Live2D` via live2d-py 1.1.x | Use a local model you are authorized to load |
| `flet-anim[spine]` | `Spine` via spine-cpp 3.8, 4.0, 4.1 or 4.2 | `spine` |
| `flet-anim[lottie]` | `Lottie` via rlottie | `lottie`, `dotlottie`, `tgs` |

All controls share the `flet_anim` import. The `all` extra installs the optional Python dependencies. A portable Python wheel includes bridge source only. To use Spine with that wheel, run `python -m flet_anim build-spine 4.2` for the relevant runtime. Platform-specific wheels include all four bridges. On macOS or Linux with OpenGL below 4.3, run `python -m flet_anim build-live2d` to compile a local compatibility binding before loading Live2D. Compiling the binding requires CMake 3.26+ and a C++20 toolchain.

Rive is rendered by Flutter and supports capture after mounting. On Linux use the Ubuntu 24.04 x86-64 full client, with `FLET_DESKTOP_FLAVOR=full`. The other controls also support offscreen frame sessions and export. Not every authoring feature of every file format is supported. Read the [compatibility notes](docs/api.md) before integrating. Only open trusted local files.

## Development

```powershell
pixi install --locked --all
pixi run --locked native
pixi run --locked demo
pixi run --locked matrix --desktop
pixi run --locked wheel-test
```

Spine builds require CMake 3.20+ and a native C++17 compiler. Rebuilding Studio with `pixi run windows` also requires the Windows Flutter toolchain. See [the development guide](README.zh-CN.md) for caches, offline validation and packaging.

No user model files are included. The original sample animations can be regenerated from the scripts in `examples`. This local project is independent of Flet, Live2D and Esoteric Software.
