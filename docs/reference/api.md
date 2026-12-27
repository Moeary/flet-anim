# FletAnim 0.9 API

[桌宠与模型目录](../guide/pets.md) · [模型控制](../guide/model-controls.md) · [模型结构、图层与骨骼](../guide/inspection.md) · [安装与迁移](../guide/installation.md) · [网页适配](../guide/web.md)

`import flet_anim as anim` 是所有控件的公共入口。桌面和动态网页由 Python 所在的主机读取文件。Pyodide 使用构建时放入应用的文件。播放器不接受任意 URL。传入文件路径时应选择可信素材。界面层按需启动后台渲染，只有调用构造函数不会启动渲染进程。

网页项目可用 `anim.run_web(main)` 启动本机服务，或通过 `anim.web_app(main)` 返回可挂载的 ASGI 应用。两者按需加载 `flet[web]`，详见[网页指南](../guide/web.md)。

本地桌面应用可用 `await anim.summon(path)` 直接召唤，或把已挂载的 `Spine`、`Live2D` 复制为独立桌宠。`anim.find_models(folder)` 只扫描模型入口。两个模型控件和它们的会话都支持 `await hit_test(x, y)`，以渲染帧左上角为原点查询上一次绘制的位置，不推进时钟，也不触发点击事件。详见[桌宠与互动](../guide/pets.md)。

## 桌面入口

`anim.play_wallpaper(source, *others, seconds=None, **options)` 在普通应用下方播放一个或多个本地动画。额外角色自动排列，`seconds` 从全部首帧就绪后开始计时。任一窗口关闭时回收整组。独立控制可用 `await anim.summon(path, mode=anim.PetMode.WALLPAPER)`。已有句柄可调用 `await pet.set_mode("wallpaper")`，再用 `await pet.set_mode("desktop")` 切回普通层。切换不重启渲染器。见[壁纸模式](../guide/wallpaper.md)。

`anim.play_desktop(source, *, seconds=None, tap_action=None, **options)` 用于独立脚本。它直接在右下角的透明窗口播放，默认允许其他应用覆盖。右键关闭或按 `Ctrl+C` 退出。`seconds` 为正数时从首帧就绪后开始计时，`tap_action` 为 Live2D 或 Spine 的点按动作，不能与 `click_through=True` 同用。可传 `topmost=True`、`x=100, y=300`、`scale=1.2` 等 `summon` 选项。传路径或 `Model` 时还可指定 `width` 和 `height`，默认均为 320。传入已有控件时沿用控件的播放设置。

已有事件循环时，请用 `pet = await anim.summon(path, mode="desktop")`，退出时调用 `await pet.close()`。从路径或 `Model` 创建的 Live2D 桌面角色在没有指定动作或行为时自动选择待机动作。参见[直接在桌面播放](../guide/pets.md#直接在桌面播放)。

`anim.run_desktop(main)` 可直接用作普通 Flet 主入口，其他关键字参数传给 `ft.run`。在没有 X11 的 Wayland 环境中它会兼容 Flet 1.1.4 的显示检测。已有 Flet 页面可以直接加入播放器。没有图形桌面的 Linux 主机可用 `run_web`、`session` 或 `model.preview()`。

在 `page.window.prevent_close = True` 的 `CLOSE` 事件中，先关闭桌宠管理器，再调用一次 `await anim.close_desktop(page, actor)`。可传入多个主窗口播放器，或传入 `None`。该方法清空页面、等待渲染器释放，并在 Linux 上先切换空画面再隐藏窗口。默认销毁窗口，使用 `destroy=False` 时由调用者负责最后的 `await page.window.destroy()`。仅用于整个桌面窗口退出。替换单个控件时，从页面移除并更新后 `await old.wait_closed()`。

## 动作与示例

`anim.list_actions(path)`、`model.actions` 与 `actor.actions` 返回 `ActionCatalog`。通过 `actions.pairs()`、`actions.as_dict()` 或 `actions[index]` 读取条目，用 `actor.play_action(index)` 循环播放，或 `actor.play_action(item, once=True)` 临时切换。见[动作与下标](../guide/actions.md)。

以下示例代码中的 `anim.sample(...)` 只在本地查找文件。使用发行包时，在任意目录运行 `python -m flet_anim examples fetch all`，也可以只获取所需组件，或替换成自己的路径。已有源码时可在仓库根目录加上 `--source .` 离线导入。详见[按需示例](../guide/examples.md)。

## 选择播放器

```python
import flet_anim as anim

actor = anim.Player(anim.sample("gif"))
skeleton = anim.Spine(anim.sample("spine"), action=0)
scout = anim.Aseprite(anim.sample("aseprite"), tag="Hover")
particles = anim.SpriteSheet(anim.sample("sheet"), tag="Orbit")
```

`Player(src, kind="auto", **options)` 是工厂函数，返回相应类型的真实控件。可以通过 `isinstance(player, anim.Spine)` 判断后端。自动识别会读取文件头或 JSON 内容，显式指定类型可省略检测。未知 JSON 会报错。指定目录表示播放目录下的图片，模型请传配置文件。

`detect(src)` 返回类型名，`sample(name)` 返回已准备好的本地示例路径，缺失时抛出 `FileNotFoundError`。`Player(src, kind="spine")` 等字面量类型可由 mypy 推断成具体控件。未指定类型时，建议用 `isinstance` 缩小返回类型，或直接使用对应类。详情见[安装和诊断](../guide/installation.md)。

`available(kind, family=None)` 只做快速静态判断，检查依赖和两种桥接库的二进制架构。`check_backend(...)` 返回 `BackendCheck`，包括 `ready`、`status`、`code`、`message`、`hint`。Spine 不指定版本时接受任一有效版本。Rive 检查构建扩展及其安装清单。Live2D 诊断会检查桥接库和 Core，缺失时 `code` 为 `live2d_runtime_missing`。无需本地同意记录。桌面应用可用 `await anim.setup_live2d(page, sdk=None, language="en")` 安装缺少的运行时，已安装时直接返回 `True`，详见[安装指南](../guide/installation.md#编译-live2d-桥接库)。要验证实际图形环境可用 `await anim.probe("live2d", "spine", family="4.2")`。该函数不下载依赖，也不会读取用户模型。

| kind | 控件 | 输入及特性 |
| --- | --- | --- |
| `live2d` | `Live2D` | Cubism 3 至 5 的模型 JSON，包含 `.moc3` 与纹理引用。支持 ViewerEX 提取后的 `model0.json`。不支持 Cubism 2 的 .moc |
| `spine` | `Spine` | Spine 3.8、4.0、4.1、4.2、4.3 JSON / 二进制骨骼和图集，或 ViewerEX 包装 JSON。支持多页、多 Atlas、加权网格和裁剪 |
| `dragonbones` | `DragonBones` | DragonBones JSON 骨骼与纹理 JSON。实现图像插槽、子骨架、骨骼层级、关键帧、换肤、网格、FFD、绘制顺序、混合模式和单骨与双骨 IK |
| `aseprite` | `Aseprite` | .ase、.aseprite，RGBA、灰度或索引色，原始、压缩、链接图块，瓦片地图，标签和全部混合模式 |
| `sheet` | `SpriteSheet` | 规则行列图集，或 TexturePacker / PixiJS / Aseprite 导出的 JSON、帧时长、标签和裁边信息 |
| `sequence` | `ImageSequence` | 目录按数字自然排序，文件列表按输入顺序。支持 `pattern` 和 `frame_rate`，`reload()` 可以切换到另一份有序列表或目录 |
| `image`、`webp`、`apng`、`gif` | `AnimatedImage`、`Gif` | 采用文件内的逐帧时长。可以显式覆盖帧率。APNG 独立默认封面不计入播放 |
| `lottie` | `Lottie` | Lottie JSON、gzip TGS、dotLottie 的 .lottie 归档。支持命名时间标记和指定归档中的动画 ID |
| `rive` | `Rive` | .riv 文件，使用 Flutter 端 Rive 引擎，支持画板、时间线、状态机和输入交互 |

## 播放和事件

所有控件支持 `play()`、`pause()`、`resume()`、`stop()`、`restart()`、`reload(src=None)`，以及 `speed`、`paused`、`src`。换文件时 `reload` 重用原构造参数，之后所作的更改不保留，换格式或图集应创建新控件。播放器移出页面再加回，或网页断线重连时，会重新加载模型并恢复皮肤、循环动作、颜色、参数等持续生效的更改，动画从头开始。`await player.capture()` 返回当前画面的 Pillow RGBA 图像，需要先挂载并等到首帧显示。Rive 的 capture 从 Flutter 读取，其他播放器使用已确认的渲染帧。

除了 Rive，控件都继承 `AnimationView`，接受以下参数。

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `width`、`height` | 480、540 | 逻辑尺寸，正整数 |
| `pixel_ratio` | 1 | 创建时的像素倍率。每个物理边长限 1–4096。父布局变化后按比例显示 |
| `fps` | 30 | 目标刷新率 1–120。和源动画的时间轴独立 |
| `speed` | 1 | 播放倍率，范围 (0, 16] |
| `autoplay` | True | False 时仍显示首帧 |
| `web_format` | `"png"` | 动态网页的帧编码。可选 `"webp"`，颜色有损，保留透明度。桌面与 Pyodide 使用本地像素通道 |
| `transparent` | True | False 时给控件添加不透明底色，离屏输出保留透明通道 |
| `loop` | True，Live2D 默认 False | 显式动作或帧序列循环。单次播放的 Spine 和帧序列到末尾自动暂停 |
| `on_ready` | None | 首帧经客户端确认后触发，数据是模型信息 |
| `on_hit` | None | 点击结果，坐标为物理像素，左上角是原点 |
| `on_error` | None | 加载或控制指令错误说明。指令出错不会中断播放。未设置时错误写入日志，加载失败或播放终止的原因还会显示在播放器的位置上，网页访客只看到一句通用说明 |
| `on_loop` | None | 有限时间轴一次更新跨过循环时调用一次。状态中的 `loops_crossed` 是本帧跨过的次数。Live2D 只统计 SDK 报告结束并由本库重播的动作 |
| `on_complete` | None | 非循环的有限时间轴播放结束，返回当帧状态。Live2D 使用动作回调 |

同步与异步处理器都接收 `AnimationEvent`。`event.name` 为事件名，`event.control` 是播放器，`event.data` 为当前事件的独立快照。若回调修改其他 Flet 控件，调用 `page.update()` 显示变更。

事件名依次使用 `ready`、`complete`、`loop`，再分发当前帧产生的 `hit`、`error`、`motion_start`、`motion_end`、`animation_change`、`animation_event`、`track_event` 或 `speech_end`。并非每帧都会产生这些事件。错误载荷是字符串，可使用 `AnimationEvent[str]` 标注。其余事件数据是字典。回调可以是普通函数或异步函数。回调异常交给 `on_error`，错误处理器自身抛出的异常会被记录。长时间运行的回调会阻塞下一帧，适合把耗时工作交给独立任务。

- `set_view(zoom=1, x=0, y=0)` 设置缩放和平移。x 正向朝右，y 正向朝上，以半幅为一单位。无参数时回到初始构图。
- `set_mirrored(enabled=True)` 左右翻转，指针与查询坐标随之换算。也可在构造时传入 `mirrored=True`。
- `await player.flush(timeout=30)` 在控件已挂载时等待此前命令对应的帧，返回 `Frame`。暂停中也可以使用。适合在按钮事件中执行 `player.seek(t)` 后获取对应画面。请在播放器自身回调之外调用。卸载或重载会中止等待。播放器不在屏幕上时没有新画面，等待会以 `TimeoutError` 结束，播放器本身不受影响。
- 播放器滚出列表、所在标签页未选中，或自身、父容器、主窗口被隐藏时，播放会暂停，不触发 `on_error`。重新显示后从原姿势继续。
- 从页面移除控件并执行 `page.update()` 后，可用 `await player.wait_closed(timeout=30)` 等待该控件的资源回收。重载会先释放旧会话再启动新渲染。独立播放器之间可并行。不要在播放器自身回调中等待 `flush()` 或 `wait_closed()`。
- `progress` 为 0 至 1 的进度，未知时长时为 None。`iterations` 为当前时间轴已完成的循环数。隐藏控件时冻结播放器时钟，恢复时从原位置继续。
- `info`、`state`、`current_time`、`duration`、`frames_rendered`、`renderer_pid`、`last_error` 可用于诊断。轻量格式在单独的工作线程渲染。无效动作等可恢复错误会出现在帧事件及 `last_error` 中，成功应用下一条命令后清除。加载失败需要显式 `reload()`。渲染进程若在播放 10 秒以上后意外退出或停止响应（例如显卡驱动重置），播放器会带着当前的外观和动作自动重启一次并记录警告。十分钟内再次失败则触发 `on_error`，此后同样需要 `reload()`。
- 除 Rive 外，`seek(seconds)` 可以在暂停时定位。Live2D 需要声明了时长的动作，定位时重新模拟物理，表情和视线保持不变。
- `snapshot()` 复制最近确认的透明帧。`await player.save_frame(path, snapshot=None, trim=False, overwrite=False)` 保存单帧透明 PNG。`trim=True` 只去除完全透明的边距，画面为空时拒绝写入。
- `render_size` 是当前画面的实际像素尺寸。可用 `session(size=(宽, 高))` 或 `export(path, size=(宽, 高))` 独立指定输出像素，每边 1 到 4096，播放器尺寸与播放位置保持不变。`session()` 和 `export()` 使用构造时的参数创建独立会话，不复用当前画面的临时状态。`export(current=True)` 会带上此后所作的换装、动作、染色等持续生效的更改。

### 同一个播放器的多个订阅者

`unsubscribe = actor.subscribe("hit", handler)` 在原来的 `on_hit` 回调之外新增独立观察者。调用 `unsubscribe()` 取消该订阅，重复取消安全。支持字符串和 `anim.EventName` 枚举。常用事件为 `ready`、`hit`、`loop`、`complete`、`error`，两种模型共有 `animation_event`，另有 Spine 的 `animation_change`、`track_event` 和 Live2D 的 `motion_start`、`motion_end`、`speech_end`。只会收到订阅之后的事件。

每个监听器都会收到独立的 `AnimationEvent` 快照。先执行构造时的回调，再按订阅顺序依次执行同步或异步函数。调度期间取消的回调会跳过，新增的回调从下一次开始。更换源时，旧模型尚未发出的事件会停止分发。请在页面的事件循环中绑定和移除 UI 监听器。需要等待下一帧时，请在回调外调用 `flush()`。画面会等回调结束才继续，耗时的工作请交给 `page.run_task()`。回调抛出的错误会连同出错位置写入日志，不会停止播放。

## 可组合的 Flet 控件

[独立的桌面伙伴示例](../../examples/companion.py) 可以直接执行，使用示例目录中的 Spine 模型或 Aseprite。传入本地 Live2D 或 Spine 路径可改用自己的模型。它展示了多个控件共享同一预览、桌宠独立播放的做法。以下控件都从 `flet_anim` 导入。

| 控件 | 用法 |
| --- | --- |
| `ModelBrowser` | 下拉框，异步 `scan(folder)` 扫描模型目录，`selected_path` 读取所选路径。支持预置的任意动画条目 |
| `MotionPlayer(actor)` | 下拉框，`choices` 读取动作、标签或标记。`select(name)` 保留暂停状态。Live2D 可选 `(group, index)`，`None` 表示停止动作。模型可用 `play_once(motion)` 播放一次反应 |
| `SkinSelector(actor)` | Spine 和 DragonBones 选择皮肤。Live2D 选择表情，`select(None)` 清除表情 |
| `ParameterEditor(actor)` | Live2D 参数范围与当前覆盖值。`select(id)` 选择，`set_value(number)` 限制到模型的参数范围，`set_value(None)` 释放当前参数。未覆盖时显示声明的默认值 |
| `AnimationTimeline(actor)` | 支持定位的动画可用 `seek(0.5)` 跳至中点。`step(-1)` 和 `step(1)` 暂停后逐帧移动，返回目标秒数。新画面出来前，`cursor_time` 已可读取请求的秒数。循环末端保留最后一帧。拖动默认实时预览，可用 `live_scrub=False` 改为松手后定位。没有有限时长时自动隐藏。应用已有刷新循环时传 `auto_refresh=False` 并调用 `refresh()` |
| `ModelInspector` | 树形骨架、图层、蒙版、姿态和选择，见[模型检查](../guide/inspection.md) |
| `PetController(manager)` | 选择和控制独立桌面窗口，见[多实例管理](../guide/pets.md) |

动作、外观、参数、时间轴控件在挂载时自动订阅播放器，在卸载时释放订阅。使用 `bind(new_player)` 切换，或 `bind(None)` 解除关联。绑定不会接管播放器的生命周期。外部代码直接改动动作、皮肤或参数后，可在 `await actor.flush()` 之后调用控件的 `refresh()` 同步当前状态。

## 查询模型

`inspect_model(path)` 离线读取模型结构，无需挂载 Flet 组件。Spine 和 Live2D 还提供 `inspect()`、`list_bones()`、`list_parts()` 和 `list_layers()`，未挂载时会同步读取文件，挂载后复用本次加载的数据。由 `ModelInspector` 负责图形化浏览。完整的代码、CLI、数据边界与坐标说明见[模型结构](../guide/inspection.md)。

## 模型专属操作

这里列出主要签名，示例和注意事项见[模型控制](../guide/model-controls.md)。

### Live2D

下面的示例只创建控件并准备命令。挂载到页面或创建离屏会话时，需要将占位路径替换为有权使用的模型文件。

```python
import flet_anim as anim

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

- `reset_dynamics()` 让物理与呼吸从初始状态重新计算，保留当前动作时间、表情、视线和手动参数。首帧后检查 `info.get("reset_dynamics")`。支持此能力的桥接库定位动作时也会自动重置这两种状态。
- `info["motions"]` 提供组名和动作数。使用 `play_motion(group, index=0, loop=False, priority="force")`、`play_random(group=None, loop=False)`、`seek(seconds)`、`stop_motion()`，或在构造时传入 `motion=(group, index)` 或 `shuffle=组名`。`on_motion_start` 的数据还包括 `duration` 和 `sound`。动作结束原因见回调的 `reason`，可能是 `finished`、`stopped` 或 `replaced`。
- 构造参数 `discover`、`extra_motions`、`extra_expressions` 加载设置文件没有登记的动作和表情。
- `set_expression(name, duration=None)` 切换表情，可传入列表叠加。传入秒数启用临时表情，例如 `actor.set_expression("smile", duration=0.8)`。传入 `None` 重置。
- `set_parameter(name, value)` 在模型允许范围内覆盖参数，None 释放。可用 `actor.set_parameters({"ParamAngleX": 8, "ParamAngleY": -4})` 在同一帧提交多个参数。覆盖在动作之后、物理之前应用，绘制前再次确认，因此头发和衣物会随之摆动。释放后恢复模型自行计算的姿态。`offset_parameter(name, value)` 叠加偏移。`reset_parameters()` 清除参数、偏移和口型覆盖。
- `set_lip_sync(level)` 将外部提供的 0 至 1 数值映射到模型的口型参数范围，None 释放。`speak(wav, delay=0, gain=1)` 按 PCM WAV 的音量驱动口型，`motion_lip_sync=True` 自动使用动作音频。本库不播放声音。优先使用模型的 LipSync 参数组，其次查找 `ParamMouthOpenY` 或 `PARAM_MOUTH_OPEN_Y`。可通过 `Live2D(path, lip_sync_ids=["ParamMouthOpen"])` 指定自定义通道。同一参数的显式覆盖优先于口型。查看 `info["lip_sync_ids"]` 和 `state["parameters"]` 确认目标。
- `model_opacity` 读取动作的整体透明度，未设置时为 1。该值与 `set_color()` 的透明度相乘，作用于合成后的画面。
- `set_part_opacity(name, value)` 调节 Cubism Part 的透明度，值为 0 至 1，None 释放覆盖。播放器读取独立的 `PartOpacity` 曲线，`pose3.json` 中的部件和关联部件由 Cubism 处理。
- `set_color(color, screen=None)` 为整个画面染色，`set_part_color(name, color)` 和 `set_layer_color(id, color)` 为部件或 ArtMesh 正片叠底。
- `set_auto_blink(enabled)`、`set_auto_breath(enabled)`、`set_physics(enabled)` 控制自动行为。命中数据提供 `parts`、`drawables` 和模型命名区域 `areas`。`info["hit_areas"]` 列出已定义的区域名称。不执行 ViewerEX 的自定义脚本。

### Spine 和 DragonBones

- `set_animation(name, loop=True)`、`set_skin(name)`、`set_slot_visible(name, visible)` 均可在运行中调用。可用名称来自 `info` 中的 `animations`、`skins` 和 `slots`。
- Spine 支持 `set_animation(name, loop=True, mix=None, speed=1, reverse=False)`、`queue_animation(name, loop=False, mix=None)` 和 `clear_queue()`。mix 为过渡秒数，未指定时依次采用 `set_mix(from, to, seconds)` 和 `default_mix`。替换主轨会清空队列。切换时 `on_animation_change` 可读取 previous、animation、mix。
- 在 Spine 淡化过渡中调用 `seek(seconds)` 会结束主轨的混合，直接定位到目标动作的指定姿势，保留附加轨道和接下来的队列。暂停时定位到动作末尾也不会提前切到下一个动作。下一次正时间步才推进队列。
- Spine 的 `set_skin()` 可接受皮肤列表。`set_attachment`、`set_color`、`set_slot_color`、`set_bone`、`move_bone`、`follow_pointer`、`set_constraint`、`set_physics`、`nudge_physics` 和 `get_shapes()` 见[模型控制](../guide/model-controls.md)。
- `await actor.get_local_pose(deform=False)` 和 `await session.get_local_pose(deform=False)` 返回只读的 `LocalPose`。字段为 `bones`、`slots` 和 `constraints`，使用条件与局部单位见[读取混合后的动画数据](../guide/model-controls.md#读取混合后的动画数据)。
- `seek(seconds, overlays={1: 0.5, 2: 1.2})` 同时定位主轨和指定的附加轨道。用动作本地秒数，未指定的轨道保持原时间。附加轨道须已开始播放，跳过的时间段不触发关键事件。首帧后可用 `player.info.get("seek_overlays")` 检查桥接库是否支持，旧版可继续单独定位主轨。
- `set_overlay(track, name, loop=True, mix=0.0, alpha=1.0, speed=1, additive=False, reverse=False)` 控制 1 至 31 号附加轨道，传入 None 清除对应轨道。附加轨道的效果受动作所含关键帧影响。当前队列和叠加轨道见 `state["queue"]`、`state["overlays"]`。
- Spine 可指定 `atlas` 路径或路径列表、`family`、`pma` 和数值 `fit`。`refit()` 使用下一帧重新计算固定构图。命中检测按绘制顺序和裁剪后的三角形返回顶层插槽，不排除贴图内透明像素。
- DragonBones 可指定 `atlas`、`armature` 和 `canvas_size`。面向 5.x JSON，自动读取编号的多个图集，也可用 `atlas=[...]` 指定，支持嵌套子骨架、共享网格、骨骼继承选项、IK 关键帧、透明度和常用混合模式。未选中的皮肤内容取自默认皮肤。未指定 `animation` 时播放文件的默认动作，没有则播放第一个。尚未覆盖二进制格式、路径约束、曲面骨骼和引擎事件。

### 逐帧与矢量动画

- `frame_rate` 设置图片、序列帧或网格的源帧率。`filtering="nearest"` 保留像素边缘。图集和 Aseprite 可用 `tag` 选择起始标签。图片中不超过 10 毫秒的帧时长按 100 毫秒播放，与浏览器一致，需要更快时指定 `frame_rate`。各帧尺寸不同时按最大的尺寸居中，缩放比例不变。
- 行列图集用 `frame_count` 略去末尾的空格，用 `animations={"left": range(0, 4), "right": range(4, 8)}` 按从 0 开始的帧号命名动作，再用 `tag` 或 `set_animation()` 选择。JSON 图集读取 Aseprite 标签和 PixiJS 的 `animations`，也可用这个参数补充。打包工具拆成多页的图集（PixiJS 的 `related_multi_packs`、Phaser 的 `textures`）会合并读取，各页的帧按名称中的数字排序。
- Aseprite 支持图层组、瓦片地图（含翻转）和编辑器的全部 18 种混合模式。引用外部文件的瓦片集需要先嵌入工程。不会写回编辑工程。
- Lottie 的 `animation` 可选择 dotLottie 中的 ID，`set_animation(name)` 选择文档内标记。多动画归档优先使用显式 ID，然后检查初始动画、清单中的第一个动画和归档顺序。被读取的清单、动画与引用图片合计限制为 32 MiB。暂不支持 dotLottie 高级状态机或主题。
- Lottie JSON 引用的图片从文件旁读取，单个动画合计不超过 32 MiB，缺少图片时报错。网址上的图片需要先保存到本地。渲染由 rlottie 完成，它画不出文字图层、表达式、特效、混合模式、图层样式等内容。文件中含有这些内容时会写一条警告日志，`player.info["unsupported"]` 列出名称。文字可在编辑器中先转成形状，表达式可先转成关键帧，再导出。
- Rive 的 `artboard`、`animation`、`animations`、`state_machines` 指定画板和轨道，`set_animation(name)`、`set_state_machine(name)` 可在运行时切换。循环由文件定义。网页使用 `web_asset` 指定站点公开资源的相对路径，默认取本地文件名。Rive 使用 Flutter 原生渲染，没有 Python 离屏 session、逐帧 seek 或离屏导出。

## 独立渲染与导出

```python
import asyncio
import flet_anim as anim


async def main() -> None:
    player = anim.Spine(anim.sample("spine"), width=240, height=240, fit=0.73)
    async with player.session() as session:
        frame = await session.frame(0.25, ("animation", "wave", True))
        frame.image().save("pose.png")
    await player.export("idle.webp", fps=25)


if __name__ == "__main__":
    asyncio.run(main())
```

`session()` 返回实现 `Session` 协议的单次使用会话，配合 `async with` 使用。需要重新打开时请创建新会话。`close()` 可重复等待。`frame(delta, *commands)` 先处理命令，再推进 0 至 60 秒。每个命令是以非空名称开头的元组或列表，只传入可序列化的有限值。结构错误会直接抛出 `ValueError`，不会关闭会话。后端拒绝动作或参数时，请检查 `Frame.events` 中的 `["error", 消息]`。取消已提交的请求、超时或渲染器退出后请重新创建会话。返回的 `Frame.pixels` 是紧密排列的预乘 RGBA8888。`Frame.image()` 转为普通 RGBA。原生模型仍需桌面 OpenGL 上下文。

`export(path, *, start=0, duration=None, fps=25, speed=None, size=None, loop=None, commands=(), current=False, overwrite=False, max_bytes=..., on_progress=None)` 可导出 GIF、APNG 或动态 WebP。可定位的动作按源动画秒数指定 `start` 和 `duration`，省略时长则导出剩余部分。没有固定时长的动作需从 0 开始并指定时长。`on_progress` 接收 0 至 1 的小数，写入完成后才报告 1。

用 `anim.export_frame_durations(duration / speed, fps=25, gif=False)` 可在渲染前取得各帧的毫秒数。列表长度是采样帧数，求和即预计输出时长。GIF 的时间单位是 10 毫秒，WebP 和 APNG 是 1 毫秒。编码器可能合并连续相同的帧。

浏览器会放慢每帧不超过 10 毫秒的动画，所以帧率最高取 GIF 50、WebP 和 APNG 90，更高的 `fps` 按上限导出，总时长不变。`overwrite=True` 也不会覆盖播放器正在读取的模型、贴图、图集或序列帧。`loop` 默认继承播放器，传入 False 将导出文件设为播放一次。GIF 采用 255 色加一个透明索引，alpha 低于 128 时完全透明，其余像素不透明。需要半透明时使用 APNG 或 WebP。默认不覆盖已有文件。默认限制为 256 MiB 原始帧和 10000 帧，编码器会另占内存。Rive 除外。

## 平台

详见[平台说明](../guide/platforms.md)。网页的进程管理、断线行为和静态预览见[网页指南](../guide/web.md)。移动端尚未验证。Rive 依赖客户端的原生支持，使用 Linux 时请留意 [X11 退出限制](../guide/platforms.md#linux-上的-rive)。请保留主模块保护，仅加载可信的本地文件。
