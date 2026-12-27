# 打包成程序

模型在单独的子进程中渲染。打包后没有独立的 Python，子进程会以程序自身的副本启动，所以打包工具需要识别它们，否则每个播放器都会把整个程序再打开一遍。FletAnim 自带 PyInstaller 钩子，安装后自动生效，不需要在代码里调用 `freeze_support()`。

## PyInstaller 与 flet pack

在安装了 FletAnim 和所需运行时的环境里打包：

```bash
python -m pip install pyinstaller
pyinstaller --windowed --add-data "models:models" main.py
```

`flet pack` 基于 PyInstaller，使用同一组钩子。钩子会收集渲染模块、Flet 的数据文件、GLFW、rlottie，以及当前环境中已安装或已构建的 Spine 运行时。使用 Windows 或 manylinux 桌面 wheel 时，还会收集所带编译库的许可文本。应用只需要部分 Spine 版本时，可在独立打包环境中选用通用包和所需原生库。

模型文件用 `--add-data` 加入。播放器会在当前目录、程序所在位置和其中的 `assets` 文件夹里查找相对路径，也可以自己写明位置：

```python
from pathlib import Path

import flet_anim as anim

MODELS = Path(__file__).parent / "models"
player = anim.Spine(MODELS / "hero.json")
```

## 加入 Live2D

Cubism Core 和桥接库受 Live2D 的协议约束，钩子不会自动收集，只在打包日志里提醒。先按[组件与分发说明](../project/distribution.md)核对你的应用能否分发它们。确认后查出本机目录：

```bash
python -c "from flet_anim.live2d.runtime import runtime_dir; print(runtime_dir())"
```

把其中的 `abi1` 目录、Core 动态库和两份许可文件加入程序的 `share/flet-anim/<目录名>`。以 Apple Silicon 为例，目录名是 `cubism-darwin-arm64`：

```bash
pyinstaller --windowed main.py \
  --add-data "$HOME/runtime/abi1:share/flet-anim/cubism-darwin-arm64/abi1" \
  --add-data "$HOME/runtime/libLive2DCubismCore.dylib:share/flet-anim/cubism-darwin-arm64" \
  --add-data "$HOME/runtime/LICENSE.cubism-core.md:share/flet-anim/cubism-darwin-arm64" \
  --add-data "$HOME/runtime/LICENSE.cubism-framework.md:share/flet-anim/cubism-darwin-arm64"
```

`$HOME/runtime` 换成上一条命令输出的目录。Windows x64 的目标目录是 `cubism-win32-x86_64`，Core 文件为 `Live2DCubismCore.dll`。Linux x86_64 和 ARM64 的目录分别是 `cubism-linux-x86_64` 和 `cubism-linux-arm64`，文件为 `libLive2DCubismCore.so`。Intel Mac 对应 `cubism-darwin-x86_64`。保留对应目录里的 `source.txt` 与许可声明。

新版播放器可以直接使用 `anim.Live2D(MODELS / "hero.model3.json")`。程序不会弹出协议确认框，也不会读写本地同意记录。请在下载前展示[第三方条款](../project/distribution.md)，确保应用的分发方式满足下游保护与发布许可要求。PyInstaller 钩子不会把桌面 wheel 的演示素材自动复制进应用，自己的素材仍用 `--add-data` 指定。

## flet build

`flet build` 使用嵌入式 Python，不经过 PyInstaller。Flet 0.86 起的桌面外壳会[识别子进程](https://flet.dev/docs/cookbook/multiprocessing)，播放器可以直接使用。本机编译的 Spine 运行时不会自动带上，应把[运行时 wheel](installation.md) 写进应用的依赖：

```toml
[project]
dependencies = [
  "flet==1.1.4",
  "flet-anim[spine,lottie] @ file:///path/to/flet_anim-0.9.0-py3-none-any.whl",
  "flet-anim-spine-runtime @ file:///path/to/flet_anim_spine_runtime-0.9.0-py3-none-macosx_14_0_arm64.whl",
]
```

macOS 默认同时构建两种架构，而运行时 wheel 只含一种，需要指定：

```bash
flet build macos --arch arm64
```

桌宠在 macOS 和 Linux 上会另开一个 Flet 窗口，Windows 上只在指定 `backend="flet"` 时如此。`flet build` 的产物不含这个客户端，用到桌宠时把依赖中的 `flet==1.1.4` 换成 `flet[desktop]==1.1.4`。客户端在第一次召唤时从 GitHub 下载并缓存，所以首次使用需要联网。PyInstaller 和 `flet pack` 会直接带上客户端，前提是打包环境装有 `flet[desktop]` 和 `flet-cli`。

加入 Live2D 前同样先核对协议。把上节所列文件放进应用目录，例如 `cubism/`，并在创建播放器之前指明位置。应用分发者负责落实适用的下游条款。

```python
import os
from pathlib import Path

os.environ["FLET_ANIM_LIVE2D_HOME"] = str(Path(__file__).parent / "cubism")
```

CI 用 Flet 1.1.4 在 Windows、Ubuntu 和 macOS 上构建真实的程序，在窗口中播放 Spine 和 GIF，并离屏渲染 Lottie 和 DragonBones。Live2D 只在 Apple Silicon 上离屏验证过，当时运行时目录在构建产物之外，发布前请在目标系统上实测。手机平台不能启动子进程，Spine 和 Live2D 不可用。

## 打包实时壁纸

使用 `anim.play_wallpaper(...)` 时，Windows 使用 Win32，Linux 使用系统 GTK 3 和 Cairo，macOS 使用 AppKit。macOS 打包环境安装本版本的 `wallpaper` extra 后，PyInstaller hook 会收集动态加载的 Cocoa 模块。模型、运行时和许可文件仍按上面的规则处理。切换到交互桌宠时还需要相应的桌面客户端。Android 使用[独立的原生 APK 构建](../../android/wallpaper/README.md)。

## 验证

`python scripts/tools/check_packaging.py` 会打包一个无窗口的小程序，检查文件夹和单文件两种形式都能渲染，且主程序只运行一次。CI 在 Windows、Ubuntu 和 macOS 上执行这项检查。

`python scripts/tools/check_flet_build.py` 用 `flet build` 打包并在窗口中播放，还会召唤一只桌宠。加 `--build-only` 则只构建，不打开窗口。
