# FletAnim 示例

使用与示例版本相同的 `flet-anim` 和 `flet[desktop]==1.1.4`。在本目录中运行以下命令。只打开可信的本地模型。示例不包含 Live2D 角色、商业模型或 SDK。

| 命令 | 用途 |
| --- | --- |
| `python minimal.py ./my.model3.json` | 最小的动作枚举、下拉菜单和播放示例，换成 Spine 文件也可以 |
| `python actions.py ./my.skel --atlas ./my.atlas` | 搜索动作，按原始下标循环或播放一次，复制调用代码或完整的 Python 列表、字典、JSON 清单 |
| `python companion.py ./my.model3.json` | 保留预览并打开独立透明窗口，按模型实际动作配置互动 |
| `python studio.py` | 全部示例、结构检查、窗口控制与布局 |
| `python pet.py ./models` | 从目录选择模型并打开桌宠面板 |
| `python export_preview.py ./my.json --index 1 --output take.webp` | 在独立渲染会话里导出指定动作 |
| `python web.py` | 动态网页，需要安装 `flet[web]==1.1.4` |

`actions.py` 在未安装图形后端时也能查看 JSON 中的动作。Spine 二进制清单需要匹配的桥接库。Live2D 使用配置 JSON，动作序号在各自的组内从 0 开始。查看文件的全局下标和键可以运行 `python -m flet_anim actions ./my.model3.json`。

从发行包选择性获取的目录只包含所选示例及其依赖。单独获取最小示例只需 `python -m flet_anim examples fetch minimal`。静态网页源文件 `static_web.py` 属于构建模板，需要在项目源码中使用 `pixi run --locked web-build`。
