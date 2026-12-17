# 使用指南

本页带你从安装走到播放自己的模型。只需要 Python 基础和一个 [Flet](https://flet.dev/) 应用。

## 1. 安装

使用 64 位 CPython 3.11 至 3.14。先运行 `python -m venv .venv`，在 macOS 或 Linux 上用 `source .venv/bin/activate` 激活环境，Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1`。

```bash
python -m pip install flet-anim "flet[desktop]==1.1.4"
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

**Spine** 的运行时版本要与模型的导出版本一致。以下用 Lumi 示例验证 4.2，使用自己的文件时可省略最后两条。

```bash
python -m pip install "flet-anim[spine]"
python -m flet_anim build-spine 4.2
python -m flet_anim examples fetch spine
python -m flet_anim validate --sample spine --runtime --render
```

**Live2D** 需要先下载官方 [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 或更新版本。将下面的路径换成实际文件。构建命令会请你阅读并接受协议。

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

在异步事件中召唤桌宠。左键拖动，滚轮缩放，右键收回。

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    actor = anim.Player("animation.gif", width=240, height=240)

    async def show(e) -> None:
        await anim.summon("animation.gif", page=page, width=240, height=240)

    page.add(actor, ft.Button("召唤", on_click=show))


if __name__ == "__main__":
    anim.run_desktop(main)
```

也可以不写代码，直接运行 `python -m flet_anim pet ./character.model3.json`。窗口模式、布局保存和平台差异见[桌宠](pets.md)。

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

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 提示缺少运行时或依赖 | 运行 `python -m flet_anim doctor --probe`，按输出中的 `hint` 处理 |
| `Unsupported Spine version` | 目前支持 3.8、4.0、4.1、4.2 和 4.3。请用 Spine 编辑器导出受支持的版本 |
| 提示缺少 Live2D 桥接库或 Cubism Core | 在同一个虚拟环境中运行 `python -m flet_anim build-live2d` |
| 提示 Live2D 需要同意协议 | 运行上面的命令，或在应用中调用 `await anim.setup_live2d(page)`，由使用者本人[阅读并接受](installation.md#编译-live2d-桥接库) |
| 提示 Cubism 2 不受支持 | 用 Cubism Editor 打开工程，重新导出为 Cubism 3 或更新的 `.model3.json` |
| 窗口空白 | 先用 `validate PATH --runtime --render` 判断是模型问题还是界面问题 |
| `sample()` 找不到文件 | 运行 `python -m flet_anim examples fetch gif`，将 `gif` 换成缺少的示例名 |
| Spine 边缘发黑或发白 | 图集的预乘设置不符，试试 `anim.Spine(path, pma=True)` 或 `pma=False` |

## 使用前须知

- 只打开可信的本地模型。渲染进程不限制文件访问。
- FletAnim 采用 Apache-2.0。Spine 运行时、Cubism Core 和模型素材各有授权，发布应用前请看[分发与授权](../project/distribution.md)。
