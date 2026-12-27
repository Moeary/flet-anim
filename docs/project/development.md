# 开发说明

## 目录结构

| 路径 | 内容 |
| --- | --- |
| `src/flet_anim/` | Python 包，含 Spine 桥接源码 |
| `runtime/` | 单独打包的 Spine 运行时 |
| `examples/` | 示例程序和原创素材，由校验清单固定到某次提交 |
| `scripts/tools/` | 构建、检查和发布脚本 |
| `scripts/tests/` | pytest 测试 |
| `docs/` | `guide` 使用说明，`reference` 接口，`project` 项目资料，`images` 截图 |

`.native/`、`.pixi/`、`build/` 和 `dist/` 是本地生成的内容，不进入仓库。

## 环境与常用命令

安装 [Pixi](https://pixi.prefix.dev/) 0.86.0 或更新版本，在仓库根目录运行。

```bash
pixi install --locked
pixi run --locked native          # 编译五套 Spine 运行时
pixi run --locked test            # 单元与渲染测试
pixi run --locked lint            # 风格检查
pixi run --locked -e quality typecheck
pixi run --locked demo            # 打开 Studio
```

涉及桌面窗口的改动，另外运行 `desktop-test`、`gallery-test`、`pet-test` 和 `pet-move-test`。Mac 上的完整流程是 `bash scripts/tools/verify_mac.sh`。窗口测试期间不要切换桌面空间或进入全屏应用，否则窗口会离开屏幕并导致检查失败。

需要真实模型的测试默认跳过。设置 `LIVE2D_MODEL`、`SPINE_MODEL` 和 `SPINE_ATLAS` 指向有权使用的本地文件即可启用。不要把这些模型提交到仓库。

## 构建桌面 wheel

此步骤供打包者使用。安装已有[桌面 wheel](../guide/installation.md#安装桌面-wheel) 时不需要编译。先核对[分发与授权](distribution.md)，准备带有 Core 许可和 `RedistributableFiles.txt` 的 Cubism SDK for Native 5-r.5。可传入 ZIP、解压目录或设置 `CUBISM_SDK`。

### 生成 pip 自动选择的包

```bash
pixi run --locked -e platforms platform-wheels --sdk "/path/to/CubismSdkForNative-5-r.5.zip"
pixi run --locked -e platforms platform-check
pixi run --locked python scripts/tools/check_desktop_wheel.py --directory dist/desktop
```

在安装 Xcode 命令行工具的 Mac 上，默认构建 Windows x64、Linux x86_64 / ARM64 和 macOS Apple Silicon / Intel 共五个包。其他构建机默认生成前三个。使用可重复的 `--target win_amd64`、`--target linux_x86_64`、`--target linux_aarch64`、`--target macosx_arm64` 或 `--target macosx_x86_64` 选择子集，构建和检查命令应传相同的目标。

- `platform-wheels` 通过 CMake 调用 Apple 工具链或 Zig 0.14.1 和 Ninja。先检查原生库架构，再检查 Windows DLL 导出和运行依赖、Linux 的 auditwheel 结果或 macOS 每个 CPU 切片的系统下限。macOS 包按 Core 的最低要求向上取 pip 支持的系统版本。
- 首次构建需获取已固定的 Spine 和 Cubism Framework 源码。已有缓存可用 `--offline`。原生输出分开保存在 `.native/desktop/<目标>/`。仅修改 Python 或说明文件时可用 `--reuse` 重新打包。更改桥接源码、SDK 或工具链后应完整重建。
- `dist/desktop/` 包含各平台的 wheel、SHA-256 和中英文安装说明。构建器核对桥接源码、上游清单、二进制、许可证、示例和包内文件哈希。只提取指定的 Core 库，保留 SDK 所列文件名与哈希，不附 SDK、用户模型或示例程序。
- `platform-check` 将当前通用 wheel 与平台 wheel 放在一起，用 pip 验证 CPython 3.11 至 3.14 的选择及不兼容平台的回退。加 `--stage dist/platforms` 可将通过检查的平台 wheel 单独复制到一个新目录，不上传。也可加 `--bundle dist/FletAnim-Desktop-0.9.0.zip` 生成一份便于移动的 ZIP。ZIP 旁另存一份下载前说明和 SHA-256。请使用新文件名，解压后在该目录运行 `python -m pip install --find-links=. flet-anim`。压缩包不含 Python 依赖或 Flet 客户端。
- 安装测试应在各目标系统运行。它准备临时依赖目录，按项目名安装，核对已装 wheel 标签、五套 Spine 动作切换、Live2D 初始化、缺失文件后的处理、同版本替换和卸载。加 `--window` 会将窗口测试程序也放到临时目录，使用普通用户项目的客户端默认值，检查桌面播放、重新挂载和加载恢复。可设置 `LIVE2D_MODEL`、`SPINE_MODEL` 检查真实模型首帧。

### 仅用本机编译器

```bash
pixi run --locked native
pixi run --locked python -m flet_anim build-live2d --sdk "/path/to/CubismSdkForNative-5-r.5.zip"
pixi run --locked desktop-install-test
```

`desktop-install-test` 先运行 `desktop-wheel`。本机 Linux 编译器生成的 `linux_*` 包只供本地使用。与 manylinux 包同目录时，安装测试会按 pip 的优先级选择。请用 `platform-wheels` 和 `platform-check` 准备发行包。

## 修改示例

通用安装包只记录示例的提交号和校验值。改动 `examples/` 后分两次提交。

```bash
git commit examples -m "Update examples"
pixi run --locked pin-examples
git commit src/flet_anim/_examples.json -m "Pin examples"
```

固定的提交必须留在公开历史中，合并时不要使用 squash 或 rebase。
