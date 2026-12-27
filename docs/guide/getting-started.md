# 使用指南

本页带你从安装走到播放自己的模型。只需要 Python 基础和一个 [Flet](https://flet.dev/) 应用。

## 1. 安装

使用 64 位 CPython 3.11 至 3.14。先运行 `python -m venv .venv`，在 macOS 或 Linux 上用 `source .venv/bin/activate` 激活环境，Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1`。

**使用桌面包**时，请先阅读[桌面包的下载条款与安装步骤](installation.md#安装桌面-wheel)。在支持的系统上运行 `python -m pip install flet-anim`，安装后直接运行 `python -m flet_anim play --sample spine`，或跳到第 3 步中验证自己的模型。桌面包内置了全部 12 种示例素材和各格式所需的 Python 依赖。

**从 PyPI 安装通用包**时，运行以下命令。

```bash
python -m pip install --no-binary=flet-anim flet-anim "flet[desktop]==1.1.4"
python -m flet_anim doctor --backend gif --strict
```

诊断会用临时生成的 GIF 尝试渲染。输出的 `probes.gif.status` 为 `rendered` 且退出码为 0，说明基础渲染可用。若包索引尚无所需版本，见[从 GitHub 或本地源码安装](installation.md#从-github-或本地源码安装)。

基础包支持 GIF、APNG、WebP、序列帧、图集、Aseprite 和 DragonBones。可在同一环境按需添加其他格式，例如 `python -m pip install "flet-anim[spine,lottie]"`。

| 选项 | 格式 | 还需要什么 |
| --- | --- | --- |
| `[spine]` | Spine 3.8、4.0、4.1、4.2、4.3 | 编译对应版本的运行时，见第 3 步 |
| `[live2d]` | Live2D Cubism 3 至 5 | 需要官方 SDK 并在本机编译一次，见第 3 步 |
| `[lottie]` | Lottie JSON、TGS、dotLottie | 无 |
| `[rive]` | Rive | 完整的 Flet 桌面客户端 |

## 2. 播放第一个动画

如果手边没有 GIF，可以直接试用项目示例。第一条命令下载并校验素材，第二条打开带有播放、暂停和重播按钮的窗口。

```bash
python -m flet_anim examples fetch gif
python -m flet_anim play --sample gif
```

将下列代码保存为 `main.py`，在旁边放一张 `animation.gif`，再运行 `python main.py`。已获取示例时，可把 `"animation.gif"` 替换为 `anim.sample("gif")`。

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    player = anim.Player("animation.gif", width=320, height=320)
    page.add(
        player,
        ft.Row(
            [
                ft.Button("播放", on_click=lambda e: player.play()),
                ft.Button("暂停", on_click=lambda e: player.pause()),
            ]
        ),
    )


if __name__ == "__main__":
    anim.run_desktop(main)
```

`anim.Player` 会按文件内容选择播放器。Live2D 和 Spine 在独立进程里渲染，这些进程不会重新执行你的脚本，所以直接写 `ft.run(main)` 也可以。

## 3. 加载 Live2D 或 Spine 模型

按模型选择一组命令即可。本地编译需要 CMake 3.20+ 和 C++17 编译器。macOS 使用 Xcode Command Line Tools，Windows 使用 Visual Studio 的 C++ 工具。首次构建需要联网。

以下两组安装与编译命令仅适用于通用包。

**Spine** 的运行时版本要与模型的导出版本一致。以下用 Lumi 示例验证 4.2，使用自己的文件时可省略最后两条。

```bash
python -m pip install "flet-anim[spine]"
python -m flet_anim build-spine 4.2
python -m flet_anim examples fetch spine
python -m flet_anim validate --sample spine --runtime --render
```

**Live2D** 需要先下载官方 [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 或更新版本。将下面的路径换成实际文件。下载、安装或使用相应组件即表示接受[适用协议](../project/distribution.md#live2d)。新版构建命令显示协议链接后直接执行。

```bash
python -m pip install "flet-anim[live2d]"
python -m flet_anim build-live2d --sdk "/路径/CubismSdkForNative-5-r.5.zip"
python -m flet_anim doctor --backend live2d --strict
```

检查自己的模型时，先列出动作，再验证素材、运行时和首帧。Spine 用户将下方两条命令中的路径改为骨架文件。

```bash
python -m flet_anim actions ./character.model3.json
python -m flet_anim validate ./character.model3.json --runtime --render
```

Live2D 选择 `.model3.json`，Spine 选择骨架 `.json` 或 `.skel`，图集和贴图放在同一目录。下面的程序对两者都适用。若使用刚才下载的 Lumi，把 `anim.Model.load("character.model3.json")` 改为 `anim.Model.load(anim.sample("spine"))`。

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    model = anim.Model.load("character.model3.json")
    actor = model.player(action=0 if model.actions else None, loop=True, width=420, height=560)
    page.add(
        actor,
        anim.MotionPlayer(actor),  # 动作下拉框
        anim.SkinSelector(actor),  # Spine 皮肤或 Live2D 表情
    )


if __name__ == "__main__":
    anim.run_desktop(main)
```

## 4. 控制与互动

将下面的函数放在 `main` 之前，再在创建 `actor` 后、`page.add(...)` 之前加入 `actor.subscribe("ready", lambda e: setup(actor))`。模型就绪后，如果有第二个动作，就播放一次，并把它绑定到点击事件。

```python
import flet_anim as anim


def setup(actor: anim.Live2D | anim.Spine) -> None:
    actions = actor.actions
    if len(actions) > 1:
        actor.play_action(1, once=True)  # 播放一次，再回到原来的循环
        actor.on_tap("*", motion=actions[1])  # 点击角色时的反应

    if isinstance(actor, anim.Live2D):
        actor.look_at(0.2, 0.5)  # 视线，左上角为 (0, 0)
        actor.set_lip_sync(0.6)  # 口型开合，0 至 1
```

模型信息要到首帧后才齐全。若想手动切换 Spine 动作，可在另一个按钮事件中先检查 `isinstance(actor, anim.Spine) and actor.animations`，再调用 `actor.set_animation(actor.animations[0], mix=0.2)`。它会立即替换当前动作，和 `play_action(..., once=True)` 连用会中断单次播放。错误订阅可在创建播放器后设置一次，例如 `actor.subscribe("error", lambda e: print(e.data))`。详见 [API](../reference/api.md)。

### 在声明式组件中使用

在 `@ft.component` 函数里用 `ft.use_memo` 创建播放器。组件每次重新渲染都会再执行一遍函数，`use_memo` 让它一直返回同一个播放器，播放不会中断：

```python
import flet as ft
import flet_anim as anim


@ft.component
def Hero():
    count, set_count = ft.use_state(0)
    player = ft.use_memo(lambda: anim.Gif("hero.gif", width=240, height=240), [])
    return ft.Column(
        [player, ft.Button(f"点击 {count}", on_click=lambda: set_count(count + 1))]
    )


ft.run(lambda page: page.render(Hero))
```

相对路径先从当前目录找，再从主脚本所在目录和其中的 `assets` 文件夹找，所以素材可以和 Flet 的图片一样放在 `assets` 里，直接写文件名。

直接在函数里写 `anim.Gif(...)` 也能显示，但每次渲染都会换成新的播放器，从头播放并重新加载模型。需要随状态更换素材时，把它放进依赖列表，例如 `ft.use_memo(lambda: anim.Spine(path), [path])`。`MotionPlayer`、`AnimationTimeline`、`ModelInspector` 等控件同理。

## 5. 放到桌面上

让桌面图标和普通应用留在角色前面，可以先试 `flet-anim play --wallpaper --sample spine`。加 `--add ./character.model3.json` 可一起播放第二个模型。查看[壁纸模式](wallpaper.md)了解平台限制和退出方法。Android 可用[独立动态壁纸](../../android/wallpaper/README.md)。

安装桌面包后，运行 `flet-anim play --desktop --sample spine --tap-action 1` 即可让 Lumi 在右下角待机，点击角色会挥手。播放自己的模型时使用 `flet-anim play --desktop ./character.model3.json`。左键拖动，滚轮缩放，右键关闭。需要保持置顶可加 `--topmost`。

独立脚本在 `if __name__ == "__main__":` 下调用 `anim.play_desktop("animation.gif")` 即可。在已有的 Flet 应用中，可以从异步事件直接打开桌面窗口。

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    actor = anim.Player("animation.gif", width=240, height=240)

    async def show(e) -> None:
        await anim.summon("animation.gif", mode="desktop", page=page, width=240, height=240)

    page.add(actor, ft.Button("召唤", on_click=show))


if __name__ == "__main__":
    anim.run_desktop(main)
```

`flet-anim pet ./character.model3.json` 和省略 `mode` 的 `summon` 默认置顶。窗口模式、布局保存和平台差异见[桌面播放与透明桌宠](pets.md)。

## 6. 网页与导出

网页把入口换成 `anim.run_web(main)`，并安装 `flet[web]==1.1.4`。模型仍在运行 Python 的主机上渲染，详见[网页](web.md)。

导出不需要打开窗口。

```python
import asyncio
import flet_anim as anim


async def main() -> None:
    player = anim.Player("skeleton.json", width=320, height=320)
    if not isinstance(player, anim.Rive):
        await player.export("preview.webp", duration=2, fps=25)


if __name__ == "__main__":
    asyncio.run(main())
```

### 截取片段与当前画面

对于有时长、可定位的动作，`start` 和 `duration` 均使用原动作的秒数。例如下面的片段从 0.5 秒开始，截取 1 秒，按半速播放约 2 秒。

```python
import flet_anim as anim


async def save_clip(player: anim.Live2D) -> None:
    await player.export(
        "clip.webp", start=0.5, duration=1, speed=0.5, size=(768, 1024), current=True
    )
```

`size` 按输出像素指定宽高，每边为 1 至 4096 的整数。渲染器按这个尺寸重新绘制，不改变窗口中的预览。省略时沿用 `player.render_size`。

`start` 必须小于动作时长。省略 `duration` 时，导出到当前动作结尾。`current=True` 会带上持久的外观、动作和视角，起点仍由 `start` 决定。物理和随机效果在独立渲染器中重新计算。

播放器已挂载且画面已经显示时，用 `await player.save_frame("pose.png")` 直接保存单帧。`player.render_size` 给出实际像素宽高，已计入 `pixel_ratio`。如果希望文件选择框打开期间仍能继续播放，先用 `capture()` 保留点击时的图像。

```python
import flet as ft
import flet_anim as anim


async def save_pose(player: anim.Live2D) -> None:
    snapshot = await player.capture()
    target = await ft.FilePicker().save_file(file_name="pose.png")
    if target:
        await player.save_frame(target, snapshot=snapshot)
```

需要透明贴纸时，给 `save_frame()` 加上 `trim=True`。完全透明的边距会被裁掉，半透明像素保留。若没有可见像素，方法抛出 `ValueError` 并保留已有文件。

在按钮事件中可先用 `await player.flush()` 等待刚提交的修改生效。播放器自身的回调中不能等待 `flush()`。保存单帧和动画都默认拒绝覆盖现有文件。传入 `overwrite=True` 允许替换结果文件，仍会保护模型使用的素材。

`player.export(..., on_progress=callback)` 会在事件循环中传入 0 至 1 的进度，完成写入后才报告 1。长任务可用 `asyncio.create_task()` 启动，调用任务的 `cancel()` 取消。若编码已经开始，请等待任务结束，临时文件会在返回前清理。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 提示缺少运行时或依赖 | 运行 `python -m flet_anim doctor --probe`，按输出中的 `hint` 处理 |
| `Unsupported Spine version` | 目前支持 3.8、4.0、4.1、4.2 和 4.3。请用 Spine 编辑器导出受支持的版本 |
| 提示缺少 Live2D 桥接库或 Cubism Core | 先检查 `doctor` 输出的路径和环境变量。使用桌面包时重装相应 wheel，使用通用包时在同一个虚拟环境中运行 `python -m flet_anim build-live2d` |
| 安装后仍提示确认 Live2D 协议 | 检查解释器和包路径。0.8.0 通用包使用旧流程，升级请参阅[桌面 wheel 安装说明](installation.md#安装桌面-wheel) |
| 提示 Cubism 2 不受支持 | 用 Cubism Editor 打开工程，重新导出为 Cubism 3 或更新的 `.model3.json` |
| 窗口空白 | 先用 `validate PATH --runtime --render` 判断是模型问题还是界面问题 |
| `sample()` 找不到文件 | 运行 `python -m flet_anim examples fetch gif`，将 `gif` 换成缺少的示例名 |
| Spine 边缘发黑或发白 | 图集的预乘设置不符，试试 `anim.Spine(path, pma=True)` 或 `pma=False` |

## 使用前须知

- 只打开可信的本地模型。渲染进程不限制文件访问。
- FletAnim 采用 Apache-2.0。Spine 运行时、Cubism Core 和模型素材各有授权，发布应用前请看[分发与授权](../project/distribution.md)。
