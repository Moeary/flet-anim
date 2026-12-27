# FletAnim Desktop

## 下载前请阅读 · Before downloading

用户和开发者下载、安装或使用此包，即表示接受以下组件适用的协议。如不同意，请勿获取或使用。开发者须另行取得适用的编辑器许可及发布许可。

By downloading, installing or using this package, users and developers agree to the applicable terms below. If you disagree, do not obtain or use this package. Obtain any required editor and publication licenses separately.

- [Live2D Cubism Core](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html)（[中文译本](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_cn.html)）
- [Live2D Cubism Native Framework](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html)（[中文译本](https://www.live2d.com/eula/live2d-open-software-license-agreement_cn.html)）
- [Spine Runtimes](https://esotericsoftware.com/spine-runtimes-license)
- [Spine Editor §2](https://esotericsoftware.com/spine-editor-license)

## 安装并播放 · Install and play

推荐 64 位 CPython 3.11 至 3.14。使用提供平台包的索引时，pip 会根据 Python 进程的系统和架构自动选包。首次打开窗口时 Flet 可能联网下载客户端。

Use 64-bit CPython 3.11–3.14. When the index offers platform wheels, pip matches your interpreter's OS and architecture. Flet may download its client on first launch.

```shell
python -m pip install flet-anim
python -m flet_anim play --sample spine
```

本地安装请先解压，在包含 wheel 的目录执行以下命令。安装 Python 依赖时仍可能需要网络。

For a local install, extract any ZIP first and run these commands in the folder containing the wheels. pip may need network access for Python dependencies.

```shell
python -m pip install {local_install}
python -m flet_anim play --sample spine
```

本包内置 Live2D Cubism、Spine 3.8 和 4.0 至 4.3 的运行时及 12 种原创示例素材。可将 `--sample spine` 换成可信的 `.model3.json`、Spine `.json` 或 `.skel` 路径。Live2D 模型请自备。已安装同版本通用包的环境请在 `install` 后加 `--force-reinstall`。

The wheel includes the Live2D Cubism runtime, Spine 3.8 and 4.0–4.3 and 12 original sample sets. Replace `--sample spine` with a trusted `.model3.json`, Spine `.json` or `.skel` path. Supply your own Live2D model. To replace a portable install of the same version, add `--force-reinstall` after `install`.

```shell
python -m flet_anim samples
python -m flet_anim licenses
python -m flet_anim doctor --strict
```

## 直接在桌面播放 · Play directly on the desktop

任选一条命令。角色在右下角实时播放。左键拖动，滚轮缩放，中键暂停或继续，右键关闭。第一条可点按 Lumi 让她挥手。加 `--topmost` 保持置顶。

Run one command to play in a transparent corner window. Drag to move, scroll to resize, middle-click to pause or resume, and right-click to close. Tap Lumi in the first example to wave. Pass `--topmost` to stay above other apps.

```shell
flet-anim play --desktop --sample spine --tap-action 1
flet-anim play --desktop ./character.model3.json
flet-anim play --desktop ./hero.skel --topmost
```

## 实时壁纸 · Live wallpaper

角色在普通应用下方播放，自动穿透鼠标。按 Ctrl+C 停止，macOS 也可用 FletAnim 菜单。Windows 需要可用的 Explorer 壁纸层。Linux 需要 GTK 3、Cairo 和支持桌面层的 X11 窗口管理器或 Wayland layer-shell。

Play behind applications with click-through enabled. Press Ctrl+C to stop or use the FletAnim menu on macOS. Windows needs a compatible Explorer desktop. Linux needs GTK 3, Cairo and either X11 desktop windows or Wayland layer-shell.

```shell
flet-anim play --wallpaper --sample spine
flet-anim play --wallpaper ./character.model3.json --add ./hero.skel --size 384
```

[壁纸模式 · Wallpaper guide](https://github.com/Moeary/flet-anim/blob/main/docs/guide/wallpaper.md) · [Android 动态壁纸 · Separate APK](https://github.com/Moeary/flet-anim/blob/main/android/wallpaper/README.md)

## 手机触控预览 · Phone preview

实时预览由电脑渲染。默认仅监听本机。安装 Web 依赖后，可用 Android USB 转发连接手机，详见[使用指南](https://github.com/Moeary/flet-anim/blob/main/docs/guide/web.md)。

The computer renders the interactive preview on loopback. With Android USB debugging authorized, run `adb reverse tcp:8550 tcp:8550` in another terminal, then open `http://127.0.0.1:8550/` on the phone. Remove the mapping with `adb reverse --remove tcp:8550` when done.

```shell
python -m pip install "flet[web]==1.1.4"
python -m flet_anim play --sample spine --web --port 8550
```

[分发与授权](https://github.com/Moeary/flet-anim/blob/main/docs/project/distribution.md) · [Distribution notes](https://github.com/Moeary/flet-anim/blob/main/THIRD_PARTY.md)
