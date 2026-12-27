# 实时壁纸

想让 Live2D 和 Spine 一起出现在原桌面图片上，并让应用窗口始终能盖住它们，使用 `--wallpaper`。动画直接由本地播放器逐帧绘制，无需导出文件。关闭播放器后，桌面恢复原样。

## 先试一次

安装[与系统匹配的桌面 wheel](installation.md#安装桌面-wheel) 后，可以先运行内置的 Lumi。使用源码环境时，`pixi run --locked wallpaper` 等同于 `python -m flet_anim play --wallpaper`。

```bash
flet-anim play --wallpaper --sample spine
```

将下列路径换成自己的模型。Spine 的 atlas 和贴图放在骨骼文件旁。两个角色各有一套渲染器和动作时钟。

```bash
flet-anim play --wallpaper "./Haru/Haru.model3.json" --add "./Hero/hero.skel" --size 384
```

- 默认把第一个角色放在工作区右下角。重复使用 `--add` 可追加角色，尽量向左排列，空间不足时会尝试另一侧或换行。放不下时会错开叠放。
- `--position 100 340` 指定首个角色的左上角坐标。`--size 384`、`--scale 0.9`、`--opacity 0.8`、`--fps 24` 和 `--mirror` 对一起启动的路径生效。`--animation`、`--motion`、`--skin` 等模型选项只用于第一个角色。
- 从路径新建的播放器默认每秒最多绘制约 24 帧。Live2D 优先选择待机动作，Spine 优先选择 `idle`。已有播放器沿用自己的设置。GIF、APNG、序列帧等逐帧播放器也可以使用。Rive 需要 Flutter 画板。
- 壁纸始终穿透鼠标，不会响应拖动、滚轮或点按。`--topmost` 和 `--tap-action` 与壁纸模式互斥。需要互动时切到[桌宠模式](pets.md#直接在桌面播放)。
- 每个角色默认等待首帧最多 30 秒。大模型或较慢的设备可以加 `--timeout 90`，Python 入口用 `timeout=90`。首帧之后恢复常规渲染超时。
- 按 **Ctrl+C** 停止全部播放。用 `--seconds 10` 可在全部首帧就绪后再播放十秒。macOS 也可从菜单栏 **FletAnim** 暂停、继续或退出。

## 选择图层

Studio 中，打开「桌面伙伴」面板，选择「壁纸模式」并点击「添加到壁纸层」。已有角色可先在「普通桌面」拖到目标位置，再切换到「壁纸模式」。详细操作见[桌宠面板](pets.md#先试-studio)。

| 需求 | 命令 | 窗口和输入 |
| --- | --- | --- |
| 动画留在桌面图片上，应用永远在前 | `play --wallpaper` | 使用系统桌面层，点击交给原桌面 |
| 让角色参与普通窗口排序并能拖动 | `play --desktop` | 允许应用覆盖，角色可接收点击 |
| 让角色留在普通应用之上 | `play --desktop --topmost` | 可互动的置顶窗口 |

macOS 菜单栏可以临时把本进程的所有壁纸切到普通层或置顶层，方便检查画面。菜单切层仍保留鼠标穿透。选择「壁纸层」即可复原。需要恢复桌宠交互时，在 Python 中调用 `await pet.set_mode("desktop")`。

## Python

独立脚本使用阻塞入口。任一窗口关闭时，整组播放器一同释放。Windows 和 macOS 下使用入口保护，以便模型渲染进程安全启动。

```python
import flet_anim as anim

if __name__ == "__main__":
    anim.play_wallpaper(
        "./actor.model3.json",
        "./hero.skel",
        width=384,
        height=384,
        fps=24,
    )
```

已有事件循环时，用 `summon` 或 `PetManager` 分别控制位置和生命周期。第一次调用返回时，首帧已经准备好。下例直接运行十秒。把 `anim.sample("spine")` 和 `anim.sample("gif")` 换成各自的路径即可。

```python
import asyncio

import flet_anim as anim


async def main():
    async with anim.PetManager() as pets:
        left = await pets.summon(
            "left", anim.sample("spine"), mode="wallpaper", x=80, y=180
        )
        await pets.summon(
            "right", anim.sample("gif"), mode="wallpaper", x=400, y=180
        )
        await asyncio.sleep(5)
        await left.configure(scale=1.2, opacity=0.9)
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
```

`await pet.set_mode("wallpaper")` 和 `await pet.set_mode("desktop")` 会在新窗口就绪后再关闭旧窗口，保留同一播放器和动作进度。如果创建新窗口失败，原窗口继续运行。可用 `await pet.hide()`、`await pet.show()` 和 `await pet.move_to(x, y)` 管理单个角色，或[保存整组布局](pets.md#管理多个窗口和保存布局)。

## 平台要求

在本机已登录的图形桌面中启动，使用默认 `backend="auto"`。macOS 与 Linux 需要主线程。在无可用桌面层时，程序会提示原因并退出。浏览器不允许在服务器上创建桌面窗口。

| 平台 | 实现与边界 |
| --- | --- |
| macOS | [AppKit 窗口层级](https://developer.apple.com/documentation/appkit/nswindow/level-swift.property)位于系统桌面图片上方、Finder 图标下方。支持多空间，显示器休眠时暂停。桌面 wheel 已包含 PyObjC，通用包可安装 `flet-anim[wallpaper]`。 |
| Windows | 在资源管理器的桌面宿主内创建[分层子窗口](https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features)。兼容分离的 WorkerW 和[新式桌面层级](https://github.com/lively-community/lively/issues/2074)。该层级没有稳定的公开接口。找不到合适的宿主时会报错，资源管理器重启后可重新运行命令。 |
| Linux X11 | 需要 GTK 3、Cairo 和支持 [EWMH 桌面窗口](https://specifications.freedesktop.org/wm/latest-single/)的窗口管理器。无合成器时按透明轮廓裁剪，边缘和整体透明度可能有差异。桌面图标与背景合并绘制时，图标前后关系由桌面环境决定。 |
| Linux Wayland | 需要 GTK 3、Cairo、[gtk-layer-shell](https://github.com/wmww/gtk-layer-shell) 及合成器的 `wlr-layer-shell` 支持。使用 BOTTOM 层，在 BACKGROUND 上方。已验证 Sway。GNOME Wayland 和 XWayland 不能使用这个入口。 |
| Android | 单独安装[原生动态壁纸 APK](../../android/wallpaper/README.md)，由系统选择器确认。手机离线运行一个本地模型，使用自己的背景。 |

Debian 上可安装 `libgtk-3-0` 和 `libcairo2`。Wayland 还需要 `libgtk-layer-shell0`。不同发行版的包名可能略有差别。桌面壁纸自身不启动 Flutter 客户端，切回交互式桌宠时仍需相应的桌面环境。

## 验证

`pixi run --locked wallpaper-test` 运行两种内置动画，检查帧变化、隐藏、移动、缩放、恢复和退出。传入 `--switch` 会短暂切换前台窗口层。也可传入自己的模型路径。实测环境与尚未覆盖的组合见[验证记录](../project/verification.md)。
