# FletAnim 0.3 API

`import flet_anim as anim` 是所有控件的公共入口。以下接口均在本地桌面环境使用，不支持 URL。传入文件路径时应选择可信素材。界面层按需启动后台渲染，只有调用构造函数不会启动渲染进程。

## 选择播放器

```python
import flet_anim as anim

actor = anim.Player("character.model3.json")
skeleton = anim.Spine("hero.skel", atlas="hero.atlas", animation="idle")
scout = anim.Aseprite(anim.sample("aseprite"), tag="Hover")
particles = anim.SpriteSheet("particles.png", frame_size=(64, 64), frame_rate=12)
```

`Player(src, kind="auto", **options)` 是工厂函数，返回相应类型的真实控件。可以通过 `isinstance(player, anim.Spine)` 判断后端。自动识别会读取文件头或 JSON 内容，显式指定类型可省略检测。未知 JSON 会报错。指定目录表示播放目录下的图片，模型请传配置文件。

`detect(src)` 返回类型名。`available(kind, family=None)` 查询已安装的依赖模块，Spine 还会检查对应原生库 是否存在。它不测试显卡、模型或 Flet 客户端是否支持 Rive。`sample(name)` 返回随包分发的示例路径。

| kind | 控件 | 输入及特性 |
| --- | --- | --- |
| `live2d` | `Live2D` | Cubism 模型 JSON，包含模型与纹理引用。支持 ViewerEX 提取后的 `model0.json`。已实测 V3+，旧版 .moc 未用真实模型验证 |
| `spine` | `Spine` | Spine 3.8、4.0、4.1、4.2 JSON / 二进制骨骼和图集，或 ViewerEX 包装 JSON。支持多页、多 Atlas、加权网格和裁剪 |
| `dragonbones` | `DragonBones` | DragonBones JSON 骨骼与纹理 JSON。实现图像插槽、骨骼层级、关键帧、换肤、网格、FFD、绘制顺序和常用单骨与双骨 IK |
| `aseprite` | `Aseprite` | .ase、.aseprite，RGBA、灰度或索引色，原始、压缩、链接图块，标签和常用混合模式 |
| `sheet` | `SpriteSheet` | 规则行列图集，或 TexturePacker / Aseprite 导出的 JSON、帧时长、标签和裁边信息 |
| `sequence` | `ImageSequence` | 目录按数字自然排序，文件列表按输入顺序。支持 `pattern` 和 `frame_rate` |
| `image`、`webp`、`apng`、`gif` | `AnimatedImage`、`Gif` | 采用文件内的逐帧时长。可以显式覆盖帧率。APNG 独立默认封面不计入播放 |
| `lottie` | `Lottie` | Lottie JSON、gzip TGS、dotLottie 的 .lottie 归档。支持命名时间标记和指定归档中的动画 ID |
| `rive` | `Rive` | .riv 文件，使用 Flutter 端 Rive 引擎，支持画板、时间线、状态机和输入交互 |

## 播放和事件

所有控件支持 `play()`、`pause()`、`resume()`、`stop()`、`restart()`、`reload(src=None)`，以及 `speed`、`paused`、`src`。换文件时 `reload` 重用原构造参数，换格式或图集应创建新控件。`await player.capture()` 返回当前画面的 Pillow RGBA 图像，需要先挂载并等到首帧显示。Rive 的 capture 从 Flutter 读取，其他播放器使用已确认的渲染帧。

除了 Rive，控件都继承 `AnimationView`，接受以下参数。

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `width`、`height` | 480、540 | 逻辑尺寸，正整数 |
| `pixel_ratio` | 1 | 创建时的像素倍率。每个物理边长限 1–4096。父布局变化后按比例显示 |
| `fps` | 30 | 目标刷新率 1–120。和源动画的时间轴独立 |
| `speed` | 1 | 播放倍率，范围 (0, 16] |
| `autoplay` | True | False 时仍显示首帧 |
| `transparent` | True | False 时给控件添加不透明底色，离屏输出保留透明通道 |
| `loop` | True，Live2D 默认 False | 显式动作或帧序列循环。单次播放的 Spine 和帧序列到末尾自动暂停 |
| `on_ready` | None | 首帧经客户端确认后触发，数据是模型信息 |
| `on_hit` | None | 点击结果，坐标为物理像素，左上角是原点 |
| `on_error` | None | 加载或控制指令错误说明 |
| `on_loop` | None | 有限时间轴一次更新跨过循环时调用一次。状态中的 `loops_crossed` 是本帧跨过的次数。Live2D 只统计 SDK 报告结束并由本库重播的动作 |
| `on_complete` | None | 非循环的有限时间轴播放结束，返回当帧状态。Live2D 使用动作回调 |

同步与异步处理器都接收 `AnimationEvent`。`event.control` 是播放器，`event.data` 是事件数据。若回调修改其他 Flet 控件，调用 `page.update()` 显示变更。

- `set_view(zoom=1, x=0, y=0)` 设置缩放和平移。x 正向朝右，y 正向朝上，以半幅为一单位。无参数时回到初始构图。
- `await player.flush(timeout=30)` 在控件已挂载时等待此前命令对应的帧，返回 `Frame`。暂停中也可以使用。适合在按钮事件中执行 `player.seek(t)` 后获取对应画面。请在播放器自身回调之外调用。卸载或重载会中止等待。
- `progress` 为 0 至 1 的进度，未知时长时为 None。`iterations` 为当前时间轴已完成的循环数。隐藏控件时冻结播放器时钟，恢复时从原位置继续。
- `info`、`state`、`current_time`、`duration`、`frames_rendered`、`renderer_pid`、`last_error` 可用于诊断。软件播放器不启动原生子进程。
- 除 Live2D 和 Rive 外，`seek(seconds)` 可以在暂停时定位。Live2D 动作、物理和表情有累积状态，未提供任意时间跳转。
- `snapshot()` 复制最近确认的透明帧。`session()` 和 `export()` 使用构造时的参数创建独立会话，不复用当前画面的临时状态。

## 模型专属操作

### Live2D

```python
actor = anim.Live2D(
    "character.model3.json",
    auto_blink=True,
    auto_breath=True,
    mouse_tracking=True,
    on_motion_start=lambda e: print(e.data),
    on_motion_end=lambda e: print(e.data),
)
actor.set_parameter("ParamAngleX", 12)
actor.set_parameter("ParamAngleX", None)
```

- `info["motions"]` 提供组名和动作数。使用 `play_motion(group, index=0, loop=False)`、`stop_motion()`，或在构造时传入 `motion=(group, index)`。动作结束原因见回调的 `reason`，可能是 `finished`、`stopped` 或 `replaced`。
- `set_expression(name, duration=None)` 切换表情。传入秒数启用临时表情，例如 `actor.set_expression("smile", duration=0.8)`。传入 `None` 重置。
- `set_parameter(name, value)` 在模型允许范围内覆盖参数，None 释放。可用 `actor.set_parameters({"ParamAngleX": 8, "ParamAngleY": -4})` 在同一帧提交多个参数。覆盖在动作和物理更新后、绘制前应用，释放后恢复模型自行计算的姿态。`reset_parameters()` 清除参数和口型覆盖。
- `set_lip_sync(level)` 将外部提供的 0 至 1 数值映射到模型的口型参数范围，None 释放。不会自动读取音频。优先使用模型的 LipSync 参数组，其次查找 `ParamMouthOpenY` 或 `PARAM_MOUTH_OPEN_Y`。可通过 `Live2D(path, lip_sync_ids=["ParamMouthOpen"])` 指定自定义通道。同一参数的显式覆盖优先于口型。查看 `info["lip_sync_ids"]` 和 `state["parameters"]` 确认目标。
- `set_part_opacity(name, value)` 调节 Cubism Part 的透明度，值为 0 至 1，None 释放覆盖。这与旧项目的单 ArtMesh 着色器补丁是两种不同的能力。
- `set_auto_blink(enabled)`、`set_auto_breath(enabled)` 控制自动行为。命中数据提供 `parts`、`drawables` 和模型命名区域 `areas`。`info["hit_areas"]` 列出已定义的区域名称。不执行 ViewerEX 的自定义脚本。

### Spine 和 DragonBones

- `set_animation(name, loop=True)`、`set_skin(name)`、`set_slot_visible(name, visible)` 均可在运行中调用。可用名称来自 `info` 中的 `animations`、`skins` 和 `slots`。
- Spine 支持 `set_animation(name, loop=True, mix=0.0)`、`queue_animation(name, loop=False, mix=0.0)` 和 `clear_queue()`。mix 为过渡秒数。替换主轨会清空队列。切换时 `on_animation_change` 可读取 previous、animation、mix。
- `set_overlay(track, name, loop=True, mix=0.0, alpha=1.0)` 控制 1 至 31 号附加轨道，传入 None 清除对应轨道。附加轨道的效果受动作所含关键帧影响。当前队列和叠加轨道见 `state["queue"]`、`state["overlays"]`。
- Spine 可指定 `atlas` 路径或路径列表、`family`、`pma` 和数值 `fit`。`refit()` 使用下一帧重新计算固定构图。命中检测按绘制顺序和裁剪后的三角形返回顶层插槽，不排除贴图内透明像素。
- DragonBones 可指定 `atlas`、`armature` 和 `canvas_size`。面向 5.x 单图集 JSON，尚未覆盖二进制格式、嵌套子骨架、所有约束和引擎事件。

### 逐帧与矢量动画

- `frame_rate` 设置图片、序列帧或网格的源帧率。`filtering="nearest"` 保留像素边缘。图集和 Aseprite 可用 `tag` 选择起始标签。
- Aseprite 支持图层组和常用混合模式。Tilemap、部分高级混合模式需要先栅格化。不会写回编辑工程。
- Lottie 的 `animation` 可选择 dotLottie 中的 ID，`set_animation(name)` 选择文档内标记。以 rlottie 的渲染能力为限，暂不支持 dotLottie 高级状态机或主题。
- Rive 的 `artboard`、`animation`、`animations`、`state_machines` 指定画板和轨道，`set_animation(name)`、`set_state_machine(name)` 可在运行时切换。循环由文件定义。Rive 使用 Flutter 原生渲染，没有 Python 离屏 session、逐帧 seek 或离屏导出。

## 独立渲染与导出

```python
import asyncio
import flet_anim as anim


async def main():
    player = anim.Spine(anim.sample("spine"), fit=0.73)
    async with player.session() as session:
        frame = await session.frame(0.25, ("animation", "wave", True))
        frame.image().save("pose.png")
    await player.export("idle.webp", fps=25)


if __name__ == "__main__":
    asyncio.run(main())
```

`frame(delta, *commands)` 先处理命令，再推进 delta 秒。返回的 `Frame.pixels` 是紧密排列的预乘 RGBA8888。`Frame.image()` 转为普通 RGBA。原生模型仍需桌面 OpenGL 上下文。

`export(path, duration=None, fps=25, speed=None, loop=None, commands=(), overwrite=False, max_bytes=...)` 可导出 GIF、APNG 或动态 WebP。Live2D 需显式指定动画秒数。`loop` 默认继承播放器，传入 False 将导出文件设为播放一次。默认不覆盖已有文件。默认限制为 256 MiB 原始帧和 10000 帧，编码器会另占内存。Rive 除外。

## 平台

详见[平台说明](platforms.md)。目标是 Flet 桌面，Web 和移动端尚未验证。Rive 依赖客户端的原生支持。请保留主模块保护，仅加载可信的本地文件。
