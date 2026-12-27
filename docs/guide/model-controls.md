# 模型控制

本页介绍 `Live2D` 与 `Spine` 在播放动作之外的控制能力：事件、换装、染色、口型、骨骼、物理和时间轴。所有方法都可以在挂载前或播放中调用，命令随下一帧生效。名称写错时不会中断播放，说明会出现在 `on_error` 和 `last_error` 中。换装、染色、参数等持续生效的设置在播放器移出页面再加回后仍然保留，`reload()` 则回到构造参数。

可用名称来自 `actor.info`，也可以用 `actor.actions`、`actor.list_layers()` 等接口查询，见[模型结构](inspection.md)。

## 动作里的事件

动画师可以在时间轴上放置事件，用来触发音效、粒子或游戏逻辑。两种模型共用 `on_animation_event`。

```python
import flet_anim as anim


def on_event(e: anim.AnimationEvent) -> None:
    print(e.data["name"], e.data["time"])


hero = anim.Spine("hero.skel", animation="walk", on_animation_event=on_event)
girl = anim.Live2D("girl.model3.json", motion=("Idle", 0), on_animation_event=on_event)
```

| 模型 | 事件来源 | `e.data` |
| --- | --- | --- |
| Spine | 动画中的事件关键帧 | `name`、`time`、`track`、`animation`，以及 `int`、`float`、`string`、`audio`、`volume`、`balance` |
| Live2D | `motion3.json` 的 UserData | `name`、`time`、`group`、`index` |

`actor.events` 列出模型声明的事件名。一次更新跨过多个事件时按时间顺序逐个触发。`seek()` 跳过的事件不触发。

Spine 另有 `on_track_event`，报告各轨道的 start、interrupt、end 和 complete。这类通知较频繁，只有设置回调或订阅 `"track_event"` 后才会发送。

## Live2D

### 动作

```python
actor = anim.Live2D(
    "girl.model3.json",
    shuffle="Idle",           # 待机组随机循环，True 表示所有组
    motion_lip_sync=True,     # 按动作音频自动张嘴
    discover=True,            # 加载目录中未被引用的动作与表情
)
actor.play_random("TapBody")
actor.play_motion("TapBody", 1, priority="normal")
actor.seek(1.5)
```

- `play_random(group=None, loop=False)` 随机选择动作，有其他选择时不会连续重复。循环模式每次换一个。`play_once()` 结束后会回到随机待机。
- `priority` 可为 `idle`、`normal`、`force`，默认 `force`。前两者只能打断优先级更低的动作，被忽略的请求不报错。
- `seek(seconds)` 定位当前动作，`AnimationTimeline` 也可直接绑定。需要 Cubism 3 以上并在文件中声明了时长。定位从默认姿势开始，重新模拟最后几秒的物理。新版桥接库会重置动作时钟、物理积分状态和呼吸相位，减少来回定位的误差。视线、临时表情与手动输入仍然保留。
- 首帧后用 `actor.info.get("reset_dynamics")` 检查支持情况。支持时可单独调用 `actor.reset_dynamics()` 清空物理状态和呼吸相位，动作时间、参数与启用开关保持原值。旧 ABI 1 桥接库仍可定位，但会带入先前的动态状态。
- `anim.AnimationTimeline(actor)` 在拖动时暂时停播，每秒最多预览 20 次。松手后精确定位，并恢复拖动前的播放状态。大型模型可以用 `live_scrub=False` 仅在松手时定位。
- 许多模型的设置文件没有登记全部动作和表情。`discover=True` 会在模型目录中查找其余的 `*.motion3.json` 与 `*.exp3.json`，动作归入 `Extra` 组，表情使用文件名。0.9 识别大小写不同的扩展名，重名时依次尝试相对路径与数字后缀，保留配置中和手动指定的表情名。也可以用 `extra_motions={"Wave": ["wave.motion3.json"]}` 和 `extra_expressions={"Angry": "angry.exp3.json"}` 明确指定。

### 声音与口型

本库不播放声音。`on_motion_start` 的数据包含 `sound`（音频文件路径或 `None`）和 `duration`，可交给任意音频控件，例如 [flet-audio](https://pypi.org/project/flet-audio/)。`actor.sounds` 列出全部动作音频。

```python
actor.speak("hello.wav", delay=0.08)   # 同时由你的音频控件播放 hello.wav
actor.stop_speaking()
```

`speak()` 分析音量并驱动口型，读完后触发 `on_speech_end`。只支持未压缩的 PCM WAV，其他格式请先转换。`delay` 用来补偿音频输出延迟，`gain` 调整张嘴幅度。口型随播放器时钟前进，`speed` 不为 1 或播放器被隐藏时会与声音错开。实时语音请改用 `set_lip_sync(level)` 逐次提交 0 至 1 的强度，它优先于 `speak()`。

### 表情与参数

- `set_expression(["Smile", "Blush"])` 叠加多个表情，需要 Cubism 3 以上。传单个名称或 `None` 恢复原来的用法。
- 暂停后切换或清除表情会在下一帧显示完整效果，动作时间保持不变。播放时仍按表情文件渐变。要在播放中直接完成过渡，可在 `set_expression()` 后调用 `settle_expression()`。
- `set_parameter(name, value)` 固定参数值。从 0.8 起固定值在物理之前提交，头发和衣物会随之摆动，适合面部捕捉。
- `offset_parameter(name, value)` 在动作、视线和呼吸之上增加偏移，`None` 移除。同一参数被固定时忽略偏移。
- `set_physics(False)` 冻结头发与衣物的物理模拟，需要 Cubism 3 以上。

`anim.ParameterEditor(actor, language="zh")` 可以按显示名或 ID 搜索，支持滑杆和数值输入。界面只接受范围内的有限数字。调用 `await editor.refresh_pose()` 可读取当前参数值，同一渲染帧只采样一次。正在输入时，刷新不会覆盖草稿。Studio 在设置面板可见时定期刷新。

`editor.held` 返回固定参数的副本。`editor.set_value(None)` 释放当前项，`editor.release_all()` 释放全部固定值。二者都保留附加偏移和口型控制。

### 颜色

```python
actor.set_color("#ff8080")                # 整体变红
actor.set_color((1, 1, 1, 0.4))           # 整体淡出，不会透出内部图层
actor.set_color(None, screen="#ffffff")   # 纯白剪影，可作受击闪光
actor.set_part_color("PartArm", "#80ff80")
actor.set_part_color("PartHair", None, screen="#203040")  # 滤色，只提亮
actor.set_layer_color("ArtMesh12", (1, 0.5, 0.5))
actor.set_color(None)
```

颜色接受 `ft.Colors.RED` 等 Flet 颜色、`#RGB`、`#RRGGBB`、`#RRGGBBAA` 或 0 至 1 的序列，也接受 `ft.Colors.with_opacity()` 的结果。八位写法的透明度在最后，与 Flet 的 `#AARRGGBB` 不同。`primary` 等随主题变化的颜色需换成固定颜色。部件颜色会作用于子部件，图层颜色覆盖所属部件。部件和图层默认正片叠底，用 `screen=` 另加滤色，两者都为 `None` 时恢复模型原色。透明度请用 `set_part_opacity()`。若模型自身用参数控制叠底颜色，对相关部件染过色后该效果会停留在白色，`reload()` 可恢复。

`actor.user_data` 返回在 Cubism Editor 中写入 ArtMesh 的备注。

## Spine

### 动画与轨道

```python
actor = anim.Spine(
    "hero.skel",
    animation="idle",
    default_mix=0.2,          # 未指定 mix 的切换都过渡 0.2 秒
    texture_filter="mipmap",  # 默认 atlas，遵循图集设置
)
actor.set_mix("idle", "run", 0.1)
actor.set_animation("run", speed=1.5)
actor.set_animation("door", loop=False, reverse=True)
actor.set_overlay(1, "breathe", additive=True, alpha=0.5)
actor.set_track(1, alpha=0.2)
if actor.info.get("seek_overlays"):  # 在首帧就绪后读取
    actor.seek(0.8, overlays={1: 0.4})  # 同一帧定位主轨和呼吸轨
```

- 倒放需要 Spine 4.0 以上。
- 附加叠加（`additive=True`）把动作差值加到下层轨道。

### 换装

```python
actor.set_skin(["body/base", "hair/long", "clothes/red"])
actor.set_attachment("weapon", "sword")
actor.set_attachment("weapon", None)      # 空手
actor.reset_attachment("weapon")          # 交还给动画和皮肤
```

皮肤列表按顺序合并，后面的覆盖前面的同名附件。`set_attachment()` 的选择不会被动画的附件关键帧改回。

### 颜色

`set_color()` 作用于整副骨架，`set_slot_color(slot, color)` 作用于一个插槽，均与动画自身的颜色相乘，支持透明度。`dark` 参数抬高暗部：`set_color("#ffffff", dark="#ffffff")` 得到纯白剪影。传入 `None` 恢复。

### 骨骼、约束与物理

```python
actor.follow_pointer("crosshair")         # 骨骼跟随指针，常用于瞄准
actor.move_bone("target", 240, 120)       # 移到播放器中的像素位置
actor.set_bone("head", rotation=15, add=True)
actor.set_bone("head", scale_x=1.4, scale_y=1.4)
actor.reset_bone("head")

actor.set_constraint("aim-ik", mix=0.5)
actor.reset_constraint("aim-ik")

actor.nudge_physics(40, 0)                # 像是角色被向右推了 40 像素
actor.set_physics(False)
```

- 骨骼设置在动画之后、约束求解之前应用，因此移动 IK 目标会带动整条手臂。`add=True` 在动画之上叠加。
- `actor.constraints` 列出约束的名称、类型和 IK 目标。可调的值随类型不同，IK 有 `mix`、`softness`、`bend`、`stretch`，路径有 `position`、`spacing`，物理有 `inertia`、`strength`、`damping`、`wind`、`gravity` 等。同名的不同约束用 `kind` 区分。
- 物理需要 Spine 4.2 以上。`reset_physics()` 让摆动立即静止。

### 读取混合后的动画数据

渲染首帧后可读取局部姿态。查询不会推进播放、重算物理或重发事件。

```python
if actor.info.get("local_pose"):
    pose = await actor.get_local_pose(deform=True)
    transforms = {bone.name: bone for bone in pose.bones}
    draw_order = [slot.name for slot in pose.slots]
    controls = {(c.kind, c.name): dict(c.values) for c in pose.constraints}
```

- `LocalBone` 记录骨骼相对父级的实际位置、角度、带符号缩放和剪切。骨骼数值与约束字段来自混合后的动画，临时的 `set_bone()` 和 `set_constraint()` 覆盖已经还原。屏幕位置请用 `get_pose()`。
- `LocalSlot` 按从后到前的绘制顺序排列，保留当前附件名、插槽 RGBA、可选暗色 RGB 以及图像序列索引。索引 `-1` 表示使用初始设置。颜色尚未与图集、附件颜色或临时染色相乘。
- 需要网格变形时加 `deform=True`。未请求时 `slot.deform` 为 `None`，请求后无变形时为空元组。未加权网格返回局部顶点坐标，加权网格按每个骨骼影响返回偏移量。
- 离屏渲染可用 `await session.get_local_pose()`。旧版 ABI 2 运行库继续支持原有播放与几何查询，查询局部姿态需要 0.9 桌面包中的桥接库，或用当前源码重新编译对应版本的 Spine 桥接库。

### 碰撞框与挂点

`await actor.get_shapes()` 返回当前帧的边界框多边形和点附件，坐标为播放器中的像素，点附件还带有朝向。点击落在边界框内时，`on_hit` 的数据包含 `boxes`，也可以用 `actor.on_tap("head-box", motion="nod")` 绑定反应。

## 共用的画面操作

- `set_mirrored(True)` 左右翻转画面，适合让角色转身。点击、视线、骨骼跟随和坐标查询都会随之换算。构造参数为 `mirrored=True`，逐帧动画和 Lottie 也可使用。
- `set_view(zoom, x, y)` 缩放和平移。旋转可直接使用 Flet 控件自带的 `rotate` 属性。
- `await actor.get_parameters()` 返回 Live2D 全部参数的当前值，包含动作、物理和覆盖的结果。

`clone()`、`summon()` 和桌宠布局会保留皮肤组合、表情组合、随机待机、镜像、附加文件和物理开关。染色、骨骼、约束、部件显隐和固定的参数等持续生效的修改同样保留。`clone()` 还保留 `set_lip_sync()` 指定的固定开合度。语音驱动的瞬时口型、拖动中的骨骼、注视与物理的瞬时状态不保留。

导出默认使用构造参数，`export(path, current=True)` 则带上当前外观和动作。要从预览位置开始导出，在有时长的动作中传入 `start=actor.current_time`。要取得画面中的这一帧，请用 `await actor.capture()`。详见[网页与导出](getting-started.md#6-网页与导出)。

### 按动作帧率定位

对已绑定的时间轴调用 `timeline.step(1)` 或 `timeline.step(-1)`，播放器会暂停并前进或后退到相邻的帧边界。Live2D 优先采用当前动作的 `Meta.Fps`，可用 `actor.motion_fps` 读取该值。没有有效帧率时默认采用 30 FPS，也可以用 `timeline.step(1, fps=24)` 指定。预览窗口的刷新率和播放倍速不会改变这一跨度。在界面按钮事件中，逐帧定位后可以用 `await actor.flush()` 等待新帧显示，再保存画面。

## 更新已安装的运行时

本页的 Spine 控制需要当前版本的桥接库。早先编译的库仍能播放动画，调用控制方法时会提示重新构建：

```console
python -m flet_anim build-spine 4.2
```
