# FletAnim 示例

使用与示例版本相同的 `flet-anim` 和 `flet[desktop]==1.1.4`。在本目录中运行以下命令。只打开可信的本地模型。示例不包含 Live2D 角色、商业模型或 SDK。

| 命令 | 用途 |
| --- | --- |
| `python minimal.py ./my.model3.json` | 最小的动作枚举、下拉菜单和播放示例，换成 Spine 文件也可以 |
| `python actions.py ./my.skel --atlas ./my.atlas` | 搜索动作，按原始下标循环或播放一次，复制调用代码或完整的 Python 列表、字典、JSON 清单 |
| `python companion.py ./my.model3.json` | 保留预览并打开独立透明窗口，按模型实际动作配置互动 |
| `python studio.py ./my.model3.json` | 实时参数、结构检查、镜像预览、保存当前帧和导出片段。省略路径可打开示例 |
| `python pet.py ./models` | 从目录选择模型并打开桌宠面板 |
| `python export_preview.py ./my.model3.json --index 1 --start 0.5 --seconds 1 --speed 0.5 --fps 25 --size 320 480 --output take.webp` | 从指定动作的第 0.5 秒开始，截取 1 秒，按半速导出 |
| `python web.py` | 动态网页，需要安装 `flet[web]==1.1.4` |

Studio 的播放按钮旁有上一帧、下一帧按钮。Live2D 优先采用动作文件的帧率。点击下载按钮会保留打开弹窗时的画面与播放位置。选择 PNG 可以保存单帧，并按需裁去透明边距。选择 WebP、GIF 或 APNG 可以设定输出尺寸、起止时间和帧率。点“从播放头开始”或“到播放头结束”可快速截取区间。动画导出沿用当前倍速，点击进度环旁的关闭按钮可以取消。Rive 由客户端绘制，Studio 暂不提供此入口。

选择 PNG 后，预览会随“裁去透明边距”更新。棋盘格标出了实际图像范围。动画可以点“首帧”按输出尺寸渲染起始画面，再切换到“试播”。放大后可以拖动检查边缘，点右上角的适应窗口按钮复位。预览中的缩放与拖动不改变导出构图。

“试播”会按当前倍速循环播放选区的前 4 秒，短片则完整播放。它最多采样 60 帧，根据帧数调整预览尺寸。点“返回调整”可修改刚才的设置，或直接“选择位置…”按原尺寸导出完整选区。试播的临时文件会自动清理。

`actions.py` 在未安装图形后端时也能查看 JSON 中的动作。Spine 二进制清单需要匹配的桥接库。Live2D 使用配置 JSON，动作序号在各自的组内从 0 开始。查看文件的全局下标和键可以运行 `python -m flet_anim actions ./my.model3.json`。

从发行包选择性获取的目录只包含所选示例及其依赖。单独获取最小示例只需 `python -m flet_anim examples fetch minimal`。静态网页源文件 `static_web.py` 属于构建模板，需要在项目源码中使用 `pixi run --locked web-build`。
