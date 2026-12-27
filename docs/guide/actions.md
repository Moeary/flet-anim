# 从模型直接选择动作

在其他项目中使用时，把模型入口文件传给 `anim.list_actions(path)`。Live2D 请选择模型配置，Spine 可选择 JSON、二进制骨架或受支持的 ViewerEX 入口。读取动作不需要创建 Flet 页面。可选示例里的 Lumi 用来演示相同的接口。桌面 wheel 已内置 Lumi。使用通用包时，先按[示例指南](examples.md)获取 `spine` 或 `actions` 组件。

![Flet 动作浏览器中的 Lumi，左侧预览，右侧为动作与可复制的 Python 调用](../images/actions.png)

点击右侧标题旁的 `{}` 可以复制整个模型的 Python 配对列表、索引字典或完整 JSON。在搜索结果或分页中操作也会保留全部原始下标。底部两个复制按钮分别提供所选动作的下标和键调用。点「播放一次」后，复制的代码会带上 `once=True`。

## 读取下标、键和值

```python
import flet_anim as anim


def show_actions(path: str) -> None:
    actions = anim.list_actions(path)
    print(actions.pairs())
    print(actions.as_dict())
    for item in actions:
        print(item.index, item.label, item.key, item.motion)
        assert actions[item.key] is actions[item.index]
        assert actions[item.motion] is item


if __name__ == "__main__":
    show_actions(str(anim.sample("spine")))
```

| 用途 | Spine 示例 | Live2D 示例 |
| --- | --- | --- |
| `actions.pairs()` 有序的下标与后端参数 | `((0, "idle"), (1, "wave"))` | `((0, ("Idle", 0)), (1, ("Tap", 0)))` |
| `actions.as_dict()` 键到全局下标 | `{"idle": 0, "wave": 1}` | `{"Idle[0]": 0, "Tap[0]": 1}` |
| 按原生值定位条目 | `actions["wave"]` | `actions["Tap", 0]` |
| 按全局下标定位条目 | `actions[1]` | `actions[1]` |

动作名来自文件。Live2D 表中示例只为说明组与序号，不提供 Live2D 角色。无名组第一项的键为 `"[0]"`，原生值是 `("", 0)`。Spine 中名为 `"1"` 的动作与整数下标 `1` 分别查找。

- 可用 `actions.search("tap body")` 搜索动作键和显示名。空格分隔的词须全部命中，顺序不限，忽略大小写。数字也可匹配全局下标，用 `"#12"` 只选下标 12。空查询返回全部，未命中返回空元组。结果保留原顺序与原下标，可用 `actor.play_action(item.index)` 播放。
- `actions.pairs(query="idle")`、`actions.as_dict(query="idle")` 和 `actions.to_list(query="idle")` 支持同样的筛选。界面另有翻译时，可用 `item.matches(query, alias="点击身体")` 同时匹配译名。
- `ActionCatalog` 是只读序列。可遍历、取长度、切片和判断空表。`pairs()` 返回元组，`list(actions.pairs())` 可得到列表，`dict(actions.pairs())` 可得到下标到动作值的映射。`as_dict()` 每次返回独立字典。`to_list()` 可直接交给 `json.dumps()`。
- `Action` 有 `index`、`key`、`motion`、`label`、`group`、`group_index` 和 `duration`。时长单位为秒，未知时为 `None`。挂载后的 Spine 或已打开的会话可提供运行时时长。显示名用于界面，允许重名。
- 全局下标从 0 开始。Spine 按文件中的动画顺序，Live2D 按配置中的组顺序，再按组内顺序展开。过滤和分页时保留原始 `item.index`。跨重载可保存键并重新查表。模型重新导出或组内重排后需核对键对应的内容。不要将不同模型的下标混用。
- 负数和越界下标抛出 `IndexError`，不存在的键抛出 `KeyError`，布尔值等错误类型抛出 `TypeError`。无动作时返回空表。不要假设每个模型都有待机动作。

## 直接用于播放器

```python
import flet_anim as anim


def build_player(path: str) -> anim.Live2D | anim.Spine:
    model = anim.Model.load(path)
    actions = model.actions
    actor = model.player(action=0 if actions else None, loop=True)
    if actions:
        actor.behavior.idle(actions[0])
    if len(actions) > 1:
        actor.on_tap("*", motion=actions[1])
    return actor


if __name__ == "__main__":
    player = build_player(str(anim.sample("spine")))
    assert player.actions.pairs() == anim.list_actions(player).pairs()
```

- 在 Flet 页面添加 `page.add(actor, anim.MotionPlayer(actor))`，控件会在就绪后填充选项。自定义下拉框可以用 `str(item.index)` 作选项键，在选择事件里调用 `actor.play_action(int(event.control.value))`。见[可运行的最小选择器](../../examples/minimal.py)。
- `actor.play_action(ref)` 选择并循环播放，返回解析出的 `Action`。允许传入下标、精确键、条目或原生值。`once=True` 播放一次后回到先前的循环，`loop=False` 只关闭本次选择的循环。`actor.on_tap()`、待机和随机动作规则也可接收这些引用。原有的 `set_animation()`、`play_motion()` 等后端方法保留。
- 构造时可使用 `anim.Spine(path, action=0)`、`anim.Live2D(path, action=0)` 或 `anim.Player(path, action=0)`。同一次构造只选择一种方式指定初始动作。通用工厂支持多种格式。已确认来自模型文件时，`Model.load(...).player()` 便于类型检查器识别模型接口。
- 同一模型要创建多个播放器时，先读取 `model = anim.Model.load(path)` 和 `actions = model.actions`。随后多次调用 `model.player()` 可在首次挂载前共享这份只读清单，避免重复检查二进制骨架。文件变化后用 `model = model.refresh()` 读取新快照。已有控件可调用 `actor.reload()` 重读原文件。
- 挂载前可从文件查询 `actor.actions`。从开始挂载到首帧就绪之间，请等待 `on_ready` 或 `actor.subscribe("ready", handler)` 后再读动作。模型切换后使用新播放器的表。桌面与动态 Web 共用同一套 Python 接口。

## 离屏渲染与导出

```python
import asyncio
import flet_anim as anim


async def preview() -> None:
    actor = anim.Spine(anim.sample(), width=160, height=160)
    async with actor.session() as session:
        for item in session.actions:
            frame = await session.frame(1 / 30, item.command(loop=True))
            print(item.index, item.label, frame.state.get("animation"))


if __name__ == "__main__":
    asyncio.run(preview())
```

`Action.command()` 生成会话命令。脚本导出可运行 `python -m flet_anim examples run export my.skel --index 1 --output take.webp`，需要先获取 `export`。示例见[导出脚本](../../examples/export_preview.py)。

## 只查询文件与命令行

```bash
python -m flet_anim actions ./character.model3.json
python -m flet_anim actions ./character.model3.json --search "tap body" --format dict
python -m flet_anim actions ./skeleton.json --format dict
python -m flet_anim actions ./skeleton.skel --format pairs
python -m flet_anim play ./character.model3.json --action 0
python -m flet_anim pet ./skeleton.json --action 0
pixi run --locked actions ./skeleton.json
```

`--action-key` 接受精确键。命令行输出的配对使用 JSON 数组。默认列表含显示名和原生动作值。只读路径支持 `ModelFile`、`Model`、模型控件和已打开的会话。界面中建议用 `await asyncio.to_thread(anim.list_actions, path)` 执行本地读取。原生检查需要保留 Python 的主模块保护。

Spine JSON 和 Live2D 配置列出的动作只代表声明。缺少图集、纹理、动作文件或原生依赖仍可查询 JSON。Spine 二进制读取需要匹配版本且支持结构查询的桥接库，无需 OpenGL 或图集。Cubism 2 的配置会报告不受支持。用 `anim.validate_model(path, check_runtime=True)` 检查依赖，或执行 `python -m flet_anim validate PATH --runtime --render` 进行首帧验证。只打开可信模型，渲染子进程不能隔离文件访问权限。
