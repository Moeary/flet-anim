# FletAnim

用一个 Python 库在 Flet 界面里播放 Live2D、Spine 和其他二维动画。安装包名是 `flet-anim`，统一通过 `import flet_anim as anim` 调用。当前为本机开发版本，尚未发布到 PyPI。

[API 与格式边界](docs/api.md) · [桌面安装与验证](docs/platforms.md) · [测试记录](docs/verification.md) · [同类库调研](docs/comparison.md) · [第三方说明](THIRD_PARTY.md) · [English](README.md)

![FletAnim 示例界面](docs/studio.png)

## 从源码开始

M 系列 Mac、macOS 26 及以上，请先安装 Pixi 和 Xcode Command Line Tools。Mac 默认 Pixi 环境已锁定 CMake 3.31.10。在图形桌面的终端中运行以下命令。私有仓库需要登录有访问权限的 GitHub 账号。

```bash
git clone https://github.com/Moeary/flet-anim.git
cd flet-anim
bash scripts/verify_mac.sh
pixi run --locked demo
```

给脚本传入本机模型的完整路径即可增加 Live2D 实际画面检查，例如 `bash scripts/verify_mac.sh "/path/to/character.model3.json"`。不传路径时，Live2D 检查覆盖 SDK 和帧缓冲，跳过自有模型。Linux 与 Windows 的同等步骤见[平台说明](docs/platforms.md)。

## 先看效果

在已完成环境配置的本机，进入仓库运行 `pixi run demo`。也可解压 Windows 便携包后运行 `flet_anim_studio.exe`，请保留同目录的 DLL、Python 模块和资源。桌面程序无需另装 Python。

右上角可切换 12 个内置样例。“打开动画”可载入自己的模型、项目或动画文件，旁边的图片按钮用于打开序列帧目录。Live2D 可调整参数和表情，Spine 可拖动进度、切换动作、皮肤与插槽显隐。私人模型仅用于本地测试。

## 在其他 Python 项目里使用

推荐标准 64 位 CPython 3.11–3.14。使用一个新的 venv，避免覆盖旧项目依赖的 live2d-py 0.7.0。

### 离线开发包

解压开发包后在其目录执行以下命令。安装脚本会校验文件、从本地安装依赖并准备 Flet 桌面客户端。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe install.py
.\.venv\Scripts\python.exe -m flet_anim samples
.\.venv\Scripts\python.exe -m flet_anim play --sample spine
```

### 直接安装 wheel

在仓库根目录运行。Windows 构建版包含 Spine 的四套原生库及许可文件。通用 wheel 只包含桥接源码。其他依赖从当前 pip 源安装。

```powershell
python -m pip install --find-links .\dist "flet-anim[all]==0.3.0" "flet[desktop]==1.1.4"
python -m flet_anim doctor
```

只需要部分能力时，可将 `[all]` 换成 `[live2d]`、`[spine]`、`[lottie]` 或删除方括号和内容。基础版内置动图、图集、序列帧、Aseprite 和 DragonBones 播放。Rive 需要 Flet 完整桌面客户端，Linux 使用 Ubuntu 24.04 x86-64 的 full 客户端。应用打包所用的 Flutter 端代码已随本库提供。无需另装 `flet-rive` 和 `flet-lottie`。

### 最小示例

```python
import flet as ft
import flet_anim as anim


def main(page: ft.Page):
    player = anim.Player(anim.sample("aseprite"), width=320, height=320)
    page.add(player)
    page.add(ft.Button("播放", on_click=lambda e: player.play()))
    page.add(ft.Button("暂停", on_click=lambda e: player.pause()))


if __name__ == "__main__":
    ft.run(main)
```

应用入口需保留主模块保护。用 `anim.Live2D("character.model3.json")` 或 `anim.Spine("hero.skel", atlas="hero.atlas")` 即可使用模型专属 API。自动识别可传入 `anim.Player("model0.json")`。只读取本地可信素材，原生进程隔离不提供安全沙箱。

## 开发和复现

工作区以 Pixi 0.86.0 创建。默认 Python 3.13，另有 py311、py312、py314 和 lite。最后一种环境只安装基础依赖，供检查轻量控件。依赖版本记录在 `pixi.lock`。

```powershell
pixi install --locked --all
pixi lock --check
pixi run --locked native
pixi run --locked demo
pixi run --locked lint
pixi run --locked test
pixi run --locked matrix --desktop
pixi run --locked studio-test
pixi run --locked gallery-test
pixi run --locked wheel-test
```

- 首次运行 `native` 需要 CMake 3.20+、与本机架构一致的 C++17 编译器和网络。构建工具按版本校验源码 SHA-256，只提取 spine-cpp 和许可文件。已缓存时使用 `pixi run native --offline`。
- `pixi run doctor` 检查可选依赖与运行时路径。追加 `--probe --strict` 会启动隔离渲染器，有后端失败或缺失时返回非零状态。可显式设置 `FLET_SPINE_HOME` 选择运行时根目录，目录结构为 `abi2/4.2/flet_spine.dll` 等。工作区的缓存和原生产物位于 `.native`。
- `pixi run matrix --desktop` 在四套完整环境中分别运行自动化测试与客户端画面检查。未设置自有素材时，相应测试会跳过。真实客户端需要桌面会话，Live2D 和 Spine 需要可用的 OpenGL 驱动。
- `pixi run build` 生成通用 wheel 和源码包。`pixi run native-wheel` 另生成当前平台的 wheel。`pixi run wheel-test` 在项目外新建临时 venv 做两阶段安装检查。
- `pixi run windows` 使用 Flet CLI 和 Flutter Windows 工具链构建演示程序。`pixi run offline` 生成离线安装目录，`pixi run offline-test` 验证当前版本离线安装。
- `pixi run preview` 导出 Lumi 的 WebP 循环。`pixi run verify` 只测原生后端在共享内存中的往返耗时。

设置可选本地样例时可使用以下命令。路径只在当前 PowerShell 会话中生效。

```powershell
$env:LIVE2D_MODEL = 'D:\Models\character.model3.json'
$env:SPINE_MODEL = 'D:\Models\hero.skel'
$env:SPINE_ATLAS = 'D:\Models\hero.atlas'
pixi run --locked matrix --desktop
```

每个平台的验证范围以[测试记录](docs/verification.md)及对应的 [Actions 运行](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml)为准。项目未公开发布，分发前还需确认各运行时及素材许可。
