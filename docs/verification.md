# FletAnim 验证记录

## 0.3.0 桌面验收

### 三平台构建与安装

[同一份源码的 Desktop CI](https://github.com/Moeary/flet-anim/actions/runs/48991460252) 验证提交 [2ecacc8](https://github.com/Moeary/flet-anim/commit/2ecacc806943b92f443dfc6bba1d73c70ac16ecd)。每个系统先构建四个 Spine 运行时和平台 wheel，然后安装 wheel，清空构建缓存的路径覆盖，启动真实 Flet 桌面客户端。

| 平台与运行记录 | 图形环境 | pytest | 挂载、错误恢复 | 画廊像素检查 |
| --- | --- | --- | --- | --- |
| [Windows Server 2025 x64](https://github.com/Moeary/flet-anim/actions/runs/48991460252/job/150686753882) | Mesa llvmpipe，OpenGL 4.6 | 93 通过，2 跳过 | 通过 | 12/12 |
| [Ubuntu 24.04 x64](https://github.com/Moeary/flet-anim/actions/runs/48991460252/job/150686754329) | Xvfb、Mesa llvmpipe，OpenGL 4.5 | 93 通过，2 跳过 | 通过 | 12/12 |
| [macOS 26.7.3 arm64](https://github.com/Moeary/flet-anim/actions/runs/48991460252/job/150686754117) | Apple Software Renderer，CGL 2.1 和 4.1 | 93 通过，2 跳过 | 通过 | 12/12 |

- 三套 CI 都使用 CPython 3.13 和 Flet 1.1.4。跳过的是外部 Live2D 模型和外部 Spine 骨骼测试。Live2D 实际通过了 SDK 和图形上下文初始化、帧缓冲清除和像素读回。CI 中的 Spine 使用自制骨骼做真实渲染。
- macOS 另以 Pixi 0.86.0、Python 3.13.18 和 CMake 3.31.10 跑通 `bash scripts/verify_mac.sh`，随后在另一套 Python 3.13.17 环境独立安装 arm64 wheel 并复验。尚需在 Mac 实机以自有素材验证硬件显卡、Retina 和 Live2D 遮罩。
- 已下载并核对这次 CI 的三份归档 SHA-256。检查 wheel 内源文件、12 个原生库的架构、动态依赖和相邻许可文件。Mac 的四个 Spine 库均为 arm64，最低系统版本 14.0。Live2D 另走[本机构建](platforms.md)，不随 wheel 分发。
- 同一姿态的回退检查使用预乘 RGBA，透明度通道必须逐字节相同。Apple 软件渲染器曾出现整张图中一个颜色通道相差 1 的舍入差异。测试要求整帧所有通道的绝对误差之和不超过 1。画廊则要求每个示例的模型区域至少有 100 个像素发生明确变化。

### 带自有素材的本机验证

| 系统 | 验证方式 | 结果 |
| --- | --- | --- |
| Windows x64，AMD Radeon，OpenGL 4.6 | `pixi run --locked matrix --desktop` | Python 3.11.18、3.12.16、3.13.18、3.14.11 各 95 项通过。每个环境均通过双模型、卸载重挂、错误恢复和 14/14 项画面对比 |
| Windows 轻量环境 | `pixi run --locked -e lite python -m pytest -q` | 73 通过，22 项依赖可选运行时的检查跳过 |
| Debian 12 x86_64，QEMU、Xvfb | Mesa llvmpipe 4.5，上游 live2d-py 1.1.1 | 95 项通过。两份外部模型能同时出帧并通过客户端画面对比。另以 softpipe 3.3 和本地兼容绑定验证 Live2D |
| Debian 12 官方预编译 Flet 客户端 | 客户端扩展表和实际截图 | Rive 无动态画面，客户端缺少 flet_rive。以 `FLET_NO_IMPELLER=true` 单独检查其余 11 个内置示例和两份外部模型，13 项通过。Linux Rive 使用 Ubuntu 24.04 x86-64 full 客户端 |

五份不同的本地 Live2D V3+ 模型通过参数控制、口型变化和解除覆盖后的姿态恢复测试。其中一份使用自定义口型参数，须提供 `lip_sync_ids`。每帧外部强度由调用方提供。模型和画面均未上传。上面各项属于重复环境验证，不能相加为不同用例总数。

### 稳定性和性能

在 Windows 主机上，使用 CPython 3.13 和两个独立会话，以 60 Hz 同时驱动一份 483 参数的 Live2D 模型和一份 Spine 3.8 二进制模型。分辨率各为 512 × 512。预热后连续记录 150 秒，每路 9,000 帧。每次计时从并发提交到两帧都复制完成，包含 GPU 读回和进程间通信，不含 Flet 合成与屏幕显示。

| 双模型往返中位数 | P95 | P99 | 超过 16.67 ms | 结束后子进程 |
| ---: | ---: | ---: | ---: | ---: |
| 3.78 ms | 4.27 ms | 4.55 ms | 0/9,000 | 0 |

第 25 秒到第 150 秒，Live2D 子进程的工作集约从 352.3 MiB 到 352.2 MiB，Spine 从 179.9 MiB 到 183.3 MiB。另对 Live2D、Spine、Lottie 共 45 个渲染进程进行正常关闭、启动中取消和绘制中取消，未遗留活跃子进程。以上是短时记录，无法推断长期内存趋势。单独使用 `pixi run --locked studio-test` 测得 518 × 518 控件在 2.5 秒内平均每秒确认 60.2 帧。单模型性能可用 `pixi run --locked verify --frames 180` 复查。

### 离线与打包

- 通用 wheel 在全新 venv 先安装基础依赖，再补齐可选功能并从本地缓存编译四套 Spine 运行时。Windows 平台 wheel 在另一个环境直接载入随包附带的四套运行时。两者都通过了 Flet 重挂载和 14 项画面对比。
- Windows 便携 Studio 和离线开发包均解压至带中文和空格的临时目录复验。关闭网络索引和用户缓存后，CPython 3.11 至 3.14 分别通过离线安装。对本地五个分发文件重新计算 SHA-256，与 `dist/SHA256SUMS` 一致。
- 尚未验证 Intel Mac、Linux ARM64、原生 Wayland、移动端与 Web。CI 的 Mac 和 Ubuntu 产物是库的 wheel，未构建 macOS 签名应用或 Linux 桌面安装包。

## 0.2.0 本机基线

2026-12-12，Windows x64，Pixi 0.86.0。Flet 与桌面客户端为 1.1.4，Pillow 13.0.0，live2d-py 1.1.1，rlottie-python 1.3.8。隐藏渲染窗口报告 AMD Radeon(TM) Graphics，桌面 OpenGL 4.6。

### 回归矩阵

配置两份本地测试资源后运行 `pixi run --locked matrix --desktop`。每个环境都单独执行 pytest、双模型生命周期测试、桌面示例画面对比。

| Pixi 环境 | Python | pytest | 双模型 | 画面检查 |
| --- | --- | --- | --- | --- |
| py311 | 3.11.18 | 64 通过 | 通过 | 14/14 |
| py312 | 3.12.16 | 64 通过 | 通过 | 14/14 |
| default | 3.13.18 | 64 通过 | 通过 | 14/14 |
| py314 | 3.14.11 | 64 通过 | 通过 | 14/14 |

共 64 个不同测试用例，四次运行合计 256 次通过。另在无模型 SDK、OpenGL 和 NumPy 的 lite 环境运行，48 项通过，16 项依赖原生运行时的检查跳过。没有自有模型时，涉及真实素材的用例也会跳过。

### 测试范围

- **Live2D** 单独批量加载了 5 份本地 Cubism 3+ 模型，验证出帧、点击、位置与缩放、动作事件、参数、Part 透明度和重置。最大的模型有 483 个参数、197 个部件。没有附带真人或角色模型，也未验证旧版 .moc 真实素材。
- **Spine** 3.8、4.0、4.1、4.2 分别验证 JSON 骨骼、加权网格、裁剪、换肤、显隐、命中和时间定位。另测 4.2 多 Atlas 同名贴图以及 ViewerEX 包装的 3.8 实际二进制骨骼。4.0、4.1 和 4.2 的二进制读取尚未用真实素材逐一验证。
- **轻量渲染** 检查 APNG 反复回退、WebP 实际帧长、GIF、规则精灵图、JSON 标签、目录与显式排序、Aseprite 原始和压缩像素及链接帧。DragonBones 检查双皮肤、动画、网格、FFD、绘制顺序和双骨 IK 两个弯曲方向。
- **Lottie 与 Rive** 运行同一段 Lottie 的 JSON、TGS 和 dotLottie 文件。Rive 使用自行编码的 Orbit 几何动画验证画板、实际时间变化、暂停与画面捕获。没有对所有第三方文件或高级编辑器特性作兼容承诺。
- **进程与生命周期** 包括双实例同时播放、首帧确认、暂停中接收控制指令、重挂载、无效文件恢复、子进程意外退出及其他实例继续渲染。

[画廊测试](../examples/gallery_check.py) 实际启动 Flet 桌面客户端。它依次载入 12 个内置样例、外部 Live2D 和 Spine 二进制样例，截取不同时间或变换状态的画面。比较时裁掉侧栏、时间及 FPS 标签，要求模型区域内有足够的像素发生变化。用户素材截图仅在内存中比较。画面检查证明控件能显示和变化，不能证明每个像素与原始编辑器一致。

### 本机性能

`pixi run verify --frames 180` 以 512 × 512 分辨率测试单个模型，预热后计时。含原生更新、绘制、GPU 读回、进程通信与不可变帧复制，不包括 Flet 显示时间。

| 本地样例 | 往返中位数 | P95 |
| --- | ---: | ---: |
| Live2D 3+ | 1.13 ms | 1.36 ms |
| Spine 3.8 二进制 | 1.29 ms | 1.94 ms |

单独测量 `pixi run studio-test` 的 518 × 518 Lumi 控件，目标 60 FPS，预热后取 2.5 秒。多次运行得到约 56–60 次客户端帧确认每秒。该值反映 Flet 应用图像的速度，不代表屏幕实际刷新率或其他机器的性能保证。

### 安装和分发

- `pixi run native-wheel` 构建同一发行版的通用 wheel、Windows wheel 和源码包。检查 wheel 完整性、样例、原生桥接文件、Rive 注册文件和许可文件。
- `pixi run wheel-test` 在临时 venv 中先只装基础依赖，随后安装全部可选依赖，验证 DLL 路径、pip 依赖、实际桌面播放和恢复。
- `pixi run offline-test` 使用空用户目录及本地 Flet 客户端压缩包，关闭 pip 索引和缓存。CPython 3.11–3.14 分别安装成功。
- `pixi run windows-test` 从临时工作目录启动打包后的 Studio，移除 Python、Flet、Pixi 和 Conda 环境变量，并将 PATH 缩减到系统目录。检查独立子进程、双模型及全部画廊用例。测试机仍是同一台 Windows 电脑。
- `pixi run bundle --verify` 将两个 ZIP 解压到包含中文和空格的临时目录，重新执行程序与安装验收。
