<div align="center">

# FletAnim

**为 [Flet](https://flet.dev/) 桌面和网页应用添加交互式二维动画**

[![PyPI 最新版本](https://img.shields.io/pypi/v/flet-anim?label=PyPI&logo=pypi&logoColor=white&color=007C91)](https://pypi.org/project/flet-anim/)
[![支持的 Python 版本](https://img.shields.io/pypi/pyversions/flet-anim?label=Python&logo=python&logoColor=white&color=3776AB)](docs/guide/platforms.md)
[![PyPI 月下载量](https://pypistats.com/api/badges/flet-anim)](https://pypistats.com/packages/flet-anim)
[![主分支桌面端 CI 状态](https://img.shields.io/github/actions/workflow/status/Moeary/flet-anim/desktop.yml?branch=main&label=CI)](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml?query=branch%3Amain)
[![许可证](https://img.shields.io/pypi/l/flet-anim?label=license&color=6554A6)](LICENSE)

[English](README.md) · [快速开始](#快速开始) · [文档](docs/README.md) · [API](docs/reference/api.md) · [示例](docs/guide/examples.md) · [更新日志](CHANGELOG.md)

</div>

只需 Flet 和 Pillow 就能播放 GIF 和精灵图动画。安装可选依赖后，还可以播放 Lottie 和 Rive 矢量动画，或让 Spine 和 Live2D 角色响应点击、指针移动等 Flet 事件。

## 快速开始

### 一个包播放 Spine 和 Live2D

[桌面 wheel](docs/guide/installation.md#安装桌面-wheel) 已包含五套 Spine 运行时、Live2D 桥接库和 Cubism Core。pip 会安装 Flet 桌面包、图形依赖、Lottie 和 Rive 扩展。无需安装编译器、另找 SDK 或首次弹窗确认。

**用户和开发者下载、安装或使用含相应运行时的桌面包，即表示接受适用的第三方协议。** 请先阅读[Cubism Core](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_cn.html)、[Cubism Framework](https://www.live2d.com/eula/live2d-open-software-license-agreement_cn.html)、[Spine Runtimes](https://esotericsoftware.com/spine-runtimes-license) 和 [Spine Editor 第 2 条](https://esotericsoftware.com/spine-editor-license)。如不同意，请勿获取或使用相应组件。开发者仍须自行取得所需的编辑器许可和发布许可。

从 0.9.0 开始，可在独立的 64 位 CPython 3.11 至 3.14 环境中直接从 PyPI 安装。pip 按解释器选择 Windows x64、Linux x86_64 / ARM64 或 macOS 26+ 的 Apple Silicon / Intel 包。Linux 原生库要求 glibc 2.28+，桌面窗口另见[系统要求](docs/guide/platforms.md#linux)。

从 0.8.0 升级可在 `install` 后加 `--upgrade`。从本地文件安装请参见[安装说明](docs/guide/installation.md#安装桌面-wheel)。

```bash
python -m pip install flet-anim
python -m flet_anim play --sample spine
python -m flet_anim play ./character.model3.json
```

第二条命令播放随包提供的 Lumi，最后一条可换成自己的 Live2D 或 Spine 模型。首次打开窗口时 Flet 可能联网获取客户端。运行 `python -m flet_anim licenses` 可随时查阅协议链接。

### 直接在桌面播放

桌面包安装后，选一条命令即可在屏幕右下角打开透明角色窗口。第一条可点按 Lumi 让她挥手，动作结束后自动回到待机。

```bash
flet-anim play --desktop --sample spine --tap-action 1
flet-anim play --desktop ./character.model3.json
flet-anim play --desktop ./hero.skel --topmost
```

左键拖动，滚轮缩放，中键暂停或继续，右键关闭。默认允许其他应用盖住角色，加 `--topmost` 可保持置顶。源码环境可运行 `pixi run --locked desktop`。独立脚本用 `anim.play_desktop(path)`，已有异步应用用 `await anim.summon(path, mode="desktop")`。参见[桌面播放与互动](docs/guide/pets.md#直接在桌面播放)和[手机浏览器预览](docs/guide/web.md)。

### 在壁纸层实时播放

```bash
flet-anim play --wallpaper --sample spine
flet-anim play --wallpaper ./character.model3.json --add ./hero.skel --size 384
```

保留原桌面图片，角色在普通应用下方播放，点击直接穿透。按 Ctrl+C 退出，macOS 也可用菜单栏的 FletAnim 切换图层、暂停或退出。独立脚本调用 `anim.play_wallpaper(path, second_path)`，异步程序使用 `await anim.summon(path, mode="wallpaper")`。参见 [macOS、Windows 和 Linux 壁纸模式](docs/guide/wallpaper.md)。Android 使用单独的[动态壁纸 APK](android/wallpaper/README.md)，可从本机 ZIP 导入模型。

### 从 PyPI 安装通用包

在独立的 64 位 CPython 3.11 至 3.14 环境中安装 FletAnim 和 Flet 桌面客户端，然后从 GitHub 下载并播放示例 GIF。

```bash
python -m pip install --no-binary=flet-anim flet-anim "flet[desktop]==1.1.4"
python -m flet_anim examples fetch gif
python -m flet_anim play --sample gif
```

离屏渲染 GIF 时，用 `python -m pip install --no-binary=flet-anim flet-anim` 安装基础包即可。运行 `python -m flet_anim doctor --backend gif --strict` 可以在不打开窗口的情况下检查渲染效果。可选依赖和本地 wheel 的安装方式见[安装指南](docs/guide/installation.md)。

### 添加播放控件

将下方代码保存为 `main.py`，运行 `python main.py` 即可播放刚下载的 GIF。要换成自己的文件，将 `anim.sample("gif")` 替换为 `"animation.gif"`，并把文件放在 `main.py` 旁边。

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    player = anim.Gif(anim.sample("gif"), width=240, height=240)
    page.add(
        player,
        ft.Button("暂停", on_click=lambda e: player.pause()),
        ft.Button("播放", on_click=lambda e: player.play()),
    )


if __name__ == "__main__":
    anim.run_desktop(main)
```

所有平台都请保留 `if __name__ == "__main__"` 入口保护。原生播放器会启动独立进程，这些进程可以访问本地文件。请只打开可信素材。

FletAnim 目前处于 Beta 阶段。更多示例见[使用指南](docs/guide/getting-started.md)，系统要求见[平台说明](docs/guide/platforms.md)。

## 直接从模型选择动作

`actions = anim.list_actions(path)` 可读取 Live2D 和 Spine 的全部声明动作。`actions.pairs()` 返回有序的下标和原生动作值，`actions.as_dict()` 返回键到下标的映射。用 `actor = anim.Model.load(path).player()` 创建播放器，在选择事件中调用 `actor.play_action(row.index)`。也可以直接添加 `anim.MotionPlayer(actor)` 生成选择器。

```bash
python -m flet_anim actions ./character.model3.json --format pairs
python -m flet_anim actions ./skeleton.json --format dict
```

已检出源码并安装 Pixi 时，可在仓库根目录运行 `pixi run --locked actions` 打开动作浏览器。

![动作浏览器可按名称过滤、预览和复制调用代码](docs/images/actions.png)

JSON 清单只需基础安装，贴图缺失时仍能查看。Spine 二进制骨架需要匹配的桥接库。实际播放还需要完整的模型资源和后端。详见[动作表与索引](docs/guide/actions.md)和[最小下拉选择器](examples/minimal.py)。

## 按需导入示例

通用包不附带角色、桌宠应用或示例素材。独立窗口和桌宠管理接口仍可直接调用。从 Pixi 源码环境运行时已有示例。桌面 wheel 内置 `sample()` 和 `--sample` 支持的 12 种示例素材，示例程序另行导入。

```bash
python -m flet_anim examples list
python -m flet_anim examples fetch actions
python -m flet_anim examples run actions
```

文件来自本仓库的固定提交，无需登录。已有本地源码或示例 ZIP 时，可用 `--source 路径` 离线导入。导入前校验 SHA-256，运行示例需要单独调用。普通导入、查询示例路径和后端诊断都不会下载示例。见[示例清单与迁移](docs/guide/examples.md)。

## 召唤透明桌宠

运行 `pixi run --locked pet` 打开 Flet 控制面板，也可以在 Studio 顶部点爪印图标。打开本地模型后点击「召唤到桌面」，切换预览不会收回已召唤的角色。下方控制栏可选中不同实例、找回穿透或移出屏幕的角色、临时隐藏和全部收回。

![Flet 主界面与两只独立的 Lumi 桌宠](docs/images/pets.png)

在异步事件里调用 `pet = await anim.summon(actor)`。已挂载的 Spine 或 Live2D 控件会复制出独立实例，也可直接传入本地路径。用 `await pet.close()` 收回。详见[可运行示例、窗口模式和平台限制](docs/guide/pets.md)。

```bash
pixi run --locked summon --sample gif
python -m flet_anim models ./models
```

## 在其他项目里复用

运行 `pixi run --locked companion` 试用[独立示例](examples/companion.py)。它只调用公开接口。可以在命令后传入可信的 Live2D 或 Spine 模型路径。未安装原生运行时时，默认使用示例目录里的 Aseprite 文件。

- `model = anim.Model.load(path)` 获取快照，`model.validate(check_runtime=True)` 分开显示资源和运行时问题。`python -m flet_anim validate --sample spine` 只输出 JSON。
- 用 `MotionPlayer`、`SkinSelector`、`ParameterEditor`、`AnimationTimeline` 和 `ModelInspector` 组合自己的界面。见[控件和事件订阅](docs/reference/api.md)。
- 对有两个以上动作的模型，可用 `actor.on_tap("*", motion=actor.actions[1])` 设置点击反应。通过 `actor.behavior` 选择待机动作、随机动作和冷却时间。
- 用 `anim.PetManager(page)` 和 `anim.PetController(pets)` 统一控制多只桌宠。可以[保存和恢复布局](docs/guide/pets.md)，退出时调用 `await pets.close()`。

Linux 的纯 Wayland 桌面可用 `anim.run_desktop(main)` 启动。Mesa 支持 EGL 时，即使没有显示服务，模型渲染进程也能生成预览和导出动画。见[平台说明](docs/guide/platforms.md)。

## 在浏览器里试用

交互式 Live2D 和 Spine 可复用桌面的 Python 控件。安装 `flet[web]==1.1.4` 后用 `anim.run_web(main)` 启动本机服务，已有 ASGI 服务可挂载 `anim.web_app(main)`。运行下面的命令启动本机动态网页。已安装 4.2 运行时可以跳过第一条，无原生运行时也能先播放 GIF 等轻量动画。

```bash
pixi run --locked python -m flet_anim build-spine 4.2
pixi run --locked -e web web
```

网页默认使用无损 PNG。带宽有限时可附加 `--web-format webp`。已准备好 Flutter 的机器可以运行 `pixi run --locked web-build`，再用 `pixi run --locked web-preview` 预览静态站点。静态版使用 Pyodide 播放预渲染画面并展示只读结构树。详见[动态和静态网页适配](docs/guide/web.md)。

## 选择动画后端

| 安装选项 | 控件与格式 | 可下载的示例 |
| --- | --- | --- |
| 基础包 | AnimatedImage、Gif、ImageSequence、SpriteSheet、Aseprite、DragonBones | gif、apng、webp、sequence、sheet、aseprite、dragonbones |
| 桌面 wheel 或 `[lottie]` | 通过 rlottie-python 播放 Lottie | lottie、dotlottie、tgs |
| 桌面 wheel 或 `[rive]` | 通过官方 Flutter 扩展和完整桌面客户端播放 Rive | rive |
| 桌面 wheel，或 `[spine]` 和对应版本的桥接库 | Spine 3.8、4.0、4.1、4.2、4.3 | spine |
| 桌面 wheel，或 `[live2d]` 和本地 Cubism 运行时 | Live2D Cubism 3 至 5 | 请自备已获使用许可的模型 |

## 列出图层和骨骼

![在 FletAnim Studio 中选中 Lumi 的 Spine 骨骼](docs/images/inspector.png)

```bash
python -m flet_anim inspect --sample spine --tree
python -m flet_anim inspect --sample spine --layers --bone arm0
```

在 Python 中使用 `model = anim.inspect_model(path)`，再查 `model.layers`、`model.bones`、`model.parts`。基础包即可读取 Spine JSON 和 Cubism 显示信息。单独的 `.skel` 需要新版 Spine 桥接库，不用准备图集。单独的 `.moc3` 只需要 Cubism Core，无需贴图。旧 ABI 2 库可以继续播放，使用新查询前请更新运行时。

Studio 顶部的树形图标可只读打开独立文件。右侧的「模型结构」可搜索 ID、按骨骼查看下属插槽、点选高亮、切换显隐和复制 ID。也可把 `anim.ModelInspector` 单独放进自己的 Flet 页面。Live2D 分别列出部件与网格，包括父子关系、遮罩和绘制顺序。详见[模型结构与实时坐标](docs/guide/inspection.md)。

## 使用 Spine

已安装桌面 wheel 时可直接运行下方 Python 示例。使用通用包时，`[spine]` 安装图形依赖。用 CMake 3.20+ 和 C++17 编译器构建所需版本，或[安装本地构建的运行时 wheel](docs/guide/installation.md#从本地-wheel-安装)。PyPI 主包只附带桥接源码。可选的 Lumi 示例使用 4.2，另外支持 3.8、4.0、4.1 和 4.3。模型就绪后，选择器自动列出可用动作和皮肤。使用自己的 Spine 模型时，可将 `anim.sample("spine")` 换成模型路径。

```bash
python -m pip install "flet-anim[spine]" "flet[desktop]==1.1.4"
python -m flet_anim build-spine 4.2
python -m flet_anim doctor --backend spine --strict
python -m flet_anim examples fetch spine
python -m flet_anim validate --sample spine --runtime --render
```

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

已知类型可直接使用 `anim.Spine(...)` 或 `anim.Player(path, kind="spine")`。自动识别时，先用 `isinstance(player, anim.Spine)` 判断类型，再调用换肤等专属方法。

## Live2D、Lottie 和 Rive

Live2D 支持 Cubism 3 至 5 的模型，可控制动作、表情、视线、口型、命名区域和参数。旧版 Cubism 2 的 `.moc` 不受支持。桌面 wheel 已准备好运行时。使用通用包时，先用浏览器下载 [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 或更新版本，准备 CMake 3.20+ 和 C++17 编译器，再将命令中的路径换成实际文件。

```bash
python -m pip install "flet-anim[live2d]" "flet[desktop]==1.1.4"
python -m flet_anim build-live2d --sdk "/路径/CubismSdkForNative-5-r.5.zip"
python -m flet_anim doctor --backend live2d --strict
```

构建命令显示协议链接，无需输入确认。使用通用包的桌面应用也可通过 `await anim.setup_live2d(page, language="zh")` 引导安装，详见[桥接库配置](docs/guide/installation.md#编译-live2d-桥接库)。

- `[lottie]` 支持 Lottie JSON、TGS 和 dotLottie。
- `[rive]` 安装官方 `flet-rive==1.1.4`，其依赖固定为 `flet==1.1.4`。Linux 的 Rive 需要 Ubuntu 24.04 x86-64 完整客户端。Rive 画面由 Flutter 渲染。
- `[all]` 包含上述 Python 可选依赖。通用包需另行准备 Spine 和 Live2D 的桥接库。0.3.0 的既有用户请先看[迁移与修复](docs/guide/installation.md)。

## Studio 和本地开发

安装 Pixi 0.86.0 或更新版本。M 系列 Mac、macOS 26 及以上另需 Xcode Command Line Tools。进入已包含此版本的源码目录后运行 `bash scripts/tools/verify_mac.sh`，可在脚本后附上本机模型 JSON 的完整路径。运行 `pixi run --locked demo` 打开 Studio，右上角可切换 12 个 Studio 示例。

```bash
pixi install --locked --all
pixi lock --check
pixi run --locked native
pixi run --locked lint
pixi run --locked matrix --desktop
pixi run --locked native-wheel
pixi run --locked install-test
pixi run --locked -e quality pypi-check
pixi run --locked -e quality release-check
```

默认 Python 3.13，另有 py311、py312、py314、lite、minimum、quality 和 web。lite 检查缺少可选后端时的行为，minimum 使用仓库中的测试数据验证 Python 3.11 和 Pillow 11.0.0 下限。quality 用于类型、文档和分发文件检查，完整验收需要支持 Rive 的桌面客户端。Windows 另可执行 `pixi run windows`、`pixi run offline`、`pixi run bundle --verify` 生成和验证本地便携程序与离线开发包。

仓库结构见[开发说明](docs/project/development.md)，发版步骤见[发布流程](docs/project/releasing.md)。

## 许可证

自有代码、文档和原创示例素材采用 [Apache License 2.0](LICENSE)。它不涵盖 Spine 运行时、Live2D Cubism 和其他第三方组件。集成 Spine 的开发者需要自己的 Spine 编辑器许可证。发布应用前请看[第三方说明](THIRD_PARTY.md)。本项目与 Flet、Live2D 和 Esoteric Software 无隶属关系。
