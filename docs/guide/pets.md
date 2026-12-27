# 透明桌宠与独立桌面窗口

用 `await anim.summon(path)` 从本地文件打开桌宠，或将 Flet 主界面里的模型交给 `await anim.summon(actor)`。每只桌宠都有自己的位置、播放状态和关闭句柄。示例以桌面 Flet 1.1.4 为基线，不向浏览器提供启动主机窗口的能力。

![Linux 虚拟桌面实拍。左侧是 Flet 控制面板，右侧是具有独立轮廓的两个窗口](../images/pets.png)

独立窗口、互动规则和管理器随基础库提供。角色和示例应用按需获取。从 wheel 安装后，传入自己的模型即可使用。桌面 wheel 已内置下文的示例素材。使用通用包时，请先执行 `python -m flet_anim examples fetch gif aseprite spine`，也可以[从 ZIP 导入组件](examples.md)。要按下标选择模型动作，请参阅[动作表](actions.md)。

## 直接在桌面播放

需要把角色固定在所有普通应用下方时，使用 [`play --wallpaper`](wallpaper.md)。需要拖动、点击或临时置顶时，使用下面的 `play --desktop`。

安装[桌面 wheel](installation.md#安装桌面-wheel) 后，任选一条运行。播放器会打开一个透明窗口，自动放到工作区右下角并实时循环播放。无需打开 Studio。默认位于普通窗口层，其他应用可以盖住角色。需要一直看见它时，加 `--topmost`。Wayland 下的位置由合成器决定。

```bash
flet-anim play --desktop --sample spine --tap-action 1
flet-anim play --desktop "./models/actor.model3.json"
flet-anim play --desktop "./models/hero.skel" --atlas "./models/hero.atlas" --topmost
flet-anim play --desktop "./walk.gif" --size 240 --position 100 360
```

源码环境运行 `pixi run --locked desktop`，也可以在末尾追加模型路径或以上选项。省略文件和示例时，具备 Spine 4.2 运行时会播放 Lumi，否则选用 Aseprite 示例。

- 左键拖动角色，滚轮缩放，中键暂停或继续，右键关闭。`--lock` 固定位置。`--click-through` 让整个窗口忽略鼠标，此时用终端的 `Ctrl+C` 退出，或加 `--seconds 10` 在十秒后关闭。
- Spine 优先循环 `idle`，没有时播放第一项。Live2D 优先选择文件存在的 `Idle`、`待机` 或 `待機` 组，其次选文件名含 `idle` 的动作，再退到首个存在的动作文件。没有动作时仍保留模型自身支持的呼吸、眨眼和视线跟随。
- 用 `flet-anim actions "./models/actor.model3.json" --format pairs` 查看动作序号。`--action 0` 指定循环动作，`--tap-action 1` 让角色被点按时临时播放第 1 号动作，随后回到原循环。序号从 0 开始，Lumi 的第 1 号动作是挥手。也可以用 `--motion Idle 0` 或 `--animation idle` 分别指定 Live2D 或 Spine 的初始动作。
- GIF、动画 WebP、APNG、精灵图、图片序列、Aseprite、DragonBones 和 Lottie 等逐帧播放器也能直接显示。Rive 需要 Flutter 画板，请用常规 `flet-anim play`。

独立脚本可以直接调用 `play_desktop`。它在窗口关闭后返回。把示例替换为自己的模型时，请按模型的实际动作表调整或省略 `tap_action`。

```python
import flet_anim as anim

if __name__ == "__main__":
    anim.play_desktop(anim.sample("spine"), tap_action=1)
```

已有事件循环的应用请用 `pet = await anim.summon(path, mode="desktop")`。首帧就绪后即可操作 `pet.player`。用 `await pet.wait_closed()` 等待用户收回，或由应用调用 `await pet.close()`。省略 `mode` 时 `summon` 和原有 `pet` 命令仍默认置顶。

## 先试 Studio

已有 Pixi 0.86 及以上版本时，在项目根目录执行以下命令。未安装 Spine 运行时也可以先用轻量示例。Lumi 需要 4.2 运行时，可用 `pixi run --locked python -m flet_anim build-spine 4.2` 构建。

```bash
pixi run --locked pet
pixi run --locked pet "models/actor.model3.json"
pixi run --locked pet "models/actor.skel" --atlas "models/actor.atlas"
pixi run --locked pet "./models"
```

1. 点击顶部爪印进入「桌面伙伴」。选择 Studio 中的示例或「打开动画」。右侧文件夹图标会扫描选中目录并把找到的模型加入顶部列表。
2. 点击「召唤到桌面」。也可以先选「壁纸模式」，再点「添加到壁纸层」。左侧仍是原预览。可以切到另一个文件，或用同一模型再召唤一只。
3. 从底部栏选择要调整的桌宠。它的大小、透明度、置顶、镜像、位置锁定及穿透可单独修改。「互动」里能选择动作、皮肤或表情，以及点按时的反应。
4. 左键拖动，滚轮缩放，中键切换暂停，右键收回。开启点击穿透后，请从底部栏操作。定位按钮会把选中的桌宠带回屏幕，恢复大小、不透明度、置顶和鼠标操作。「全部收回」保留主窗口。
5. 「桌面伙伴」标题旁的保存和恢复按钮可以读写 JSON 布局。打开布局时会替换同名桌宠。请只选择可信的布局文件。
6. 进入「互动」，从区域列表选择 Spine 骨骼、插槽或 Live2D 点击区、部件，也可先点击角色，再选择上次命中的图层。点击「试播互动」预览当前选项。打开随机动作后，播放器会在可用的空闲时间内每隔 15 至 60 秒选择一次反应。

将已有角色放到指定位置时，在「普通桌面」中拖到合适位置，再选「壁纸模式」。壁纸层保持点击穿透，置顶、锁定位置和穿透开关会锁定。下方控制栏仍可暂停和收回角色。

![桌宠互动设置](../images/pet-actions.png)

## 管理多个窗口和保存布局

在 Flet 的 `main(page)` 中创建一个 `pets = anim.PetManager(page)`，让按钮事件共用。退出窗口前调用 `await pets.close()`。以下独立脚本只需基础包，macOS 和 Linux 另装 `flet[desktop]`。它会在临时目录内保存再恢复两只桌宠。

```python
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

import flet_anim as anim


async def main():
    with TemporaryDirectory() as folder:
        async with anim.PetManager() as pets:
            await pets.summon("scout", anim.sample("aseprite"), x=40, y=80)
            await pets.summon("orbit", anim.sample("gif"), x=380, y=80)
            await asyncio.sleep(2)
            path = await pets.save(Path(folder) / "pets.json")
            await pets.close_all()
            await pets.restore(path)
            await pets["orbit"].configure(mirror=True, opacity=0.8)
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
```

- `pets` 是以名称为键的只读映射。可以传入 `Model`、路径或已有播放器。只在渲染首帧后加入映射。关闭或右键收回会自动移除。名称区分大小写，启动中的同名请求也会被拒绝。
- `await pets.hide_all()`、`await pets.show_all()` 保留各自的暂停状态。`pets.pause_all()`、`pets.play_all()` 控制播放。`await pets.dismiss(name)` 关闭一个。`await pets.close_all()` 取消正在启动的窗口，等待每个窗口清理完成，随后仍可召唤。退出 `async with` 或 `await pets.close()` 结束管理器的生命周期。
- 布局包含来源、窗口坐标、模式、缩放、透明度、镜像、置顶和鼠标设置，以及主要播放参数、皮肤、染色与部件显隐等外观修改、暂停和显隐。本地示例按名称保存，恢复布局时需能找到对应的示例文件。外部文件优先相对布局文件定位，跨 Windows 盘符时使用绝对路径。布局不复制素材，也不包含回调、Core 路径、运行时、驱动、播放进度或原生句柄。自定义播放器子类不能自动保存。
- 只打开信任的本地布局，其中的路径可以引用上级目录。保存时会原子替换本库的布局文件，遇到已有的其他 JSON 会报错。恢复先解析所有选项，再隐藏加载新窗口。任何首帧失败都会收回本批新窗口，保留原有桌宠。默认拒绝重名，`replace=True` 在新窗口就绪后替换同名桌宠，其他桌宠保留。替换完成后，旧窗口清理错误会单独抛出。
- `await pet.close()` 和 `await pet.wait_closed()` 会汇报 `PetCloseError`，`pet.closed` 表示该句柄已停用，`pet.close_error` 可在关闭回调中读取。管理器批量关闭会尝试清理全部窗口，再用 `ExceptionGroup` 归集失败。播放器自己的回调中可请求 `await pet.close()`，批量关闭应安排到独立任务中。

### 直接嵌入管理栏

将 `dock = anim.PetController(pets, language="zh")` 加入页面即可管理当前桌宠。默认自动刷新，名称变化才会重建选项。在窄面板中使用 `compact=True`。如果应用已有自己的刷新逻辑，可用 `auto_refresh=False` 并在状态变化后调用 `dock.refresh()`。用 `dock.current` 获取选中窗口，`dock.select(name)` 切换。控件卸载时停止刷新，窗口的生命周期由管理器负责。

## 接入自己的 Flet 主界面

运行 `python -m pip install "flet-anim[spine]" "flet[desktop]==1.1.4"`，再[安装或构建 4.2 运行时](installation.md#编译-spine-运行时)。如未获取 Lumi，先运行 `python -m flet_anim examples fetch spine`。将下面的程序保存成 `main.py` 并运行 `python main.py`。进入异步按钮事件时，预览已挂载，`summon` 会为桌宠创建独立的 Spine 副本。

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    actor = anim.Spine(anim.sample("spine"), action=0, width=280, height=280)
    pet: anim.DesktopPet[anim.Spine] | None = None

    async def show(e) -> None:
        nonlocal pet
        if pet is None or pet.closed:
            pet = await anim.summon(actor, page=page)
        else:
            await pet.recover()
        pet.player.play_once("wave", then="idle")

    async def dismiss(e) -> None:
        if pet is not None:
            await pet.close()

    page.add(
        actor,
        ft.Button("召唤或找回", on_click=show),
        ft.Button("收回", on_click=dismiss),
    )


if __name__ == "__main__":
    ft.run(main)
```

在没有 XWayland 的 Linux 桌面上，把入口改成 `anim.run_desktop(main)`。它会在纯 Wayland 环境中处理 Flet 1.1.4 的客户端选择，详情见[平台说明](platforms.md)。

### 输入与所有权

- `await anim.summon(path, width=320, height=320, fps=30)` 接受可信本地路径。附加的播放器参数交给 `anim.Player`。例如 `atlas=`、`animation=`、`skin=` 用于 Spine，`motion=("Idle", 0)` 与 `loop=True` 用于 Live2D。以实际文件的动作名为准。Rive 使用 Flutter 画板，没有此接口需要的逐帧输出。
- 传入尚未挂载的可见播放器时，`pet.player` 就是该对象。传入已经挂载的 Live2D 或 Spine 时，自动创建新实例。其他已经挂载的播放器请改传路径。配置好的播放器不再接受额外的构造参数。
- 需要明确控制复制行为时，使用 `await anim.summon(actor.clone(width=360, height=360, autoplay=True, on_hit=handle_hit))`。副本保留文件、渲染选项、速度、帧率及当前动作选择。Spine 同时保留皮肤，Live2D 保留眨眼和呼吸设置，染色、部件显隐、固定的参数等外观修改也会复制。副本从头播放，不共享回调、动作队列、物理状态或调试高亮，之后的修改互不影响。
- 调用会等到首帧，启动超时默认 30 秒，可用 `timeout=` 指定。默认跟随当前 Flet 页面，也可显式传 `page=page`。控制方法请在创建桌宠的事件循环中执行。主入口保留 `if __name__ == "__main__"`，原生渲染使用独立进程。
- 也可以在自己的 asyncio 程序里直接召唤，等待 `await pet.wait_closed()` 以保持事件循环运行。支持 `async with await anim.summon(path) as pet`。用户右键或应用调用 `await pet.close()` 后释放窗口和渲染器，可重复关闭。`on_close=` 接收桌宠句柄，可传同步或异步函数。

## 窗口模式

| `mode` | 默认层级 | 背景 |
| --- | --- | --- |
| `"floating"` | 始终置顶 | 透明浮窗 |
| `"desktop"` | 普通窗口层 | 透明，其他窗口可以盖住角色 |
| `"wallpaper"` | [壁纸层](wallpaper.md)，在普通应用下方 | 透明，整窗穿透，不接收拖动和点击 |
| `"compatible"` | 普通窗口层 | Windows 颜色键或 X11 二值轮廓，其他客户端使用深色底板 |
| `"panel"` | 普通窗口层 | 深色矩形面板，方便在浅色桌面上查看 |

也可使用 `anim.PetMode.WALLPAPER` 等枚举值。桌面端不会更换原壁纸或重排桌面图标。模式设计参考 [Live2DViewerEX 的窗口层说明](https://live2d.pavostudio.com/doc/zh-cn/pc/manual/)和[桌面兼容说明](https://live2d.pavostudio.com/doc/zh-cn/vtuber/live-setup/)。

壁纸模式由系统原生窗口承载，使用 `backend="auto"`。下面的 Flet 客户端说明适用于其余模式。

- Windows 的 `backend="auto"` 使用 Win32 工具窗口，逐像素路径使用预乘 BGRA，不抢键盘焦点。透明空白可点击到下方窗口。兼容路径改用颜色键，低于 48/255 的像素被挖空，边缘更硬。面板背景接收鼠标。点击穿透会让整个窗口穿透。参见 [Windows 分层窗口](https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features)及[颜色键接口](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setlayeredwindowattributes)。
- macOS、Linux 和显式 `backend="flet"` 使用另一个本地 Flet 桌面客户端，需要 `flet[desktop]==1.1.4`。脚本模式已在 Windows、Debian、Ubuntu 及 [macOS arm64 CI](https://github.com/Moeary/flet-anim/actions/runs/49112049491/job/151073853188) 实测。该路径使用 Flet 的本地套接字和客户端启动接口，升级 Flet 时应重跑 `pet-test`。打包应用如果没有独立客户端，需验证客户端启动条件。Windows Studio 默认使用原生路径。
- Linux X11 检测到 `libxcb.so.1` 和 `libxcb-shape.so.0` 后，为本次启动且进程号和标题都匹配的窗口设置输入区域。无合成器时另设置可见轮廓，保留硬边透明。没有合成器时系统可能忽略整体透明度。支持合成的桌面需要在启动前开启合成，详见 [Flet Window](https://flet.dev/docs/types/window/) 和 [X Shape](https://xcb.freedesktop.org/manual/group__XCB__Shape__API.html)。
- 其他 Flet 客户端的透明、定位、置顶和整窗穿透由系统及窗口管理器决定。不可假设透明像素必然穿透。已在 Debian 12 的 Weston 虚拟桌面中检查 Wayland 原生客户端启动、独立播放、显隐、切换和恢复布局。在 macOS Apple Silicon 上验证了右下角定位和实时播放。尚未逐一确认 GNOME、KDE 的窗口管理策略。此版本没有提供浏览器端桌宠、全局按键监听或后台自启动。

## 运行中控制

| 接口 | 用途 |
| --- | --- |
| `pet.settings`、`pet.size`、`pet.backend` | 不可变窗口设置、当前目标尺寸、实际窗口后端 |
| `await pet.configure(scale=1.25, opacity=0.8, mirror=True)` | 一次修改多个设置，保留播放状态。缩放以脚下中央为锚点 |
| `await pet.move_to(x, y)` | 桌面坐标，以左上角为原点，可用负数表示其他显示器。Windows 原生窗口用物理像素，Flet 用逻辑像素 |
| `await pet.set_mode("desktop")` | 切换模式并恢复该模式的默认置顶状态。需要单独置顶时用 `await pet.configure(topmost=True)` |
| `await pet.configure(click_through=True, draggable=False)` | 整窗穿透、禁止拖移。请保留控制面板或定时关闭机制 |
| `pet.pause()`、`pet.play()` | 暂停或继续这只桌宠 |
| `await pet.hide()`、`await pet.show()` | 隐藏期间冻结播放和出帧，保留渲染器。恢复后才会应用待处理的帧命令 |
| `await pet.recover()` | 找回窗口并恢复鼠标操作 |
| `pet.closed`、`pet.visible`、`pet.last_error` | 查看状态和最近一次错误 |

`scale` 范围为大于 0 到 8，缩放后的每个边长限定在 1 至 4096。`opacity` 大于 0 且不超过 1，完全隐藏请使用 `hide()`。`width`、`height` 与 `pixel_ratio` 决定初始渲染分辨率，窗口缩放不重建模型。每个原生角色拥有独立渲染进程。主窗口同时预览会另占一个实例。主窗口最小化时暂停主窗口里的绘制，独立桌宠保持原有播放状态。

## 检查移动、隐藏和恢复

在有图形桌面的终端，从源码目录运行以下命令。第一条使用 GIF，另外两条分别复验 Aseprite 和 Spine。Spine 需要已构建的 4.2 运行时。

```bash
pixi run --locked pet-move-test
pixi run --locked pet-move-test --sample aseprite
pixi run --locked pet-move-test --sample spine
```

脚本交替执行两次原位和两次移动测试。窗口从 `(64, 100)` 开始，移动组的目标是 `(212, 170)`。等待 1 秒后隐藏 0.7 秒，核对管理器、播放器、原生窗口编号和实际位置。隐藏后的在途帧排空后应停止出帧。重新显示后的两个半秒都要有新帧。最后单独保存已隐藏的布局并替换恢复，确认旧实例已释放，新实例在原位置继续播放。失败会打印对应阶段并以非零状态结束。

- macOS 的 Flet 1.1.4 通过 `open -n -W` 启动应用。检查使用应用写入的真实 PID，借助 [WindowServer 的窗口信息](https://developer.apple.com/documentation/coregraphics/cgwindowlistcopywindowinfo(_:_:)) 核对窗口编号及[左上角坐标](https://developer.apple.com/documentation/coregraphics/kcgwindowbounds)，不采集屏幕像素。原生进程编号和 Python 设置值不是同一类证据。
- macOS 暂时隐藏时保留同一个原生窗口，设为[完全透明](https://developer.apple.com/documentation/coregraphics/kcgwindowalpha)、忽略鼠标输入并暂停推帧。窗口仍可列在系统的全部窗口清单里。显式定位后会回读实际坐标，若系统未落位则重试一次，仍不符会报告目标及最后读到的位置。配置布局时请使用当前显示器可容纳的坐标。
- Windows 默认使用 Win32，可用 `--backend flet` 复验另一种窗口实现。X11 同时检查窗口边界和输入区域。Wayland 合成器决定全局位置，请使用 `scripts/tools/check_wayland.py` 检查窗口播放和布局，不能据此确认绝对坐标。
- 主动关闭后才应释放客户端。若客户端在运行或隐藏期间自行退出，即使状态码是 0，`last_error` 和 `await pet.wait_closed()` 也会报告意外退出。生命周期脚本不把进程退出当成显隐成功。

## 模型与互动

- `anim.find_models(folder, recursive=True)` 以固定顺序返回 `ModelFile` 元组。每项有 `path`、`name`、`kind`、`format`。扫描会跳过符号链接、隐藏项和损坏的 JSON。ViewerEX 配置优先于其引用的裸骨架。结果表示识别到入口，贴图、图集和运行时在打开时另行验证。大型目录在 UI 中可用 `await asyncio.to_thread(anim.find_models, folder)`。
- Spine 可读 `actor.animations` 与 `actor.skins`。`actor.play_once("wave")` 播放一次再回到上一条循环动作，`then="idle"` 可指定返回动作。已有队列会替换。没有可返回动作时停在末帧。
- Live2D 可读 `actor.motions` 与 `actor.expressions`。`actor.play_once("TapBody", 0, then=("Idle", 0))` 可短暂打断待机，`actor.look_at(0.25, 0.5)` 控制视线。归一化坐标从左上角 `(0, 0)` 到右下角 `(1, 1)`。`look_at()` 回正。默认视线跟随只在窗口收到指针事件时工作。
- 两种模型都支持 `await actor.hit_test(x, y)`，也可在离屏 session 生成首帧后查询。坐标为渲染帧的像素，结果与 `on_hit` 数据一致，不推进时钟。点按桌宠时控件会自动还原窗口缩放和镜像。更多属性见[图层和骨骼](inspection.md)。

### 待机、点击和随机反应

以下配置适用于 Flet 页面里的同一个控件，或交给 `await pets.summon("Lumi", actor)` 单独显示。直接点击会先匹配规则，再通知原本的 `on_hit` 回调。调用 `await actor.hit_test(x, y)` 只查询命中。需要响应时再把查询结果交给 `actor.behavior.react(result)`。

```python
import flet_anim as anim

actor = anim.Spine(anim.sample(), width=320, height=320)
actions = actor.actions
if actions:
    actor.behavior.idle(actions[0])
if len(actions) > 1:
    actor.behavior.random_motion(*actions[1:], interval=(15, 60))
    actor.on_tap("*", motion=actions[1], cooldown=3)
```

Live2D 可以写 `actor.behavior.idle("Idle")`、`actor.on_tap("Head", expression="Happy", duration=1.2)` 或 `actor.on_tap("Body", motion=("TapBody", 0))`，请换成模型实际提供的名称。单独的组名代表索引 0。`actor.follow_cursor(False)` 禁用窗口内的指针跟随并把目光移回中心，不安装全局鼠标钩子。

- `on_tap` 按目标名称注册，重复注册会替换原规则。多个目标同时命中时，优先采用 `priority` 较大的规则。同优先级时，Spine 先插槽后骨骼，Live2D 先点击区、再 ArtMesh、最后部件，最后才考虑 `*`。空白区域不会命中。目标名称写错时不会有反应，载入模型后日志会警告并列出相近或可用的名称。冷却中的目标不会退回到其他规则。
- `random_motion()` 未指定动作时从当前模型可用动作中选取，排除正在播放的动作和设定的待机动作。间隔和冷却按可见播放秒数计时。暂停、隐藏或移除时都不会积累触发次数。动作队列和正在播放的一次性动作会延后随机反应。
- `actor.behavior.remove_tap(target)`、`stop_random()`、`clear()` 可修改规则。通过 `to_dict()` 和 `configure(data)` 保存或恢复完整规则。玩家副本和桌宠布局会复制规则，保留各自独立的时钟。可以在恢复后重新指定 `actor.on_hit`。

## 只开桌宠窗口

```bash
python -m flet_anim models ./models
python -m flet_anim pet --sample gif --seconds 5
python -m flet_anim pet --sample spine --action 0 --skin peach --size 300
python -m flet_anim pet "./actor.model3.json" --mode floating --position 160 200
python -m flet_anim pet "./actor.skel" --mode compatible --atlas "./actor.atlas"
```

也可以用 `pixi run --locked summon` 代替 `python -m flet_anim pet`。独立运行时右键或终端 Ctrl+C 可退出。指定 `--click-through` 后使用后者或 `--seconds` 定时退出。

从源码运行 `pixi run --locked pet-test` 检查主窗口和多实例交互。Windows 另有 `pixi run --locked python scripts/tools/check_pet_win.py`，需在可见且未锁屏的交互桌面上运行。该脚本只向自身窗口发送消息，读取测试底板上被遮罩覆盖的几个已知坐标。Linux X11 可用 `pixi run --locked python scripts/tools/check_pet_x11.py` 直接核对兼容模式的系统轮廓和输入区域。结果与未测范围见[验证记录](../project/verification.md)。
