# 把 FletAnim 0.9 放进其他 Python 项目

第一次使用请先看[使用指南](getting-started.md)。建议为应用建立独立的 64 位 CPython 3.11 至 3.14 环境。以下命令用 `python -m pip` 确保安装、诊断和运行使用同一解释器。

## 安装桌面 wheel

拿到适配系统和 CPU 的桌面 wheel 后，一条安装命令即可播放 Spine 3.8、4.0、4.1、4.2、4.3 和 Live2D Cubism 3 至 5。pip 会安装 `flet[desktop]==1.1.4`、NumPy、PyOpenGL、rlottie-python 和官方 flet-rive 扩展，Windows 和 Linux 还会安装 GLFW。无需 SDK、CMake 或 C++ 编译器。首次打开窗口时 Flet 可能联网下载客户端。

**用户和开发者下载、安装或使用含相应运行时的桌面包，即表示接受适用的第三方协议。** 请先阅读[Cubism Core](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_cn.html)、[Cubism Framework](https://www.live2d.com/eula/live2d-open-software-license-agreement_cn.html)、[Spine Runtimes](https://esotericsoftware.com/spine-runtimes-license) 和 [Spine Editor 第 2 条](https://esotericsoftware.com/spine-editor-license)。如不同意，请勿获取或使用相应组件。开发者仍须自行取得所需的编辑器许可和发布许可。

从 0.9.0 开始，直接从 PyPI 安装即可。pip 按 Python 解释器支持的系统和架构选包，用户无需挑选 DLL 或单独安装运行时。

```bash
python -m pip install flet-anim
python -m flet_anim play --sample spine
```

本地试用时把多个平台的 wheel 放在同一目录，换用下列安装命令。把 `./dist/desktop` 改成实际目录即可，Windows PowerShell、macOS 和 Linux 都可使用。

```bash
python -m pip install --find-links=./dist/desktop flet-anim
python -m flet_anim play --sample spine
```

想把角色直接放到桌面上，可运行 `python -m flet_anim play --desktop --sample spine --tap-action 1`。Lumi 会在屏幕右下角实时播放。右键关闭，更多用法见[桌面播放](pets.md#直接在桌面播放)。

已安装同版本通用包时需换用新环境，或加 `--force-reinstall`。如果索引另有更高版本且要试用本地指定版本，可把包名写为 `"flet-anim==0.9.0"`。也可以把 `PIP_FIND_LINKS` 设为 wheel 目录，再执行 `python -m pip install flet-anim`。这些方式仍由 pip 处理 Python 依赖。普通 `pip install .` 使用源码构建通用包。

| Python 解释器 | 预构建 wheel 的平台标签 |
| --- | --- |
| Windows x64 | `win_amd64` |
| Linux x86_64 / ARM64，glibc 2.28+ | `manylinux_2_28_x86_64` / `manylinux_2_28_aarch64` |
| macOS 26+，Apple Silicon / Intel | `macosx_26_0_arm64` / `macosx_26_0_x86_64` |

Linux 桌面客户端有额外的[系统要求](platforms.md#linux)。ARM64 上使用 SDK 清单列出的实验性 Linux Core。Windows 原生 ARM64 Python、32 位 Python、musl 和旧版 glibc 没有匹配的集成运行时。索引提供同版本通用包时，pip 可以回退到通用包，功能依赖平台上的可用组件。打包者参阅[构建桌面 wheel](../project/development.md#构建桌面-wheel)。

随包自带全部 12 种示例素材，运行 `python -m flet_anim samples` 可列出路径。Rive 播放需要完整的 Flet 客户端。也可以直接传入自己的 `.model3.json`、Spine `.json` 或 `.skel`。命令行、`anim.Model.load(path).player()` 和 `anim.Live2D(path)` 都会找到随包的库。无需调用安装函数。用下面的命令核对来源和首帧。

```bash
python -m flet_anim licenses
python -m flet_anim doctor --backend live2d --backend spine --strict
python -m flet_anim validate ./character.model3.json --runtime --render
```

执行 `doctor` 后，`desktop_wheel` 为 `true` 表示检测到集成的桌面包。`wheel_tag` 显示实际安装标签，例如 `py3-none-win_amd64`。源码环境中该值可能为空。`spine` 和 `live2d` 列出所用路径，`bundled_samples` 列出随包素材。

桌面 wheel 默认优先使用包内的完整运行时，不会把残缺的 Cubism 安装与另一处的 Core 拼在一起。设置 `FLET_SPINE_HOME` 或 `FLET_ANIM_LIVE2D_HOME` 可明确切换到自己的运行时目录，即使该目录缺少文件也不会回退到包内版本。若桌面包内文件残缺或架构不匹配，请重新安装匹配的桌面 wheel。此时调用 `setup_live2d()` 会报告错误，不会下载 SDK。若只想替换 Core，使用 `FLET_ANIM_CUBISM_CORE` 或传入 `core=`。

## 壁纸模式

桌面 wheel 可直接运行 `flet-anim play --wallpaper --sample spine`。本版本的通用包在 macOS 上需另选 `wallpaper` extra。Linux 需系统 GTK 3 与 Cairo，Wayland 还需要 gtk-layer-shell 和支持该协议的合成器。详见[运行条件](wallpaper.md)。Android 单独安装[动态壁纸 APK](../../android/wallpaper/README.md)。

## 从 PyPI 安装

桌面应用可一次安装主包和已验证的 Flet 桌面客户端。

```bash
python -m pip install flet-anim "flet[desktop]==1.1.4"
python -m pip check
python -m flet_anim doctor --backend gif --strict
```

只做轻量格式的离屏渲染时，在新环境运行 `python -m pip install --no-binary=flet-anim flet-anim` 即可从源码包安装通用版。导入名为 `flet_anim`。若包索引尚无所需版本，可[从 GitHub 或本地源码安装](#从-github-或本地源码安装)。

浏览器应用按[网页指南](web.md)选择动态服务器或静态 Pyodide。动态网页安装 `flet[web]==1.1.4`，无需桌面客户端，原生模型仍需要服务器上的图形上下文和对应运行时。

要用独立窗口，见[桌宠示例](pets.md)。Windows 原生窗口使用系统 API，其他桌面平台安装 `flet[desktop]==1.1.4`。主界面本身使用 Flet 桌面客户端。

## 给通用包按格式添加依赖

| 需要的能力 | 安装什么 | 额外准备 |
| --- | --- | --- |
| GIF、APNG、WebP、序列、图集、Aseprite、DragonBones | 主包 | 离屏渲染与 Windows 原生桌宠只需主包。Flet 主窗口另装桌面客户端 |
| Lottie、TGS、dotLottie | 主包的 `[lottie]` | 当前平台可用的 rlottie-python |
| Rive | 主包的 `[rive]` | 完整桌面客户端。打包时 Flutter 文件由官方 flet-rive 提供 |
| Spine | 主包的 `[spine]` | 本地编译一个或多个版本，或安装对应平台的独立运行时 wheel |
| Live2D | 主包的 `[live2d]` | 自备官方 Cubism SDK for Native，本地编译一次桥接库 |
| 所有 Python 依赖 | 主包的 `[all]` | 同样需要准备 Spine 和 Live2D 的桥接库 |

可在已安装基础包的环境里继续运行 `python -m pip install "flet-anim[lottie]"` 或 `python -m pip install "flet-anim[spine,live2d]"`。`[rive]` 和 `[all]` 会安装官方 `flet-rive==1.1.4`，它要求 `flet==1.1.4`。已有应用若使用其他 Flet 版本，请按需选择单项依赖。

使用通用包时，`[all]` 不包含桌面客户端、示例、原生运行时或第三方 SDK。示例可通过 `python -m flet_anim examples fetch gif` 等命令[按需获取](examples.md)。

### 编译 Spine 运行时

以 Spine 4.2 为例。在同一个虚拟环境中安装 Python 依赖、编译桥接库并检查图形环境。首轮构建需要网络、CMake 3.20+ 和 C++17 编译器。

```bash
python -m pip install "flet-anim[spine]"
python -m flet_anim build-spine 4.2
python -m flet_anim doctor --backend spine --family 4.2 --strict
```

可将两处 `4.2` 一起换成 `3.8`、`4.0`、`4.1` 或 `4.3`。需要全部五个版本时用 `python -m flet_anim build-spine all`。已持有匹配的[本地运行时 wheel](#从本地-wheel-安装)时可跳过编译。加载控件不会自动下载运行时。

### 编译 Live2D 桥接库

以下步骤适用于缺少预编译运行时的通用包。请先阅读[第三方协议和发布要求](../project/distribution.md#live2d)。下载、安装或使用相应的 Live2D 组件即表示接受适用协议。编译需要 CMake 3.20+ 和 C++17 编译器，macOS 可使用 Xcode Command Line Tools。请在应用所在环境中运行。

```bash
python -m pip install "flet-anim[live2d]"
python -m flet_anim build-live2d --sdk "/path/to/CubismSdkForNative-5-r.5.zip"
python -m flet_anim doctor --backend live2d --strict
python -m flet_anim inspect "/path/to/character.model3.json"
```

先用浏览器下载官方 [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 或更新版本。构建命令会先把协议链接写到标准错误，然后直接编译，不会读取终端输入。省略 `--sdk` 时会尝试从官网下载，若遇到 HTTP 403，请使用浏览器下载并指定路径。

桌面应用可按需调用 `setup_live2d()`。运行时已就绪就直接返回 `True`。缺少运行时时会显示进度并启动构建，可能下载 SDK 和 Framework。可以用 `sdk=` 指定本机 SDK。构建失败时显示错误，关闭后返回 `False`。请只在应用确实需要安装时调用。

```python
import flet as ft
import flet_anim as anim


async def main(page: ft.Page):
    if await anim.setup_live2d(page, language="zh"):
        page.add(anim.Live2D("character.model3.json", width=400, height=600))
```

0.9.0 的安装、检测及播放均不需要同意记录，也不会自动写入记录。旧脚本可保留 `--accept-license`，它不再产生文件。旧版本显式保存的记录仍可通过 `anim.live2d.license.revoke()` 删除，删除不会禁用播放。网站请由服务端准备运行时，浏览器访客不能触发构建。0.8.0 通用包使用旧的首次确认流程。

`--sdk` 接受压缩包、解压后的目录或其中的 `Core` 目录，也可以写进环境变量 `CUBISM_SDK`。命令只从压缩包取出头文件、当前系统的 Core 动态库、许可文本和再分发清单，再下载固定版本的官方 [Cubism Native Framework](https://github.com/Live2D/CubismNativeFramework) 并核对 SHA-256。加 `--offline` 可只用已下载的缓存。

产物写入当前环境，用 `FLET_ANIM_LIVE2D_HOME` 可以改到别处。两个文件缺一不可，桥接库是 `flet_cubism`，Core 是官方动态库的副本。要换用另一份 Core，设置 `FLET_ANIM_CUBISM_CORE` 或传入 `anim.Live2D(path, core=...)`。分发应用前请看[分发与授权](../project/distribution.md#live2d)。

## 从 GitHub 或本地源码安装

在已安装 Git 的环境里可直接安装仓库的默认分支。需要可复现的结果时，在仓库 URL 末尾追加 `@` 和已核对的提交号。

```bash
python -m pip install "flet-anim @ git+https://github.com/Moeary/flet-anim" "flet[desktop]==1.1.4"
```

已检出源码时，在项目根目录执行以下命令。使用自己的素材时可以跳过最后两条。

```bash
python -m pip install . "flet[desktop]==1.1.4"
python -m flet_anim doctor --backend gif --strict
python -m flet_anim examples fetch gif --source .
python -m flet_anim play --sample gif
```

需要可选依赖时，将 `.` 改为 `".[spine,live2d]"` 等。直接从 GitHub 安装时使用 `"flet-anim[spine,live2d] @ git+https://github.com/Moeary/flet-anim"`。开发控件时可用 `-e` 安装本地源码。

## 从本地 wheel 安装

用 `pixi run --locked build` 生成主包和源码包。构建五套 Spine 运行时后，执行 `pixi run --locked native-wheel` 还会生成适用于本机的运行时 wheel。它需要与主包一起安装。以下示例使用 Windows x64 文件，其他平台请换成对应的本地文件名。

```powershell
python -m pip install "./dist/flet_anim-0.9.0-py3-none-any.whl[spine]" "./dist/flet_anim_spine_runtime-0.9.0-py3-none-win_amd64.whl" "flet[desktop]==1.1.4"
python -m pip check
python -m flet_anim doctor --backend spine --strict
```

设置 `FLET_SPINE_HOME` 后，播放器只在指定目录查找 Spine 运行时。没有设置且使用通用包时，优先使用独立运行时 wheel，再查找当前 Pixi 项目或虚拟环境中的本地构建。若独立 wheel 为 0.4 系列，本地重建的同版本桥接库优先。

Linux x86_64 对应的文件名为 `flet_anim_spine_runtime-0.9.0-py3-none-linux_x86_64.whl`。Linux 本地 wheel 不保证 manylinux 兼容性。早期在 Debian 12 上检查的四个 ELF 库引用了 `GLIBC_2.29` 和 `GLIBCXX_3.4.29`，这组数据未覆盖后来新增的 4.3。建议在目标系统构建并验证。

## 使用 Windows 本地离线包

Windows 离线包由开发者在本地构建，PyPI 和 GitHub Release 均不提供。安装器会校验文件，使用本地 wheel 和 Flet 客户端归档。外发前请核对[分发说明](../project/distribution.md)。

解压 `FletAnim-Offline-0.9.0-win-x64.zip` 后，进入包含 `install.py` 的目录。在已安装标准 64 位 CPython 3.11 至 3.14 的 Windows 上执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -I install.py
.\.venv\Scripts\python.exe -I -m flet_anim doctor --backend spine --strict
```

若需要演示，在 `install.py` 旁放置独立的 `FletAnim-Examples-0.9.0.zip`，再运行以下命令。使用自己的模型无需示例 ZIP。

```powershell
.\.venv\Scripts\python.exe -I -m flet_anim examples fetch companion --source .\FletAnim-Examples-0.9.0.zip
.\.venv\Scripts\python.exe -I -m flet_anim examples run companion
```

完整控制台的组件名是 `studio`。Web 运行环境和构建工具另行安装。见[按需示例](examples.md)和[网页适配](web.md)。

## 在本地核对 PyPI 候选包

在完整源码目录执行 `pixi run --locked -e quality pypi-check`。该任务构建并核对通用 wheel 和源码包，验证文件清单、RECORD 哈希、基础依赖、版本与介绍页，运行异常样本测试和 `twine check --strict`。通过后，`dist/pypi/0.9.0/` 中只有这两个文件。不会连接包索引发布或读取发布凭据。

可用另一个干净环境实际安装候选包。

```bash
python -m pip install ./dist/pypi/0.9.0/flet_anim-0.9.0-py3-none-any.whl
python -m pip check
python -m flet_anim doctor --backend gif --strict
```

`dist/` 根目录还可能保存原生运行时、旧版本和应用归档。需要演示程序请另取[示例 ZIP](examples.md)。`pixi run --locked -e quality release-check` 额外检查本机运行时、Rive 共装和文档示例，需先构建本机运行时。正式发布的步骤见[发布流程](../project/releasing.md)。

## 从 0.8 升级

在支持的桌面平台运行 `python -m pip install --upgrade flet-anim`，用 `python -m flet_anim doctor --strict` 检查 `desktop_wheel` 和 `wheel_tag`。有自定义运行时目录时，先确认诊断列出的库路径。桌面包内置 Lumi 等 12 组示例素材，Studio 的脚本可用 `python -m flet_anim examples fetch studio` 单独获取。升级前请阅读[第三方条款](../../THIRD_PARTY.md)。

## 从 0.7 升级

Live2D 不再依赖 live2d-py，改用本库自己的桥接库。升级到通用包后按[上文](#编译-live2d-桥接库)编译一次，原来的 `live2d-py` 可以卸载。播放接口不变，`FLET_ANIM_LIVE2D_STOCK` 已取消。Cubism 2 的 `.moc` 模型不再支持，请重新导出。

先在新环境中安装并检查应用。公开导入仍为 `import flet_anim as anim`。应用持有自己的文件时，可以直接传入路径。升级到通用包后，调用 `anim.sample()`、`--sample` 或保存了示例名称的桌宠布局，需要用 `examples fetch 组件名` 或从对应版本的示例目录或 ZIP 获取相关组件。使用 Pixi 开发环境时，源码中的 `examples/` 已可用。通用 wheel 安装、`pip install .` 以及 `[all]` 均不附带示例。详见[按需获取与离线使用](examples.md)。

调用 `python -m flet_anim actions PATH --format dict` 或 `anim.list_actions(path)` 可查看[动作表](actions.md)。原有的按名称播放仍然可用。安装或卸载主包不会修改独立的示例缓存。每个发行版本用单独的缓存子目录。

## 从 0.4 升级

`flet-anim` 与 `flet-anim-spine-runtime` 请一起升级到 0.9.0，或使用 `python -m flet_anim build-spine all` 更新本机桥接库。旧 ABI 2 运行时仍可播放，新增的二进制骨架读取和实时查询需要扩展接口。运行 `python -m flet_anim doctor --backend spine --strict`，查看 `structure_queries`。自定义 `FLET_SPINE_HOME` 时请在同一路径下编译。无需运行时即可查看 Spine JSON 和 Cubism 显示信息文件。

## 0.3.0 迁移

0.3.0 同时在主包中写入 Rive 的 Flutter 文件，旧版安装记录会和官方扩展重叠。pip 移除旧版时可能删除另一发行包拥有的 4 个文件。此时 `pip check` 可能仍然通过。0.4 不再写入该目录。以下是一条适合已有项目的迁移路径。

1. 记录原环境版本，在副本或新 venv 先验证。仅需轻量控件时，从当前源码运行 `python -m pip install --upgrade .`。
2. 需要官方 Rive 构建时，安装 `python -m pip install --upgrade ".[rive]"` 或按需选择 `[all]`。完成旧版替换后，运行 `python -m flet_anim doctor --backend rive --strict`。
3. 若报告 `rive_extension_damaged`，使用下面的命令修复官方包。先检查报告中的目标版本，当前支持 1.1.4。修复后再次运行检查。
4. 原先使用合并版原生 wheel 的项目，需要单独安装匹配的 Spine 运行时或执行本地构建。手动编译的 ABI 2 缓存可以继续验证使用。

```bash
python -m pip install --no-deps --force-reinstall "flet-rive==1.1.4"
python -m pip check
python -m flet_anim doctor --backend rive --strict
```

卸载 `flet-anim-spine-runtime` 会移除它自己安装的动态库，用户另行构建的缓存仍然保留。卸载主包不再移除官方 Rive 的 Flutter 文件。完整预编译客户端若已内置 Rive，可继续使用本库的 Python 控件。新建 Flutter 应用时仍要显式安装官方扩展。

## 脚本化诊断

- `anim.available("spine", family="4.2")` 是快速的静态判断。`anim.check_backend("live2d")` 返回安装状态、原因码和修复建议。静态判断不会启动 SDK 或创建图形上下文。
- `await anim.probe("live2d", "spine")` 执行实际探测，使用方法与 `session()` 一样需要主模块保护。各后端独立报告，单项失败不影响其他结果。
- `python -m flet_anim doctor` 提供包、路径和静态检查。`--probe` 启用后端探测，`--strict` 同时把任一选中项的失败映射为非零退出码。可重复传入 `--backend`。用 `--family 3.8` 等检查单个 Spine 桥接库。未指定版本时使用 4.2。
- 标准输出为一个 UTF-8 兼容的 JSON 文档。请单独捕获 stderr，勿使用 `2>&1` 合并 SDK 日志。保存完整报告时注意其中的本机路径。
- `rendered` 表示两帧可见且有像素变化。`initialized` 表示 Live2D SDK 连同 GL 帧缓冲已验证，不说明真实模型能用。`installed` 对 Rive 表示已检查官方 Flutter 文件。如设置了 `FLET_VIEW_PATH`，还会检查可识别的客户端快照，结果见 `client_has_extension`。实际画面需要另做桌面画廊验证。
- `missing`、`broken`、`incompatible` 和 `error` 代表缺失、安装损坏、已知不兼容和运行时失败。优先检查 `code`、`message`、`hint`。建议命令供人工核对，程序不会自动修改环境。

```python
import json
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "-m", "flet_anim", "doctor", "--strict", "--backend", "gif"],
    capture_output=True,
    timeout=60,
)
report = json.loads(result.stdout)
print(report["probes"]["gif"]["status"])
result.check_returncode()
```
