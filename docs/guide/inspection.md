# 模型结构、图层与骨骼

FletAnim 0.8 支持三种用法。脚本可以直接读取文件，Flet 应用可以复用已加载的模型，Studio 可以在画面和层级树之间选择对象。所有操作只影响当前预览，源文件保持不变。

![Studio 选中 Lumi 的 arm1b 骨骼](../images/inspector.png)

在 Studio 中，右侧「模型结构」会关联当前播放器。顶部的树形图标可独立打开 `.skel`、`.moc3` 或 JSON 文件，即使缺少贴图也可以浏览清单。只读面板不改变左侧的播放进度或显隐状态。

只需要动作时，使用 `table = anim.list_actions(path)` 即可，见[按下标播放](actions.md)。本页的 `anim.sample()` 和 `--sample spine` 使用可选的 Lumi 示例。安装 wheel 后先[获取 spine 组件](examples.md)，或传入自己的路径。

## 加载后先检查资源

`Model.load()` 接受路径或 `find_models()` 返回的条目。它只读取本地文件，默认无需渲染器。以下示例可在基础安装中执行。

```python
import flet_anim as anim

model = anim.Model.load(anim.sample("spine"))
print(model.animations, model.skins, len(model.bones))
report = model.validate(check_runtime=True)
for issue in report.issues:
    print(issue.code, issue.path, issue.message)
if report.runtime and not report.runtime.ready:
    print(report.runtime.hint)
if report.ok:
    preview = model.player(width=400, height=400)
```

- `model.resources` 含入口、图集、贴图、动作、表情等引用。相同角色和路径只列一次。`model.changed_files` 按大小和修改时间检查已记录的文件，不能识别保留时间和大小的改动。`model.refresh()` 获取新快照，`validate()` 每次重新检查磁盘。
- Spine JSON 直接提供 `animations`、`skins`、`bones` 和 `layers`。Live2D 配置提供 `motions`（组名和从零起算的序号）、`expressions` 和 `hit_areas`。有显示信息时还可取得参数和部件标签。
- 默认的空列表可能表示尚未解析二进制。用 `Model.load(path, inspect=True)` 或 `model.refresh(inspect=True)` 取得完整清单。它会启动隔离进程，需要下文的运行时和入口保护。用 `model.inspect()` 可单独返回 `ModelStructure`。
- `report.valid` 只表示文件检查没有错误。`report.ok` 还要求所请求的运行时依赖检查通过。这个检查不创建 OpenGL 上下文，也不会证明二进制完整可播。驱动和实际渲染请用 `doctor --probe` 和播放器验证。
- `validate_model(path)` 也可以直接检查损坏的入口。`missing` 含缺失的可选文件，声音和显示标签缺失属于警告。默认校验贴图文件头和 Pillow 支持的完整性信息，`check_images=False` 可以跳过。路径可以跨目录，只对可信的本地模型使用。Flet 事件里用 `await asyncio.to_thread(anim.validate_model, path)`。
- `python -m flet_anim validate --sample spine --runtime` 仅向标准输出写 JSON。传入文件路径可替换 `--sample spine`，多图集可重复指定 `--atlas`。检查失败退出码为 1，`--strict` 还会对警告返回 1，命令行参数错误返回 2。

### 检查真实渲染和生成预览

静态检查会在 Spine JSON 的所有皮肤中查找图集区域，包括 4.1 和 4.2 的序列贴图。缺少区域时，`missing_region` 会指出皮肤、插槽和附件。二进制骨架的静态检查仅覆盖文件依赖和版本头。要验证实际模型能否加载，可用以下命令运行一次隔离渲染。

```bash
python -m flet_anim validate --sample spine --render
python -m flet_anim validate "./models/character.model3.json" --render --timeout 60
```

Python 中可用 `report = await model.probe()` 或 `await anim.probe_model(path)`。`report.valid` 只表示文件校验通过，`report.ok` 包含本次要求的全部检查。`report.render.status` 为 `blocked`（前置检查失败）、`error`（渲染失败）或 `rendered`（得到一帧）。检查默认姿势前进 0.1 秒后的 256 × 256 图像。全透明时给出 `empty_pose` 警告，有些角色会从透明开始。不能凭这一帧推断所有动作、遮罩或换肤都正确。

要获取实际图像，请从异步入口调用 `frame = await model.preview(width=256, height=256, delta=0.1)`，再用 `frame.image()` 取得 Pillow 图像。也可传入 `skin`、`animation` 或对应后端的其他构造参数。每次都会新建并释放会话，只适合偶尔预览。批量取帧请复用 [session](../reference/api.md)。入口脚本要保留 `if __name__ == "__main__"` 保护。原生渲染只在可信模型和原生 Python 主机上运行。

### 在页面中浏览目录

`anim.ModelBrowser(samples={"Lumi": anim.sample()})` 是 Flet 下拉框，可以通过 `on_select` 读取 `event.control.selected_path`。异步调用 `await picker.scan(folder)` 替换扫描结果，保留创建控件时提供的条目，重名自动编号。多次扫描仅应用最后一次请求。选中外部模型后，`picker.selected_model` 提供 `ModelFile`，`await picker.validate_selected(check_runtime=True)` 可用来显示安装提示和资源清单。在 Studio 中，点播放设置下模型名旁的清单图标即可检查当前模型。

## 不开窗口查看模型

在源码目录可以直接运行 `pixi run --locked inspect --tree` 查看仓库中的骨架。下面的示例只需要基础包。Spine JSON 读取不需要图集、贴图、编译器或图形驱动。

```python
import flet_anim as anim

model = anim.inspect_model(anim.sample("spine"))
print(len(model.bones), len(model.layers))
print(model.bone("arm0b").parent)
print([layer.id for layer in model.list_layers(bone="arm0")])
print([item.path for item in model.attachments_for("slot-body", skin="peach")])
```

示例中的 Lumi 有 19 根骨骼、18 个插槽和 36 条跨皮肤的附件记录。`arm0b` 的父骨骼为 `arm0`。按骨骼过滤默认包含后代，传入 `recursive=False` 只查直接绑定的插槽。

```bash
python -m flet_anim inspect --sample spine --tree
python -m flet_anim inspect --sample spine --tree --search slot-arm0c
python -m flet_anim inspect --sample spine --bones --layers --bone arm0
python -m flet_anim inspect --sample spine --layers --top-first
python -m flet_anim inspect --sample spine --attachments --search peach
python -m flet_anim inspect --sample spine --structure > lumi.json
```

`--tree` 输出文本，父节点会随搜索结果保留。列表与 `--structure` 输出 JSON，适合交给其他 Python 工具解析。把 `--sample spine` 替换成自己的模型路径即可。未指定结构选项的 `inspect` 保留原来的完整渲染器检查。

| 输入 | 需要准备 | 可读内容 |
| --- | --- | --- |
| Spine JSON、指向 JSON 的 ViewerEX 配置 | 基础包 | 骨骼父子关系、初始变换、插槽顺序、混合模式、皮肤和附件 |
| Spine 二进制骨骼或对应的 ViewerEX 配置 | 匹配版本的 0.5 至 0.8 桥接库 | 只读骨架时不需要图集和贴图。显式传入 `atlas=` 会额外解析图集和页映射。实际播放仍需资源齐全 |
| Live2D 模型 JSON 或单个 `.moc3` | live2d-py 或本地兼容绑定。V3 清单不要求贴图、动作或物理配置 | ArtMesh ID、顶点数、三角形数、Part、参数范围及显示名称 |
| Cubism `.cdi3.json` 显示信息 | 基础包 | 部件、参数和参数分组的名称，不含网格或骨架 |
| Cubism `.moc3` 或其配置文件 | 显式指定受信任的 Cubism Core | 另可查询网格与 Part 关系、部件树、纹理编号、遮罩来源、初始透明度和绘制顺序。可用字段取决于 Core 版本 |

`inspect_model(src, kind="auto", atlas=None, family=None, core=None, timeout=30)` 返回不可变的 `ModelStructure`。原生解析在隔离的子进程中进行，调用方应保留 `if __name__ == "__main__"`。在异步界面中读取尚未挂载的外部模型，可用 `await asyncio.to_thread(anim.inspect_model, path)`。只处理可信输入，进程隔离不能代替安全沙箱。

## Live2D 的图层

Cubism 的 Part 是部件，ArtMesh 是可绘制网格。没有 Part 的模型仍可能有大量 ArtMesh。Live2D 不会生成虚构的 Spine 骨骼。默认按 SDK 索引列出网格，`order=None` 表示不知道真实绘制顺序。显示名来自模型声明的 DisplayInfo、同名 `.cdi3.json` 或 UserData 中的 ArtMesh 标签。读取独立的 `.moc3` 时也会查找同名的 `.cdi3.json` 与 `.user3.json`。调用控制命令请传 ID，显示名可以重复。

```bash
python -m flet_anim inspect "/path/to/actor.moc3" --layers
python -m flet_anim inspect "/path/to/actor.model3.json" --layers
python -m flet_anim inspect "/path/to/actor.model3.json" --parts --parameters
python -m flet_anim inspect "/path/to/actor.cdi3.json" --parameters --search eye
python -m flet_anim inspect "/path/to/actor.model3.json" --core "/path/to/Live2DCubismCore.dll" --layers --part PartFace --top-first
```

可在 `anim.Live2D(path, core=...)`、`anim.inspect_model(path, core=...)` 或环境变量 `FLET_ANIM_CUBISM_CORE` 中指定自己有权使用的 Core 动态库路径。该库是可执行代码，请从可信来源取得。不会自动在模型目录寻找动态库，也不会读取配置中指定的可执行路径。只查询结构时也可以单独使用 Core，无需安装绑定。仅有 `.moc3` 且使用 live2d-py 时，工具会在私有临时目录创建一个指向原文件的最小配置，结束时自动清理。播放仍需要模型配置、贴图、live2d-py 和图形驱动。

Core 查询使用独立的初始姿势。绑定未暴露的实时透明度和层次顺序一律留空。网格高亮只叠加线框。显隐和透明度控制针对 Part，不能逐个隐藏任意 ArtMesh。参见 [Cubism Core API](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core-api-reference/) 与[分发说明](../project/distribution.md)。

## 在自己的 Flet 页面里放置检查面板

安装 `[spine]` 和 4.2 运行时后，可直接使用下面的页面。按名称筛选，选中骨骼可查看关节，选中插槽可查看网格。点击画面可以反选图层。复制按钮只在点击时写入剪贴板。

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page) -> None:
    panel = anim.ModelInspector(width=320, height=540, language="zh")
    actor = anim.Spine(
        anim.sample("spine"), width=360, height=360,
        on_ready=panel.on_ready, on_hit=panel.on_hit,
    )
    page.add(ft.Row([actor, panel]))


if __name__ == "__main__":
    ft.run(main)
```

- 面板也可以绑定离线数据，例如 `anim.ModelInspector(model, language="zh")`。此时只能浏览和复制。默认每页创建 40 行，`page_size` 可调整。
- 有自己的回调时，可在首帧确认后调用 `panel.bind(actor)`，将命中事件传给 `panel.on_hit(event)`。更换模型时可用 `panel.bind(None)` 解除关联。
- `set_mode("tree" | "groups" | "layers")` 分别切换层级、骨骼或部件、图层。用 `search(text)`、`select_bone(name)`、`select_part(id)`、`select_layer(id)`、`clear_selection()` 控制选择。`selection` 和 `rows` 返回当前选中项和筛选结果。
- 刷新按钮或 `await panel.refresh_pose()` 读取当时的几何信息。显示的时间对应采样帧。Spine 的图层列表会根据当前绘制顺序重新排列，最上层在前。

## 初始结构与当前姿势

初始结构可通过 `actor.inspect()`、`actor.list_layers()`、`actor.list_bones()` 和 `actor.list_parts()` 读取。未挂载时每次调用会同步解析文件，批量查询建议保留一次解析的结果。已挂载的控件在 `on_ready` 后通过 `actor.structure` 直接访问。同一个对象可以在关闭会话后保留。旧版 `info["slots"]`、`info["parts"]` 等仍然可用。新增 `info["bones"]` 或 `info["drawables"]` 和可序列化的 `info["structure"]`。

```python
import asyncio
import flet_anim as anim


async def main() -> None:
    actor = anim.Spine(anim.sample("spine"), width=320, height=320, pixel_ratio=2)
    async with actor.session() as session:
        await session.frame(0.25)
        pose = await session.get_pose()
        joint = pose.bone("arm0b")
        print(joint.start, joint.end, pose.width, pose.height)
        print(pose.layer("slot-body").attachment)
        mesh = await session.get_mesh("slot-body")
        print(mesh.bounds, len(mesh.triangles))


if __name__ == "__main__":
    asyncio.run(main())
```

`get_pose()` 与 `get_mesh(id)` 只在请求时传递数据，不推进时间。取消已发出的只读查询时，工作进程会先完成该请求，下一次绘制不会收到过期响应。离屏会话要先生成一帧。挂载控件也支持同名方法。若要查询特定姿势，可在按钮事件中暂停、定位后先 `await actor.flush()`。

- `Bone.x/y/rotation/scale_x/scale_y/shear_x/shear_y` 为局部初始值。`BonePose.start/end` 为当前骨骼原点、末端，零长度骨骼两者相同。坐标以渲染缓冲左上角为原点，单位为物理像素。父布局缩放和留白另算。
- `LayerMesh.vertices` 与 `triangles` 表示当前画面中的顶点和三角形索引。`bounds` 为左、上、右、下四个坐标。允许超出画布范围。Spine 使用裁剪后的三角形，隐藏或没有几何的插槽返回空网格。Live2D 提供变形后的网格，未按透明像素和遮罩裁切。边界框不等于像素命中。
- `Spine.show_bones(selected="body")` 显示骨架，`show_bones(False)` 关闭。`highlight_layer(id)` 开启单个图层线框，传入 None 清除。叠加只影响当前控件的画面与捕获，重新创建的离屏会话不继承。
- `Spine.set_bone_visible(name, False)` 默认隐藏绑定到该骨骼和子骨骼的插槽。按插槽设置的显隐独立保留。`Live2D.set_part_visible(id, False)` 不会覆盖 `set_part_opacity` 的数值。`reset_visibility()` 清除相应的显隐覆盖。
- 旧 0.4 桥接库可播放，但缺少二进制清单和姿势查询能力。安装匹配的新运行时，或在目标环境执行 `python -m flet_anim build-spine all` 重新编译。可用 `doctor --backend spine --strict` 检查 `structure_queries`。
