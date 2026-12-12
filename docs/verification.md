# FletAnim 验证记录

## 0.3.0 桌面验收

[Desktop 工作流](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml)在 Windows、Ubuntu 和 macOS 上分别安装构建后的 wheel，运行严格渲染探测、pytest、Flet 控件重挂载和画廊检查。CI 使用自制样例。Live2D 的真实模型验证保留在本机，复现方法见[平台说明](platforms.md)。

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
