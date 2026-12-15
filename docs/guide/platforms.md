# 桌面安装和排错

FletAnim 0.8 使用 Python 3.11 至 3.14 和完整 Flet 1.1.4 桌面客户端。默认 Pixi 环境是 Python 3.13。所有示例使用本地路径。请从有桌面登录的终端启动，安装及首次构建需要网络。挂载控件时不会自动下载 SDK 或用户模型。

[桌宠窗口模式与限制](pets.md)包含 Windows 原生窗口、X11 轮廓和 Flet 备用窗口的说明。

## 支持范围

| 平台 | 已配置的安装路径 | 需要注意 |
| --- | --- | --- |
| Windows x64 | Pixi、通用 wheel、独立运行时、本地离线开发包 | 显卡驱动要能创建 OpenGL 上下文。远程会话的能力可能与本机显示器不同 |
| Apple Silicon，macOS 26+ | Pixi、Mac 验证脚本、单独构建 arm64 运行时 | 使用原生 arm64 终端 |
| Intel Mac，macOS 14+ | 可尝试本地构建 | 仅有环境锁和构建配置，未做实机承诺 |
| Linux x86_64 | Pixi 或 pip、Mesa、X11 或 Wayland | 锁文件以 glibc 2.28 为下限，桌面客户端与本地编译产物另有系统依赖 |
| Linux aarch64 | Pixi 和源码构建 | 锁文件以 glibc 2.31 为下限，尚未在 ARM Linux 上运行 |

上表列出安装路径。测试结果见[验证记录](../project/verification.md)和 [0.3 历史 CI](https://github.com/Moeary/flet-anim/actions/runs/48991460252)。[网页运行方式和浏览器实测](web.md)单独记录。没有覆盖手机真机、所有显卡驱动或所有 Wayland 合成器。Linux 平台 wheel 用本机编译器构建，不具有 manylinux 可移植性保证。

## macOS

从 0.8 源码目录运行。准备 [Pixi](https://pixi.prefix.dev/) 0.86.0 或更新版本和 Xcode Command Line Tools。0.84.0 不能解析这里使用的 `subdir`。Pixi 会在 Mac 默认环境中安装 CMake 3.31.10。在 Finder 中启动 Terminal，Apple Silicon 上确认 `uname -m` 为 `arm64`。

```bash
bash scripts/tools/verify_mac.sh
pixi run --locked demo
```

需要同时检查 Live2D 时，先用 `export CUBISM_SDK="/Users/me/Downloads/CubismSdkForNative-5-r.5.zip"` 指定官方 SDK，再用 `bash scripts/tools/verify_mac.sh "/Users/me/Models/character.model3.json"` 代替第一行。已经编译过桥接库时不必再设置。后半段检查会打开窗口并占用前台，正在使用电脑时在命令前加 `OFFSCREEN=1`，只做离屏检查。脚本运行锁定环境、编译五个 Spine 版本和 Live2D 桥接库、检查图形上下文、运行 pytest、Flet 重挂载、动作浏览器、画廊对比和独立桌宠。打开 Studio 后，从“打开动画”选择同一个 JSON，可手动检查表情、注视、参数和透明边缘。另有 Spine 素材时，用 `export SPINE_MODEL="/path/to/hero.skel"` 和 `export SPINE_ATLAS="/path/to/hero.atlas"` 指定。测试不上传模型或截图。

较旧的 Apple Silicon 系统可在独立 venv 运行 `python -m pip install -e ".[spine,live2d,lottie]" "flet[desktop]==1.1.4"`，桥接库会按本机系统版本编译。此路径没有覆盖所有旧版 macOS。

[GLFW 在 macOS 的限制](https://www.glfw.org/docs/latest/compat_guide.html)要求区分 OpenGL 上下文。Spine 在 macOS 上使用 4.1 Core，Live2D 的 GLSL 120 着色器使用兼容上下文和 EXT 帧缓冲。通过 [CGL](https://developer.apple.com/library/archive/documentation/GraphicsImaging/Conceptual/OpenGL-MacProgGuide/opengl_pixelformats/opengl_pixelformats.html) 直接创建离屏上下文，先尝试硬件加速，虚拟机可使用系统的软件渲染器。仅有 EXT 入口时，桥接库会改用对应的帧缓冲函数。应用打包要求见 [Flet macOS 构建说明](https://flet.dev/docs/publish/macos/)。

[macOS 26.7.3 arm64 CI](https://github.com/Moeary/flet-anim/actions/runs/49112049491/job/151073853188) 在 Apple Software Renderer 上完成了上述流程，以及安装后验证和私有仓库示例获取。桌宠检查包含四种窗口模式、隐藏、恢复、布局和客户端退出码。真机仍需核对透明合成、Metal、Retina 与外部模型。

## 日常 CI 和全量检查

推送和拉取请求在 Windows、Ubuntu、macOS 上分别验证安装后的 wheel、原生后端、pytest 和桌面画廊。macOS 额外验证桌宠移动、隐藏后恢复出帧和布局替换。独立环境里的安装顺序、卸载和 README 交互示例在 Ubuntu 集中运行。源码目录中的 `bash scripts/tools/verify_mac.sh` 仍执行完整本机流程。

需要复核各平台独立安装或发布前验收时，可在 [Desktop 工作流](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml) 选择 **Run workflow**。手动运行会额外检查 Mac 的 Pixi 源码环境，并在三端执行独立安装和示例测试。两种模式均不发布包。

Cubism Core 须由使用者本人接受许可后才能下载，所以 CI 默认跳过 Live2D 的原生检查。仓库所有者阅读并接受 [Live2D 的许可](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html)后，可把仓库变量 `CUBISM_LICENSE_ACCEPTED` 设为 `true`，三个系统就会下载官方 SDK、编译桥接库并要求 Live2D 检查通过。专有软件协议第 3.1 条禁止把 Core 装到第三方的计算机上，没有说明 GitHub 托管的运行器是否算在内，开启前请先向 Live2D 确认，或改用自己的运行器。

## Windows

使用 x64 C++17 编译器、CMake 3.20+ 和 Pixi。安装独立的 Windows Spine 运行时 wheel 后，使用方不需要再编译。开发时在 PowerShell 运行以下命令。

```powershell
pixi install --locked --all
pixi run --locked native
pixi run --locked doctor --probe --strict
pixi run --locked matrix --desktop
pixi run --locked demo
```

已有本机 SDK 缓存时，`pixi run --locked native --offline` 不访问网络。Windows Studio 便携程序、离线包构建和测试命令见[中文说明](../../README.zh-CN.md)。使用远程桌面时，先看 doctor 返回的 renderer 和 opengl，再判断是否需要切换到有显卡加速的会话。

## Linux

Ubuntu 24.04 图形环境可用下列命令安装依赖，其他发行版请按库名匹配。桌面打包还需 [Flet Linux 工具链](https://flet.dev/docs/publish/linux/)。

```bash
sudo apt-get update
sudo apt-get install -y build-essential cmake libgl1-mesa-dri libglx-mesa0 libgl1 libegl1 libegl-mesa0 libgles2 libglu1-mesa libgtk-3-0t64 libmpv2 libsecret-1-0 libgstreamer-plugins-base1.0-0 libunwind8 libasound2t64 xvfb xauth dbus-x11
pixi install --locked
pixi run --locked native
pixi run --locked doctor --probe
pixi run --locked test
pixi run --locked gallery-test
```

### 桌面与离屏渲染

- 桌面应用使用 `anim.run_desktop(main)`。本机 Flet 1.1.4 根据 `DISPLAY` 是否存在判断是否启动服务器。只有 `WAYLAND_DISPLAY` 时，入口函数在运行期间临时提供空的 `DISPLAY` 和 `GDK_BACKEND=wayland`，保留应用原有设置，退出后恢复。导入库不会改动环境。未找到桌面时入口会提示使用网页或离屏会话。
- 模型渲染进程检测到非空 `DISPLAY` 时默认使用 X11 和 GLX。缺少 X11 时改用 [Mesa 的无窗口 EGL 平台](https://registry.khronos.org/EGL/extensions/MESA/EGL_MESA_platform_surfaceless.txt) 和一个小型像素缓冲区，真实输出仍写到指定尺寸的帧缓冲。此路径不需要 GLFW 的 Wayland 输入设备。Live2D 需要兼容上下文，Spine 使用核心上下文。需要支持桌面 OpenGL 的 EGL 驱动，仅有 OpenGL ES 不够。
- `pixi run --locked egl-test` 会在测试进程中清除显示变量，验证原生模型初始化与动画导出。可通过 `LIVE2D_MODEL` 和 `SPINE_MODEL` 传入可信本地文件。单个模型用 `python -m flet_anim validate model.model3.json --render`。检查实际上下文用 `python -m flet_anim doctor --backend spine --strict`。
- 环境变量 `PYOPENGL_PLATFORM=egl` 可以明确选择 EGL。已有 `EGL_PLATFORM` 值会保留。如遇冲突，请移除旧的 `PYOPENGL_PLATFORM=glx` 或切回有 X11 的会话。此设置应在启动渲染进程前完成。没有显示服务时不能打开桌宠窗口。

桌面回归还可以在 SSH 或 CI 会话中使用虚拟显示。

```bash
LIBGL_ALWAYS_SOFTWARE=1 xvfb-run -a -s "-screen 0 1360x900x24 +extension GLX" pixi run --locked doctor --strict
LIBGL_ALWAYS_SOFTWARE=1 xvfb-run -a -s "-screen 0 1360x900x24 +extension GLX" dbus-run-session -- pixi run --locked desktop-test
```

### Linux 上的 Rive

[Flet 桌面客户端说明](https://flet.dev/docs/getting-started/installation/)列出 Linux 默认使用 light，Rive 需要 Ubuntu 24.04 x86-64 对应的 full 客户端。此项目的 `pyproject.toml` 已设置 `[tool.flet]` 下的 `desktop_flavor = "full"`。在其他项目中也要配置这一项，或者启动前设置 `export FLET_DESKTOP_FLAVOR=full`。更改后请重新启动客户端。Debian 12 的预编译客户端即使选 full 也缺少 Rive 扩展。独立的 Live2D、Spine 等控件不依赖 Rive。

**Ubuntu 24.04 与 X11 的已知限制**。在本轮 Ubuntu 24.04.5、Xvfb、Mesa 软件渲染与 [Flet 1.1.4 完整客户端](https://github.com/flet-dev/flet/releases/tag/v1.1.4) 组合中，Rive 播放正常。切换到其他内容，再关闭主窗口时，客户端可能在 GTK 释放 GLX 上下文时报告 `BadAccess` 并返回 1。用官方 `flet-rive` 单独加载同一素材，移除画板后也复现了这一现象。未确认所有 X11 驱动都受影响。只检查 `doctor` 的 `installed` 状态不能验证窗口退出。

含 Rive 的应用优先使用原生 Wayland 会话。系统已提供 Wayland 和 XWayland 时，可以在启动前明确设置 `GDK_BACKEND=wayland`。已经分别验证过 X11 下的模型播放、桌宠以及 Wayland 下的完整画廊。没有改变系统的默认显示服务，也没有给用户程序设置额外的退出延时。

在 Ubuntu 24.04 的 X11 测试桌面或 Xvfb 中，安装 `weston`、`shared-mime-info` 和 `dbus-x11` 后可以执行以下回归。第一条命令显式排除 Rive，第三条命令在独立的 Weston 桌面中执行包含 Rive 的完整画廊和桌宠检查。子窗口仅存在于测试桌面内。

```bash
pixi run --locked gallery-test --without-rive
pixi run --locked pet-test
pixi run --locked wayland-test
```

## Live2D 桥接库

桥接库由官方 [Cubism Native Framework](https://github.com/Live2D/CubismNativeFramework) 和本库的 C 接口编译而成，不链接 Cubism Core 或系统 OpenGL。两者的函数都在运行时解析，所以同一份源码用于三个系统，Core 也可以单独更换。编译步骤见[安装说明](installation.md#编译-live2d-桥接库)。

- 需要 OpenGL 2.1 以上的兼容上下文，软件渲染器也可以。Linux 无桌面时使用 EGL。
- Linux 的 x86_64 使用 SDK 的正式 Core，arm64 使用 SDK 中标为 experimental 的 Core，后者没有实机验证。
- 支持 `.moc3` 的 3.0 至 5.3 格式，包括 Cubism 5.3 的混合模式。混合模式的着色器较多，只在模型用到时编译，首次加载会慢一些。具体上限取决于所用 Core 的版本，`info["moc"]` 给出模型的格式版本。
- `doctor` 报告 `live2d_runtime_missing` 时，`message` 会指出缺少桥接库还是 Core。`live2d_binary_invalid` 表示桥接库与当前系统或 CPU 不符，请重新编译。

## 读懂检查结果

- `doctor` 只查包和原生库路径。`doctor --probe` 实际初始化 SDK、验证帧缓冲读回，适用时用临时生成的测试图检查像素变化，无需下载示例。`--strict` 会在任一探测目标缺失或失败时以非零状态退出。
- Live2D 的 `initialized` 和 `model_tested: false` 表示尚未载入用户模型。Rive 由 gallery-test 在真实 Flet 客户端检查。
- [桌面工作流](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml)先构建通用包和独立 Spine 运行时，随后清空 `FLET_SPINE_HOME` 进行安装后验证。上游仓库的推送和手动运行还会验证已安装 wheel 能否从 GitHub 按需获取示例，下载步骤仅使用仓库读取权限。此前 GitHub 产物属于 0.3 系列，请勿将其与新包混装。
- `FLET_ANIM_TEST_TIMEOUT` 可调整较慢虚拟机的桌面等待上限，单位为秒。它不会降低像素判定阈值。
