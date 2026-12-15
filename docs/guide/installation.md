# 把 FletAnim 0.8 放进其他 Python 项目

第一次使用请先看[使用指南](getting-started.md)。0.8.0 尚未发布到 PyPI，可用 `python -m pip install "flet-anim @ git+https://github.com/Moeary/flet-anim"` 从 GitHub 安装。以下命令针对本地源码和构建产物。建议使用标准 64 位 CPython 3.11 至 3.14，为应用建独立环境。使用 `python -m pip` 确保安装、诊断和运行指向同一解释器。

浏览器应用按[网页指南](web.md)选择动态服务器或静态 Pyodide。动态网页安装 `flet[web]==1.1.4`，无需桌面客户端，原生模型仍需要服务器上的图形上下文和对应运行时。

要用独立窗口，见[桌宠示例](pets.md)。Windows 原生窗口使用系统 API，其他桌面平台安装 `flet[desktop]==1.1.4`。主界面本身使用 Flet 桌面客户端。

## 从 Windows 离线包开始

解压 `FletAnim-Offline-0.8.0-win-x64.zip` 后，进入包含 `install.py` 的目录。在已安装标准 64 位 CPython 3.11 至 3.14 的 Windows 上执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -I install.py
.\.venv\Scripts\python.exe -I -m flet_anim doctor --backend spine --strict
```

离线开发包仅提供库、依赖和 Flet 客户端。若需要演示，在 `install.py` 旁放置独立的 `FletAnim-Examples-0.8.0.zip`，再运行以下命令。使用自己的模型无需示例 ZIP。

```powershell
.\.venv\Scripts\python.exe -I -m flet_anim examples fetch companion --source .\FletAnim-Examples-0.8.0.zip
.\.venv\Scripts\python.exe -I -m flet_anim examples run companion
```

完整控制台的组件名是 `studio`。Web 运行环境和构建工具另行安装。见[按需示例](examples.md)和[网页适配](web.md)。

## 先选安装方式

| 需要的能力 | 安装什么 | 额外准备 |
| --- | --- | --- |
| GIF、APNG、WebP、序列、图集、Aseprite、DragonBones | 主包 | 离屏渲染与 Windows 原生桌宠只需主包。Flet 主窗口另装桌面客户端 |
| Lottie、TGS、dotLottie | 主包的 `[lottie]` | 当前平台可用的 rlottie-python |
| Rive | 主包的 `[rive]` | 完整桌面客户端。打包时 Flutter 文件由官方 flet-rive 提供 |
| Spine | 主包的 `[spine]` | 本地编译一个或多个版本，或安装对应平台的独立运行时 wheel |
| Live2D | 主包的 `[live2d]` | 自备官方 Cubism SDK for Native，本地编译一次桥接库 |
| 所有 Python 依赖 | 主包的 `[all]` | 同样需要准备 Spine 和 Live2D 的桥接库 |

主包只生成 `flet_anim-0.8.0-py3-none-any.whl`，Spine 动态库由 `flet_anim_spine_runtime-0.8.0-py3-none-<平台>.whl` 单独提供。两者都通过 `import flet_anim as anim` 使用。单独安装运行时不会安装播放器。pip 的 [extras](https://packaging.python.org/en/latest/specifications/dependency-specifiers/) 只追加依赖，无法控制同名项目的 [wheel 平台匹配](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/)，所以两个 wheel 使用不同的发行名称和互不重叠的文件目录。

### 从本地源码安装

在项目根目录执行。用户应用可在其他目录运行，不必修改 `sys.path`。

```bash
python -m pip install . "flet[desktop]==1.1.4"
python -m flet_anim doctor --backend gif --strict
python -m flet_anim examples fetch gif --source .
python -m flet_anim play --sample gif
```

只要模型后端时可用 `python -m pip install ".[spine,live2d]" "flet[desktop]==1.1.4"`。从源码开发控件时可加 `-e`。Rive 的官方包 1.1.4 精确依赖 Flet 1.1.4，`[rive]` 和 `[all]` 继承这个限制。已有其他 Flet 版本且不希望改动的应用请按需使用单项 extra，并先在隔离环境检查依赖求解。

### 从本地 wheel 安装

用 `pixi run --locked build` 生成主包和源码包。准备五套运行时后执行 `pixi run --locked native-wheel` 会额外生成本机运行时 wheel。以下示例在 Windows x64 上运行。在其他系统上将第二个文件换成同一台机器上生成的实际文件名。

```powershell
python -m pip install "./dist/flet_anim-0.8.0-py3-none-any.whl[all]" "./dist/flet_anim_spine_runtime-0.8.0-py3-none-win_amd64.whl" "flet[desktop]==1.1.4"
python -m pip check
python -m flet_anim doctor --backend spine --backend live2d --strict
```

只有主包时，先安装 `[spine]`，随后用 `python -m flet_anim build-spine 4.2` 构建示例所需的运行时，或用 `all` 构建五个版本。首轮构建需要网络、CMake 3.20+ 和 C++17 编译器。Linux 使用本机平台标签，无 manylinux 承诺。Spine 运行时定位依次使用明确设置的 `FLET_SPINE_HOME`、单独安装的运行时、当前 Pixi 项目或 venv 的本地构建目录。运行时不提供时，加载控件不会自动从网络安装。

本地 Ubuntu 或 Debian x86_64 测试时，可把 Windows 命令中的第二个包换成 `flet_anim_spine_runtime-0.8.0-py3-none-linux_x86_64.whl`。当前文件在 Debian 12 上构建，四个 ELF 库均引用 `GLIBC_2.29` 和 `GLIBCXX_3.4.29`。这两个符号版本不能代替完整的系统兼容测试。系统较旧、使用其他 CPU 或需要其他 C++ 运行库时，优先在目标机器构建。

### 编译 Live2D 桥接库

Live2D 是需要单独启用的扩展。两份协议由 Live2D 直接与使用者订立，FletAnim 不能代为接受。在你本人同意之前，本库不会下载、编译或加载任何 Live2D 文件。三个桌面系统的步骤相同，编译需要 CMake 3.20+ 和 C++17 编译器，macOS 上是 Xcode Command Line Tools。使用其他项目的 venv 时，在那个 venv 中运行。

```bash
python -m flet_anim build-live2d --sdk "/path/to/CubismSdkForNative-5-r.5.zip"
python -m flet_anim doctor --backend live2d --strict
python -m flet_anim inspect "/path/to/character.model3.json"
```

先用浏览器从官网下载 [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 或更新版本。命令会显示两份协议的链接，输入 `agree` 表示接受，之后用这份 SDK 编译。省略 `--sdk` 时会尝试从官网自动下载，但官网可能拒绝自动下载（HTTP 403），届时请按提示改用浏览器。

桌面应用也可以在窗口中完成同样的步骤，SDK 的位置用 `sdk=` 传入。弹窗列出协议，勾选并点击接受后才会继续。用户拒绝或安装失败时返回 `False`，已经就绪时直接返回 `True`。

```python
import flet as ft
import flet_anim as anim


async def main(page: ft.Page):
    if await anim.setup_live2d(page, language="zh"):
        page.add(anim.Live2D("character.model3.json", width=400, height=600))
```

接受记录按系统用户保存，每个用户只问一次，协议链接更新后会重新询问。记录不在运行时目录中，把应用拷给别人不会带走你的同意。`FLET_ANIM_CONFIG_DIR` 可以改变保存位置，`anim.live2d.license.revoke()` 撤回同意。没有终端的环境可传入 `--accept-license`，只应由接受协议的本人使用。网站访客不能替服务器接受，请由服务器管理者运行 `build-live2d`。

`--sdk` 接受压缩包、解压后的目录或其中的 `Core` 目录，也可以写进环境变量 `CUBISM_SDK`。命令只从压缩包取出头文件、当前系统的 Core 动态库和许可文本，再下载固定版本的官方 [Cubism Native Framework](https://github.com/Live2D/CubismNativeFramework) 并核对 SHA-256。加 `--offline` 可只用已下载的缓存。

产物写入当前环境，用 `FLET_ANIM_LIVE2D_HOME` 可以改到别处。两个文件缺一不可，桥接库是 `flet_cubism`，Core 是官方动态库的副本。要换用另一份 Core，设置 `FLET_ANIM_CUBISM_CORE` 或传入 `anim.Live2D(path, core=...)`。分发应用前请看[分发与授权](../project/distribution.md#live2d)。

### 离线开发包

Windows 本地产物解压后保留目录结构，在干净 venv 中运行 `python install.py`。安装器校验文件，使用本地 wheel 和 Flet 客户端归档。该目录包含第三方二进制，外发前请核对[分发检查](../project/distribution.md)。

## 在本地核对 PyPI 候选包

在完整源码目录执行 `pixi run --locked -e quality pypi-check`。该任务构建并核对通用 wheel 和源码包，验证文件清单、RECORD 哈希、基础依赖、版本与介绍页，运行异常样本测试和 `twine check --strict`。通过后，`dist/pypi/0.8.0/` 中只有这两个文件。不会连接包索引发布或读取发布凭据。

可用另一个干净环境实际安装候选包。

```bash
python -m pip install ./dist/pypi/0.8.0/flet_anim-0.8.0-py3-none-any.whl
python -m pip check
python -m flet_anim doctor --backend gif --strict
```

`dist/` 根目录还可能保存原生运行时、旧版本和应用归档。需要演示程序请另取[示例 ZIP](examples.md)。`pixi run --locked -e quality release-check` 额外检查本机运行时、Rive 共装和文档示例，需先构建本机运行时。正式发布的步骤见[发布流程](../project/releasing.md)。

## 从 0.7 升级

Live2D 不再依赖 live2d-py，改用本库自己的桥接库。升级后按[上文](#编译-live2d-桥接库)编译一次，原来的 `live2d-py` 可以卸载。播放接口不变，`FLET_ANIM_LIVE2D_STOCK` 已取消。Cubism 2 的 `.moc` 模型不再支持，请重新导出。

先在新环境中安装并检查应用。公开导入仍为 `import flet_anim as anim`。应用持有自己的文件时，可以直接传入路径。以前调用 `anim.sample()`、`--sample` 或保存了示例名称的桌宠布局，需要用 `examples fetch 组件名` 或从对应版本的示例目录或 ZIP 获取相关组件。使用 Pixi 开发环境时，源码中的 `examples/` 已可用。普通 wheel 安装、`pip install .` 以及 `[all]` 均不附带示例。详见[按需获取与离线使用](examples.md)。

调用 `python -m flet_anim actions PATH --format dict` 或 `anim.list_actions(path)` 可查看[动作表](actions.md)。原有的按名称播放仍然可用。安装或卸载主包不会修改独立的示例缓存。每个发行版本用单独的缓存子目录。

## 从 0.4 升级

`flet-anim` 与 `flet-anim-spine-runtime` 请一起升级到 0.8.0，或使用 `python -m flet_anim build-spine all` 更新本机桥接库。旧 ABI 2 运行时仍可播放，新增的二进制骨架读取和实时查询需要扩展接口。运行 `python -m flet_anim doctor --backend spine --strict`，查看 `structure_queries`。自定义 `FLET_SPINE_HOME` 时请在同一路径下编译。无需运行时即可查看 Spine JSON 和 Cubism 显示信息文件。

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
