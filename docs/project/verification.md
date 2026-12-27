# FletAnim 验证记录

## 2026-12-27 · 实时壁纸

工作树版本 0.8.0。桌面端从本地安装包启动[实时壁纸](../guide/wallpaper.md)，Android 单独安装[动态壁纸测试包](../../android/wallpaper/README.md)。本轮没有上传到软件仓库。测试用的 Haru、Spineboy 等外部模型均未进入安装包。

| 环境 | 验证结果与限制 |
| --- | --- |
| macOS 26.6 Apple Silicon | 用安装后的库同时播放 Live2D 和 Spine，读取各自 AppKit 内容视图确认连续画面变化。WindowServer 报告壁纸层为 −2147483622，介于桌面图片和 Finder 图标之间。验证了穿透、暂停、隐藏、移动、缩放、镜像、普通层、置顶层和切回壁纸。同一播放器切换窗口保留渲染进程。菜单退出与 `Ctrl+C` 均能释放窗口和渲染进程。PyInstaller 6.22.3 文件夹包通过了 GIF 壁纸播放测试。Intel Mac 只检查构建和选包。 |
| Debian 12 ARM64 虚拟机 | 在 Xvfb + Openbox 与无头 Sway 上分别用 Python 和 CLI 同时播放两种模型。X11 检查了桌面窗口标记、下层标记、有合成器时的透明显示和无合成器时的轮廓裁剪。通过 X11 抓图和 Wayland 的 grim 对比可见、隐藏、被应用完全遮挡和退出后的画面。未测试其他窗口管理器的图标排序。GNOME Wayland 不具备所需的 layer-shell 接口。 |
| Windows x64 兼容性 | 在 QEMU 内用 Wine 和 Windows 版 CPython 3.11.9 测试。独立进程创建模拟桌面宿主，跳过 Explorer 发现步骤，实际使用 Win32 分层子窗口。核对双模型帧变化、图标与背景的相对顺序、屏幕坐标、缩放、隐藏和切换。重载下第二个渲染器启动约 68 秒，延长启动超时后通过，首帧后恢复正常请求时限。新旧 Explorer 窗口树另有单元测试。仍需原生 Windows 验证 Explorer 挂载与桌面实际效果。 |
| Android 15 ARM64 模拟器 | 安装本地调试签名 APK，经系统选择器确认主屏幕。用 `dumpsys wallpaper` 核对组件，在启动器中确认 Lumi、Live2D 和 Spine 逐帧变化。验证系统文件选择、中文目录、无效 ZIP 回退、大小和高度、横竖屏、切到其他应用、熄屏和恢复。Spine 3.8、4.0、4.1、4.2、4.3 各用一组测试骨骼检查。x86_64 只做构建与静态检查，未覆盖实体手机和厂商桌面。 |

- 重建 5 个桌面 wheel，检查 35 个原生库。pip 在 CPython 3.11 至 3.14 的 20 种目标组合中均选中匹配的 wheel，并解析完整依赖。核对 7 种不支持的目标回退到通用包。在带中文和空格的目录解压并从全新环境安装、运行和卸载。Studio 使用工作区源码检查从预览添加壁纸、切换角色和恢复布局。
- Android 通用包含两种 ABI 共 14 个原生库，核对 ELF 架构和 16 KiB 加载段对齐、APK 签名、包内许可与示例清单。实际安装的 APK 与输出文件的 SHA-256 一致。应用没有申请网络或存储权限。
- 主环境 924 项通过，在 macOS 上跳过 1 项 Win32 BGRA 专项测试。`lite` 和 `minimum` 各 674 项通过、119 项跳过。格式、类型、锁文件、通用 wheel 和源码包检查通过。在 Chromium 中复查触控、旋转、重连和退出，未见遗留的网页渲染进程。

## 2026-12-27 · 直接在桌面播放

工作树版本 0.8.0。在 Apple Silicon macOS 上将合并包解压到含中文和空格的目录，使用全新 CPython 3.13 环境按包名安装，确认加载的是安装目录中的桌面 wheel。运行 `flet-anim play --desktop --tap-action 1` 和 `anim.play_desktop(...)`，均能独立播放并退出。

- 分别打开自备的 Live2D、Spine 和 11 个内置逐帧示例，每个窗口均定位到工作区右下角。核对了本次启动的客户端窗口边界和连续渲染帧的像素变化。Rive 需要 Flutter 画板，保留普通查看器入口。
- 通过播放窗口的事件处理入口验证 Lumi 点按后从 `idle` 切到 `wave` 再返回，以及 Live2D 从 `Idle` 切到 `TapBody` 再返回。检查了暂停、继续、移动、缩放和关闭。系统报告的窗口层级在普通、置顶、恢复普通时依次为 0、3、0。整窗穿透时通过 `Ctrl+C` 退出，确认客户端和渲染进程均已结束。
- 重建 Windows x64、Linux x86_64 / ARM64 和 macOS Apple Silicon / Intel 五个桌面 wheel，核对 35 个原生库、严格元数据、包内容和 SHA-256。Python 3.11 至 3.14 的 20 种组合均选中对应平台包并解析完整依赖。另有 7 种目标回退到通用包。本轮新增桌面入口仅在 Apple Silicon 上实测了原生窗口。其他平台的早期验证范围见下节。
- 主环境 887 项通过，跳过 1 项 Win32 专项检查。`lite` 和 `minimum` 各 637 项通过、119 项跳过。格式、类型、锁文件检查通过。独立 Chromium 验证了网页播放、触控控制、旋转布局和关闭后的资源释放。

## 2026-12-27 · 跨平台按包名安装

工作树版本 0.8.0。构建了 `win_amd64`、`manylinux_2_28_x86_64`、`manylinux_2_28_aarch64`、`macosx_26_0_arm64` 和 `macosx_26_0_x86_64`。未上传到 PyPI 或 TestPyPI。以下记录区分了安装、原生渲染和桌面客户端。

| 环境 | 实测范围 |
| --- | --- |
| macOS 26.6 Apple Silicon | 在临时包索引中与同版本通用包并列，使用全新 CPython 3.11、3.12、3.13、3.14 环境运行 `python -m pip install flet-anim`。均选中 arm64 包，通过 `pip check`、严格诊断、Lumi、Haru 和 Spineboy 的首帧验证 |
| Debian 12 x86_64、ARM64 | 在 Apple Silicon 上用 QEMU 分别运行 x86_64 模拟机和 ARM64 虚拟机。CPython 3.11、Mesa 22.3.6 下按包名安装、读取标签、严格诊断、真实模型渲染、同版本替换和卸载均通过。Flet 1.1.4 light 客户端在 Xvfb 下同时播放 Live2D 和 Spine，重新挂载、恢复和快速切换测试通过。关闭时 Flutter 有视图及消息处理警告，程序退出码为 0 |
| Windows x64 兼容性 | 在本机隔离的 Debian x86_64 测试机内使用 Wine 11 和 Windows 版 CPython 3.11.9。全新虚拟环境从临时索引执行 `python -m pip install flet-anim`，选中 `win_amd64`，通过 `pip check`、`doctor --strict`、Lumi、Haru 和 Spineboy 首帧测试，以及 Win32 BGRA 专项测试。在含中文和空格的目录从同版本通用包重新安装，7 个 DLL 就位，验证中文路径模型渲染后卸载，运行时目录已清除，依赖检查通过。Flet 客户端使用测试机单独准备的 ICU4C 兼容库。初次并行测试超时，完成安装后按默认超时逐个播放，Spine 和 Live2D 均通过连续截图像素变化检查。此项不能代替原生 Windows 验收 |
| Intel Mac | 在 Apple Silicon 上用 Apple SDK 交叉编译，检查每个 Mach-O 文件的 CPU 切片和最低系统版本、wheel 清单及 pip 选择。没有在 Intel 实机上运行 |

- 在 Windows 版 Python、两个 Linux 架构和 Apple Silicon 上分别验证五个 Spine 版本的动作选择，每个版本渲染 400 帧。模拟的 Windows 运行较慢，动作测试使用 `FLET_ANIM_TEST_TIMEOUT=180`。两种 Linux 架构均已验证临时包索引的直接安装、无窗口 EGL 和 7 帧 WebP 导出。ARM64 额外在 Flet 窗口中对比了两种模型的连续画面，并通过 PyInstaller 文件夹与单文件打包测试。打包程序检查 GIF、Lottie、DragonBones 和 Spine，未将 Live2D 自动加入独立应用。
- Python 3.11 至 3.14 与五个目标共 20 种组合通过 pip 选包和二进制依赖解析测试。win32、win_arm64、两种旧 glibc 目标、两种 musl 目标及 ARMv7 均回退到同版本通用 wheel。五个桌面包通过严格元数据、RECORD、SHA-256 和内容清单检查。auditwheel 报告的最小兼容标签为 manylinux 2.27，实际发行目标为 2.28。检查 35 个动态库的架构、依赖和所需的导出函数。合并包两次构建的 SHA-256 一致，在带中文及空格的目录解压后，Apple Silicon 上按说明使用 `--find-links=.` 安装、校验依赖、初始化 Live2D 和渲染 Spine 均通过。
- Core 6.0.1 来自本机缓存的 live2d-py 1.1.1 源码包所附 SDK，核对了各平台条目、许可文本和文件摘要。Linux ARM64 使用 `dll/experimental/linux/arm64`。未使用 live2d-py 的 Python 绑定。未放入 SDK 头文件、私有模型、编译器、用户缓存或 Wine 组件。
- macOS CPython 3.13 全集 857 项通过，跳过 1 项已在 Windows 版 Python 下单独验证的 Win32 专项测试。`lite` 和 `minimum` 各 608 项通过、118 项跳过。代码格式、类型检查和两个工作流的静态检查通过。通用包与独立 Spine 运行时在隔离副本中沿用已固定示例检查。工作树包含尚未重新固定的示例脚本，正式发布前仍须同步示例清单。

## 首轮 Apple Silicon 桌面 wheel

2026-12-27，Apple M5，macOS 26.6 arm64。使用本地工作树构建 `flet_anim-0.8.0-py3-none-macosx_26_0_arm64.whl`。该轮仅验证 Apple Silicon 桌面包，没有上传文件。其他平台的后续检查见上表。

- 五套 Spine 及 Cubism Framework 用已校验的上游源码离线重建。Core 6.0.1 取自本机缓存的 live2d-py 1.1.1 源码包中的 SDK 文件，与原有 Core 的 SHA-256 一致，路径列在对应的 `RedistributableFiles.txt` 中。未使用 live2d-py 的 Python 绑定，未测试从官网自动下载完整 SDK。
- 在独立的 CPython 3.11、3.12、3.13、3.14 环境中直接安装 wheel，未另装 SDK 或独立 Spine 包。验证 `doctor --strict`、Lumi 和自备模型的首帧、每个 Spine 版本 400 帧的动作切换、同版本通用包与桌面包切换和卸载。暂时移走 Core 时，Live2D 提示重装，Spine 仍可用。未创建同意记录。
- 用安装后的库在完整 Flet 桌面客户端检查了 12 组内置素材和另外提供的 Live2D 模型、Spine 二进制模型。14 组画面均有像素变化，客户端正常退出。外部模型与画廊脚本均未放入 wheel。
- 使用 PyInstaller 6.22.3 从桌面 wheel 打包，文件夹和单文件两种形式均能渲染 GIF、Lottie、DragonBones 和 Spine。该项未把 Live2D 加入独立应用。
- CPython 3.13 完整测试 843 项通过，跳过 1 项 Windows 专用测试。`lite` 和 `minimum` 各 594 项通过、118 项跳过。两次使用同一组二进制文件构建的 wheel 哈希相同，文件清单、RECORD 和 `twine check --strict` 均通过。
- 通用包与独立 Spine 包另外在隔离目录中核对，示例使用仓库已固定的版本。工作树中仍有修改过的示例脚本，正式发布前请按[示例维护步骤](development.md#修改示例)更新清单。

## 0.8.0 首发前检查

2026-12-17，Apple M5，macOS 26.6 arm64。检查时本地 `4024da1` 与 [主分支 `e0432cb`](https://github.com/Moeary/flet-anim/commit/e0432cbac2da304aaf681646c9b396870c6999ac) 的源码树一致。以下结果对应这一版代码，发布用的文档和示例归档更新后还需在最终提交上检查。

- [Desktop CI](https://github.com/Moeary/flet-anim/actions/runs/49692954375) 在 Windows、Ubuntu 和 macOS 上通过。三个任务都跳过了官方 Live2D SDK 构建。
- 本机 CPython 3.11 至 3.14 各 753 项通过、21 项跳过。`lite` 和 `minimum` 各 562 项通过、117 项跳过。跳过项涉及外部模型、特定平台和可选后端。
- 通用 wheel 和源码包通过 16 项发行文件异常测试及 `twine check --strict`。用源码包在独立环境重建的 wheel 与候选 wheel 的 SHA-256 一致。
- 全新环境分别检查了 Python 3.11 与 Pillow 11.0.0、3.12 的本地模拟索引安装、3.13 的基础安装和 3.14 的 `[all]` 安装。基础安装能渲染七种轻量格式。用主包中的桥接源码和已缓存的上游源码编译 Spine 4.2 后，Lumi 通过了首帧验证。
- 匿名下载示例、校验固定提交中的 51 个文件和离线缓存复用均通过。本次未通过 TestPyPI 或 PyPI 上传文件。正式演练和审批步骤见[发布流程](releasing.md)。

## 0.8.0 稳定性修复

2026-12-16，Apple M5，macOS 26.6，分支 `window-visibility`。本机只做离屏和 headless 浏览器检查，真实窗口由 CI 检查。

- CI 在 [`ae743ac`](https://github.com/Moeary/flet-anim/actions/runs/49599291350) 和 [`147d9f5`](https://github.com/Moeary/flet-anim/actions/runs/49612262640) 上三平台通过，各复跑一次也通过。此前的 `3da8615` 上 macOS 连续五轮通过。
- 下一节提到的桌宠窗口失败，查到两处原因并已修复：标题栏隐藏得太晚，窗口高度少 32 点；重试时发送相同的值，被客户端忽略。macOS 客户端曾在启动后自行以状态 0 退出，修改显示顺序后没有再出现，原因仍是推断。
- pytest 在 Python 3.11 至 3.14 上各 551 项通过、19 项跳过。Python 3.15.3 的结果相同，只在 macOS 离屏测过，尚未列入正式支持范围。
- 在 Python 3.14 上换用最新依赖（Pillow 13.0、NumPy 2.6.0rc1、PyOpenGL 4.0）并把弃用警告当作错误，pytest 同样全部通过。
- 用 PyInstaller 6.22 打包的无窗口程序在三平台 CI 上通过，文件夹和单文件两种形式都能渲染 GIF、Lottie、DragonBones 和 Spine，主程序只运行一次。`flet build` 的产物在三平台 [CI](https://github.com/Moeary/flet-anim/actions/runs/49637304189) 上开窗口播放 Spine 和 GIF 通过，主程序同样只运行一次。
- 程序正常返回、抛错、收到中断、终止和强杀信号，或在打开途中取消时，渲染进程都会退出，共享内存也会释放。
- Spine、Live2D（Haru）、GIF 和 Lottie 同时离屏连播 8 分钟，共渲染约 530 万帧。热身后各自的内存增长不超过 2 MB，没有命令报错。
- 动态网页在 headless Chromium 中接待 30 次访问，每页同时播放 Spine、GIF 和 Lottie，访客随机刷新和突然离开。每轮结束后没有残留的渲染进程，服务器内存稳定在 108 MB，没有报错。
- 在隔离环境中用 Flet 1.2.0.dev1 试跑：pytest 除缺少本机 Live2D 桥接的一项外全部通过，包含五个 Spine 版本，浏览器离页恢复的 8 个场景通过。没有用 1.2 的桌面客户端打开过窗口，也没有在 1.2 上运行 Live2D。
- 官方 SDK 压缩包、Windows 睡眠唤醒，以及 Windows 和 Linux 上的 Live2D 仍未验证。

## 0.8.0 自有 Cubism 桥接库

2026-12-15，Apple M5，macOS 26.6，分支 `cubism-bridge`，尚未经过远端 CI。本轮用官方 Cubism Native Framework 5-r.5 和 Cubism Core 6.0.1 替换 live2d-py。Core 取自 live2d-py 1.1.1 源码包里的同版官方文件，没有下载完整的官方 SDK 压缩包，压缩包路径用相同目录结构的自制 ZIP 验证。

- 用同一段脚本驱动新旧两个版本，对 8 个官方样例逐帧比较。脚本包含呼吸、视线、动作切换、表情、参数覆盖与偏移、物理开关、缩放和定位，共 1,812 帧，关闭随机眨眼。Haru、Mark、Ren、Rice 每帧完全相同，Hiyori 和 Natori 最大差 1，Mao 有 4 帧的个别像素差超过 2。
- Wanko 使用 `PARAM_ANGLE_X` 一类旧参数名。旧版对它不做呼吸和视线，新版会做，所以画面不同。关闭这两项后每帧完全相同。
- 命中结果有两处不同。Ren 使用 Cubism 5.3 的离屏图层，旧版算错绘制顺序，漏报了不透明的夜景阴影。Rice 中不透明度低于半个色阶的网格现在不再命中。
- 首帧耗时从约 0.6 秒降到约 0.25 秒，使用混合模式的 Ren 仍约 0.55 秒。
- pytest 带 Haru 452 项通过、10 项跳过，轻量与最低依赖环境各 313 项通过、76 项跳过。wheel 安装、PyPI 预检、桌面客户端、动作浏览器和画廊通过。
- 桌宠窗口检查没有稳定通过。完整脚本和随后两次单独运行共三次，一次全部通过，包括 Live2D 桌宠，另两次断在召唤第二个桌宠，一次是 Live2D，一次是 GIF。文档示例检查五次通过两次，一次失败的窗口坐标正在屏幕外滑动，符合桌面空间切换。当时这台 Mac 有人使用，桌宠的两次失败没有留下具体原因，`pet-move-test` 未运行，需要在空闲时重测。
- 桥接源码用 zig 交叉编译，通过了 Windows x64、Linux x86_64 和 Linux arm64 的编译链接，接口齐全，没有在这些系统上运行，也没有用 MSVC 编译。

## 0.8.0 Live2D 与 Spine 控制功能

2026-12-15，Apple M5，macOS 26.6，分支 `complete-models`，尚未经过远端 CI。官方样例只用于本机检查，未加入仓库。

- `verify_mac.sh` 与独立 wheel 安装检查使用 Haru 全部通过。加入镜像和参数读取后，又重跑 pytest（451 项通过、10 项跳过）、桌面、画廊、动作和两项桌宠检查，均通过。未安装模型依赖的轻量环境 321 项通过、74 项跳过。
- Spine 官方导出共 268 份，覆盖 3.8、4.0、4.1、4.2、4.3 的 JSON 与二进制，258 份播放正常。其余 10 份是没有图集的 spinosaurus，按预期提示指定图集。事件、换装、染色、骨骼、IK、轨道和镜像在五个版本上各有像素或坐标测试，物理在 4.2 和 4.3 上测试。
- Live2D 官方样例 Haru、Hiyori、Mao、Mark、Natori、Ren、Rice、Wanko 均播放正常。拆分后的更新步骤与 SDK 自带更新逐帧对比，60 帧像素差为 0。部件与图层染色在还原后像素差为 0。口型用 Haru 自带的 WAV 验证。
- 以上为仍使用 live2d-py 时的结果。新功能尚未在 Windows 和 Linux 上运行。

## 0.8.0 Apple M5 真机

2026-12-15，macOS 26.6，提交 `793bdb1`。`verify_mac.sh` 全部通过，pytest 366 项通过、17 项跳过，画廊 12 项通过，桌面客户端退出码均为 0。Spine 使用 OpenGL 4.1 Metal，Live2D 使用 2.1 Metal。没有提供真实的 Live2D 模型，只验证了 SDK 初始化。

随后连续运行 8 轮桌宠检查。`pet-test` 的缩放、贴角、隐藏和布局恢复 8 轮均通过。`pet-move-test` 通过 6 轮，另外 2 轮失败。系统日志显示，失败开始的时刻都有桌面空间切换。窗口随原空间离开屏幕后，Flutter 停止出帧。目前桌宠不会跟随到其他桌面空间或全屏应用。

## 0.8.0 私有 GitHub 与桌面 CI

2026-12-13，Mac 的初始对照点为 [67dcfe6](https://github.com/Moeary/flet-anim/commit/67dcfe6bee38838b5c85d0e264cb63f2d74c2f2b)。仓库可见性未改变，PyPI 尚未发布。各次运行的完整状态见 [Desktop 工作流](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml)。

- 用独立环境安装 `7aabad7` 的通用 wheel，显式选择 `--github-auth`，从私有仓库的固定提交读取 22 个组件、51 个文件。文件大小和 SHA-256 均与清单相符。最小示例首次只取一个脚本，已缓存组件在移除 GitHub CLI 路径和令牌后仍可读取。用下载的代码实测动作浏览器、下拉选择器、独立桌宠和 10 帧 WebP 导出。匿名读取私有文件会收到 404。[获取命令与离线方式](../guide/examples.md)。
- [macOS arm64 任务](https://github.com/Moeary/flet-anim/actions/runs/49112049491/job/151073853188) 使用 macOS 26.7.3 和 Apple Software Renderer。Pixi 与独立 wheel 两次各 324 项通过、17 项跳过。最低依赖环境 275 项通过、66 项跳过。四套 Spine 切换 1,600 帧，12 项画廊、动作浏览器和桌宠通过，4 个桌面客户端退出码均为 0。未在此任务中提供私人模型。
- [Windows 2025 任务](https://github.com/Moeary/flet-anim/actions/runs/49112049491/job/151073853500) 安装后的 wheel 有 325 项通过、16 项跳过。真实 GitHub 下载、Rive 共装、四套 Spine 和桌面画廊通过。包含外部模型的 HEDT 环境另有 344 项通过。
- 初轮 Windows 的 pip JSON 在系统代码页下产生非 UTF-8 字节，隔离子进程改为显式 `-X utf8`。Spine 恢复检查改为在播放暂停后比较开启和清除标记前后的画面，额外比对姿态与网格，保留原有累计像素误差上限和 alpha 检查。macOS 独立窗口不再等待该平台没有发出的 SHOW 事件后执行隐藏和再显示。
- 轻量环境的动作浏览器需要等到 Flutter 画出内容才能关闭。Ubuntu 首次绘制可能仍是 1×1 占位面。使用原超时限制等待有效尺寸和非空画面，独立 Ubuntu 24.04 虚拟机连续 3 次返回 540×388 画面、退出码 0。持续空白或始终未完成绘制的情况单独测试。

下方保留推送前的本地预览记录，包体大小、提交、网络测试和平台覆盖对应各次记录。

## 0.8.0 动作表、按需示例与发行预检 · 本地预览

2026-12-13，HEDT。动作表复用为 `7a84c52`，发行检查为 `bc25fc8`，诊断提示为 `0687b06`，示例读取修复为 `913e4d5`，可选示例固定到 `11cffe9ad1b62a2e45f6d1d7c4537644f3e3a444`。使用 Flet 1.1.4、Pixi 0.86.0。验证在 Windows 真机和本机 Linux 虚拟机完成。本轮没有推送、运行远端 CI 或发布。0.8.0 尚无 macOS 实机数据，旧版 Mac 反馈单列于后文。

### 包体和安装

| 产物 | 0.7.0 | 0.8.0 | 变化 |
| --- | ---: | ---: | ---: |
| 通用 Python wheel | 1,470,721 B | 188,406 B | 减少 87.2% |
| 源码包 | 3,236,575 B | 160,466 B | 减少 95.0% |

- `pixi run --locked -e quality pypi-check` 在 `dist/pypi/0.8.0/` 只准备通用 wheel 和 sdist。两者的包元数据一致。检查器逐项比对源文件与 RECORD，同时检查基础依赖和可选功能名，并通过 14 个异常输入测试。候选包和单独的 Windows、Linux 运行时通过 `twine check --strict`。自有授权尚未确定。
- 基础依赖为 Flet 与 Pillow。两个主包均不含角色、演示程序、Flutter 扩展或原生动态库。单独的 Spine 包在 Windows x64 为 1,511,570 B，在 Linux x86-64 为 990,053 B。Linux 使用本机标签。Windows 在另一隔离环境用通用 wheel 自带的桥接源码及本地 spine-cpp 缓存重建四套运行时，画廊通过。
- 用 `python -I` 在仓库导入路径之外验证安装、卸载和升级。空缓存可直接读取用户的 JSON 声明、显示修复指引和探测后端。Windows 四个 Python 版本分别从离线开发包安装。另从 sdist 离线构建，生成的 wheel 和候选 wheel 的 SHA-256 一致，启动兼容模式桌宠并验证首帧。
- 0.7.0 升级后无旧版样例残留。0.7 运行时仍可用，单独卸载运行时后 JSON 结构查询仍可用。卸载主包保留用户导入的示例。与官方 `flet-rive==1.1.4` 双向安装、强制重装、单独卸载和独立播放通过。0.3.0 的历史文件冲突可检测并按[迁移说明](../guide/installation.md)修复。

### 示例与动作

- 从固定提交的 Git 源码 ZIP 和独立示例 ZIP 分别导入 22 个组件，完整清单有 51 个文件。`minimal` 只取 1 个脚本，`live2d` 只取 3 个脚本，`actions` 取 1 个脚本及 3 个 Lumi 文件。测试了中文和带空格路径、编辑冲突、校验失败、离线导入和指定动作导出。在本机 HTTP 服务中模拟 GitHub 请求，覆盖 404、内容损坏、CRLF、恢复及缓存命中。重复导入 51 个文件新增请求为 0。固定提交可从目标环境访问后，仍需验证实际远端下载。
- 动作浏览器使用 51 个缺少素材的 Live2D 声明测试搜索和分页。过滤到全局下标 50 后，复制的列表、字典、JSON 仍完整对应 51 项。中英文首页、PyPI 示例、最小下拉框和独立伙伴示例通过类型检查及桌面交互。PyPI 示例只把输入路径换成 Lumi，另有 15 段文档代码在隔离安装中执行。
- 安装 Live2D、Spine 两个 extra 和独立 Spine 运行时后，未安装 Flet 桌面客户端、未导入任何示例。Windows 原生窗口加载 2 份 Live2D 与 1 份真实 Spine 3.8 二进制模型。2、17 和 10 个动作在两只独立桌宠上分别按下标和键切换，验证画面、状态和布局恢复，关闭后无残留渲染进程。
- `scripts/tools/check_action_runtime.py` 在安装后的 Spine 3.8、4.0、4.1、4.2 中各检查 400 帧。覆盖数字名称、方括号、中文、日文、重音字符与表情符号，同时验证 UTF-8 和 JSON 转义输入。每次切换检查动作名和像素哈希。

### Windows x64

| Python | pytest | 实际客户端 |
| --- | --- | --- |
| 3.11.18 | 331 通过 | 14/14，退出码 0 |
| 3.12.16 | 331 通过 | 14/14，退出码 0 |
| 3.13.18 | 331 通过 | 14/14，退出码 0 |
| 3.14.11 | 331 通过 | 14/14，退出码 0 |
| 3.13.18 轻量环境 | 267 通过，64 跳过 | 无原生模型 SDK，基础版动作浏览器通过 |
| 3.11.18，Pillow 11.0.0 | 267 通过，64 跳过 | 最低依赖回归 |

- 完整环境包含两份本地 Live2D 模型、Spine 二进制骨架与显式提供的 Core。画廊分别验证 12 个原创示例和 2 个本地模型。轻量环境按条件跳过原生、可选扩展和外部资源检查。Ruff、Windows、Linux、Darwin 目标的 mypy 通过，后两者只代表静态检查。
- 最后一次示例导入修正后，六个环境重新执行示例、诊断和发行测试。四个完整环境各 29 项通过，两个轻量环境各 26 项通过、3 项跳过。上述 331 项为本轮完整矩阵的结果。
- 透明、兼容、面板、层级、点击穿透、拖动、滚轮和关闭通过。30 次 Win32 开关前后 GDI 与 USER 句柄从 (0, 1) 到 (0, 1)。构建的 Studio 仅注册 1 个 Rive 扩展，重载、独立桌宠与画廊 14/14 通过。
- 同一 Spine 3.8 二进制文件读取动作表，创建两个播放器，并分别绑定待机、点击动作。每组 7 次，本机中位耗时从 `58a13ae` 的 1,477.85 ms 降到 417.10 ms。原生只读检查进程从每次 3 个降到 1 个。该测试不计首帧。
- 512×512，预热后独立渲染 360 帧，Spine 3.8 往返中位 1.43 ms，P95 为 1.62 ms。Live2D 中位 1.24 ms，P95 为 1.53 ms。Spine 与两份 Live2D 模型分别组合，按 60 Hz 并发，各 600 帧，双路往返 P95 为 3.87 和 4.27 ms。两轮都没有超出 16.67 ms 的往返，结束后无遗留进程。只统计工作进程往返和像素读回，不含 Flet 合成。

### Linux 与浏览器

- Debian 12 x86-64、Python 3.11，在独立 venv 使用本轮通用 wheel 和本机编译的四套运行时，完整测试 326 通过、5 跳过。完整测试之后主包仅改动 `diagnostics.py`、`examples.py` 和对应的 RECORD 哈希。后续使用重建后的 wheel 单独验证诊断与示例导入。跳过项涉及 Win32、额外模型和显式 Core。移除显示环境变量后仍可读取 Spine 二进制 10 个动作和 Live2D 2 个动作，分别检查 76 根骨骼与 84 个插槽、49 个 ArtMesh。Mesa 22.3.6 EGL 4.5 渲染、按下标导出 10 帧 WebP、X11、13 项画廊和重新挂载通过。桌宠场景包含外部 Live2D 与 Spine，6 个客户端退出码均为 0，另用软件渲染验证了 Live2D 兼容绑定。
- 初次测试中，动作浏览器完成播放后 GTK 客户端退出码为 -6。将暂停、切换空场景、等待释放与隐藏窗口统一为 `close_desktop()` 后，连续三次打开三份模型并关闭，每次检查 14 个动作，实际客户端退出码均为 0。
- Ubuntu 24.04.5 x86-64、Python 3.12.3，使用本轮通用 wheel（至 `0687b06`）和 Debian 生成的 `linux_x86_64` 运行时。X11 动作浏览器连续两次正常退出，画廊 11 项和四个窗口进程通过。Weston 原生 Wayland 动作浏览器、含 Rive 的 12 项画廊、四个窗口进程退出码全为 0。Debian 12 客户端缺少 Rive，Ubuntu X11 仍按已知限制排除 Rive。
- Chromium 158.0.8127.109，动态网页切换 13 个来源，双标签隔离、选取、隐藏、重连、重载、资源释放通过。静态网页首次加载后断网，播放、暂停、定位、骨骼属性、搜索与恢复通过。网页内只有单独导出的预览和可选结构，交互式原生模型仍使用 Python 主机。

## 0.7.0 模型、互动和桌面布局 · 本地预览

2026-12-13，HEDT，从 `b94abe7` 继续开发，包含 `14e0b0f` 的 EGL 支持和 `75b02f8` 的暂停定位修复。以下为本轮本地记录，使用 Flet 1.1.4、Pixi 0.86.0 及自有模型。未推送、发布或触发新的远端工作流。真机 Mac 记录在下方 0.3.0 章节，本版未在 Mac 上复验。

### Windows x64

| 环境 | pytest | 真实桌面 |
| --- | --- | --- |
| Python 3.11.18 | 304 通过 | 14/14 |
| Python 3.12.16 | 304 通过 | 14/14 |
| Python 3.13.18 | 304 通过 | 14/14 |
| Python 3.14.11 | 304 通过 | 14/14 |
| Python 3.13.18 轻量环境 | 244 通过，60 跳过 | 无模型 SDK。单独测试内置 Aseprite 伙伴应用 |
| Python 3.11.18，Pillow 11.0.0 | 244 通过，60 跳过 | 最低依赖回归 |

- 使用 `pixi run --locked matrix --desktop`。完整环境包含真实 Live2D、Spine 3.8 二进制和本地显式指定的 Cubism Core。四个版本各验证 12 个随包示例和 2 个自有模型。轻量环境按条件跳过原生、外部素材和可选扩展测试。
- Studio 窗口中 518 × 518 的 Lumi 预览实测 60.0 FPS。验证参数覆盖和释放、切换动作、换肤、时间轴、可逆显隐、只读清单及模型检查。切换事件监听器时原生进程不变。连续 8 次重载时单个控件最多同时存在 1 个 Spine 渲染进程。
- `pixi run --locked pet-test` 实测预览最小化、独立窗口、四种窗口模式、换肤、按区域互动、布局替换及退出。`scripts/tools/check_pet_win.py` 比对真实合成像素和点击穿透。30 次开关前后 GDI 和 USER 计数都为 0 和 1。
- 单独压力测试创建 128 个轻量 Win32 实例、10 个原生模型 Win32 实例和 8 个 Flet 窗口实例，包括隐藏启动、批量显隐、并发关闭与同名替换。每批完成后回收垃圾，播放器和句柄对象的弱引用存活数均为 0，未发现残留渲染进程。该项为本地附加测试。
- 两个 320 × 320 Win32 透明窗口，目标 60 FPS。Spine 和 Live2D 同时播放 3 秒，按已确认帧数统计各为 59.98 FPS。将 Live2D 隐藏后该窗口为 0 FPS，Spine 继续约 60 FPS。兼容模式和逐像素透明模式并行时各为 60.0 FPS。窗口不可交互且采用低不透明度，测试并未测量显示器刷新率。

### 操作演示

`FletAnim-Pets-0.7.0.mp4` 在隔离的 Debian Xvfb 桌面中使用 XRender 合成器和原创 Lumi 逐帧采集。1600 × 900、20 FPS、12 秒，240 帧 H.264。演示涵盖独立召唤、点击身体插槽、换肤、两个窗口、保存、收回和恢复。采集脚本主动定位动画，视频不用于衡量实时播放速度。

第一轮采集发现，暂停时只改变 Spine 轨道时间，先前的混合权重会让画面停在旧姿势。修复后，手动定位仅结束主轨淡化，不清除叠加轨或队列。在 3.8、4.0、4.1 和 4.2 上逐一比对混合后定位与直接定位的画面。重新采集后，除全部收回时有意停留的片段，角色可见的相邻帧均检测到像素变化。

### 模型验证与性能

- 在 `validate --render` 下，外部 Live2D 与 ViewerEX 包装的 Spine 二进制均能返回可解析的 JSON 和非空图像边界。原生诊断日志写入 stderr。另有一份 608 个网格的 Live2D 用于结构查询。原始模型及用户指定的 Core 文件没有随样例打包。
- 在 Lumi 副本中改掉一个图集区域名，修复前渲染器会报告附件读取失败，静态检查却通过。现在返回 `missing_region`，能定位皮肤、插槽和附件。另测 Spine 4.1 与 4.2 跨图集的序列编号、缺失素材、错误版本和损坏图片。
- 本机单次离屏测量使用 512 × 512 图像。独立会话内按 1/60 秒推进，预热 30 帧后用 `time.perf_counter_ns()` 计时 180 次 `await session.frame(1/60)`。Spine 4.2 Lumi 中位 1.247 ms，P95 1.399 ms。Live2D 49 个网格的模型中位 1.231 ms，P95 1.411 ms。含进程间往返、绘制和像素读回，不含 Flet 合成。首次打开到第一帧分别约 841 ms 和 1281 ms。测量时还有本地虚拟机运行，数据仅为这台机器的一次观测。

### Linux x86_64

- Debian 12 QEMU、CPython 3.11、Xvfb、Mesa llvmpipe，安装从当前源代码构建的通用 wheel 和独立运行时。300 通过，4 项跳过，涉及 Win32 像素顺序、没有带入虚拟机的大型 Live2D 样例和单独提供的 Cubism Core。两份本地模型可在没有显示变量时列出 49 个 ArtMesh 和 76 根骨骼、84 个插槽。
- X11 画廊的 11 个内置示例和 2 个外部模型通过。Debian 12 客户端没有注册 Rive 扩展，预检报告 `rive_client_missing_extension`。实测 X11 的窗口输入区域由 13,831 个像素变为缩放后的 31,556 个。首次画廊测试中 Scout 的渲染帧发生变化，但两张截图没有差异。改为等待暂停画面稳定，再要求图像和渲染像素完成往返定位，复测时两帧相差 50,909 个像素，返回原姿势时差异为 0。
- 纯 Wayland 路径在没有输入设备的 Weston 下曾触发 GLFW 初始化失败，Flet 1.1.4 也会在没有 `DISPLAY` 时进入 Web 启动路径。现用 EGL 离屏上下文，并提供 `anim.run_desktop(main)`。在 Weston 10.0.1 上，应用启动前同时移除了 `DISPLAY` 和 `GDK_BACKEND`。Weston 使用 Xvfb 作为虚拟输出和输入设备来源，Flet 使用原生 Wayland GTK 客户端。桌面重挂和桌宠布局替换通过，桌宠测试中主界面与五个独立窗口的进程退出码均为 0。这不验证 GNOME、KDE 的置顶、坐标或透明输入策略。
- 去掉 `DISPLAY` 和 `WAYLAND_DISPLAY` 后，Spine 和 Live2D 分别使用 Mesa 22.3.6 的 OpenGL 4.5 核心及兼容上下文。两份外部模型通过真实渲染，内置 Lumi 导出为七帧 WebP，首尾画面不同。运行 `pixi run --locked egl-test` 可以单独复现离屏检查。
- 另在干净的 Debian 虚拟机磁盘上，将 Windows 构建的通用 wheel 与 Linux 运行时一同安装。四个桥接库均可加载，原生渲染套件 12 项通过。运行时文件通过 SHA-256、ELF 机器类型、四份上游来源与许可核对，保留 `linux_x86_64` 标签。

### Ubuntu 24.04.5 与 Rive

- 在独立 QEMU 环境里安装锁定的 Linux CPython 3.12 依赖、Windows 构建的通用 wheel、Debian 编译的 Linux 运行时，以及 Flet 1.1.4 的 Ubuntu 完整客户端。使用 CPython 3.12.3、Xvfb、Mesa 和 Weston 13.0.0。此环境仅使用包内原创示例。
- 在 X11 下，12 个内置示例都出现了像素变化，但移除 Rive 画板后再退出，客户端出现过 GLX `BadAccess`。先停用 Impeller、延长销毁前的等待、保留隐藏画板都没有稳定解决。最小对照在官方 `flet-rive` 控件上也能复现。因此 X11 上不将这一组合计为完整通过。另用 `--without-rive` 实测其余 11 项全部通过，客户端正常退出。画廊检查增加了客户端实际退出码判定。
- 原生 Wayland 客户端在嵌套 Weston 上通过 12/12，包含 Rive。桌宠检查里的 4 个客户端都以 0 退出。没有验证原生 GNOME 或 KDE 桌面的合成策略。检查方法见[平台说明](../guide/platforms.md)。

### Web

- Chromium 158.0.8127.109 上的动态 Web 覆盖 13 个来源。真实点击、窄屏点选、时间轴定位、两个标签页独立换肤、Live2D 参数控制、隐藏停帧、断线重连、重载、切换和旧控件回收均通过，结束后无残留渲染进程。使用本机环回地址。动态示例未包含 Rive。
- 静态包使用 Pyodide 314.0.7。页面载入时仅访问本地服务，断网后验证播放、暂停、定位、骨骼属性、搜索与恢复。静态示例中的模型使用预渲染图像和结构清单。没有测试清空浏览器缓存后完全离线首次启动。

### 安装与交付

- 使用隔离 venv 和 `python -I`，验证基础包只依赖 Flet 和 Pillow。在没有 `flet-desktop`、Web 服务、NumPy 或动画 SDK 的 Windows 环境中，7 种轻量动画均可使用原生桌宠窗口。升级到模型环境后验证独立双开、保存与恢复，移除运行时后仍可读 Spine JSON 并得到准确的缺失提示。
- 用 pip 26.2.2 验证通用包与 `flet-rive` 两种安装顺序、独立卸载、强制重装及两种控件的实际播放。复现从 0.3.0 升级后的旧文件归属损坏，并验证重装官方扩展的修复路径。另从 0.6.0 升级主包和运行时。Rive 的四个 Flutter 文件均由官方扩展独占。
- 通用 wheel、运行时 wheel、sdist 均通过 `twine check --strict`。从通用 wheel 安装后用缓存离线重建四个 Spine 运行时，桌面画廊 14/14 通过。安装环境还运行中英文 README、文档片段和独立应用，检查 mypy 使用者类型。桌面安装包、主包和运行时的许可边界见[分发说明](distribution.md)。

- Debian 无显示模式的额外 EGL 回归为 45 通过、1 项需要额外外部模型而跳过。Windows 上的 mypy 分别以 win32、linux、darwin 平台配置检查，不能据此推断对应系统的运行结果。
- Windows Studio 的实际启动、桌宠与 14 个画廊来源均通过。Dart 构建结果中仅有一个官方 Rive 注册。打包脚本逐项比对安装的 Python 代码、样例、四份 Spine 二进制和程序入口。另在临时副本中替换入口、库模块和一份动态库，三种情况均被构建检查拒绝。
- Windows 离线包从空缓存安装后检查依赖关系、本地客户端、动态图像、真实运行时及自带的 `examples/companion.py`。主包和运行时的文件名与平台说明见[安装与迁移](../guide/installation.md)。

## 0.6.0 桌面伙伴 · 本地预览

2026-12-13，HEDT，基于 `567a84d` 开发。使用 Flet 1.1.4、Pixi 0.86.0 和本地文件。见[接入指南](../guide/pets.md)。这一版没有推送、提交上游 PR 或运行新的远端 CI。下方 Mac 真机数据属于 0.3.0。

| 本轮环境 | pytest | 窗口与打包 |
| --- | --- | --- |
| Windows x64，CPython 3.11.18 / 3.12.16 / 3.13.18 / 3.14.11 | 各 210 通过 | 每套环境均验证重挂载、错误恢复和 14 项画廊 |
| Windows，lite 与 minimum | 各 165 通过，45 跳过 | 包括无窗口的生命周期测试。跳过项需要额外运行时或外部素材 |
| Debian 12 x86_64，QEMU / Xvfb / Mesa，CPython 3.11 | 207 通过，3 跳过 | 13 项画廊，独立 Flet 客户端，X11 SHAPE 检查。跳过 Windows 像素转换和两项独立 Core 检查。预编译客户端缺少 Rive 扩展 |
| Windows Chrome 158 | 单独执行浏览器检查 | 13 个动态来源和 Pyodide 离线播放、暂停、定位、搜索通过。网页上下文拒绝召唤桌宠 |

这是分阶段记录。Windows 在增加最小化停帧后重跑了矩阵。Linux 完整套件之后另跑了更新的桌宠、Web 和 Live2D 专项。调整 Studio 关闭入口后，重新检查了可执行文件和 Linux 客户端退出码。

### 桌宠与交互

- [示例截图](../images/pets.png)来自隔离的 1280 × 900 虚拟桌面。主界面保留原预览。两个独立窗口分别位于 (951, 130) 与 (986, 494)，尺寸为 320 × 320 和 256 × 256。角色均为仓库原创 Lumi。短片使用逐帧定位采集的 80 帧画面，按 25 FPS 编排并循环三遍。左侧预览区域的像素不变，两个桌宠在相邻帧均有变化。此录制不代表虚拟机实时性能。
- Windows 用自建测试底板核对逐像素透明、半透明混色、颜色键、深色面板、透明度、镜像和整窗穿透。向受测窗口发送输入消息，确认点选身体、拖动、锁定位置、滚轮缩放和中右键操作。30 轮反复创建、切换与关闭后，测试进程的 GDI 和 USER 句柄数量均回到起点，没有残留窗口线程。
- HEDT 同时运行两只 320 × 320 桌宠，目标 60 FPS。预热后每段计时约两秒，两只都约 60 FPS。隐藏 Live2D 后它的出帧数为零，Spine 仍约 60 FPS。独立检查主界面最小化时，0.75 秒内预览从优化前的 45 帧降至 0 帧，桌宠仍有 45 帧。测的是应用确认的帧数，不能据此保证其他模型、显卡或网络下的合成帧率。
- Linux 无合成器环境中，直接读取 X11 的实际可见区域和输入轮廓，192 × 192 时均为 13,831 个像素，镜像并缩放到 288 × 288 后测得 31,556 个输入像素。隐藏后两种区域均为空。另将两个 240 × 240 的窗口叠放，经虚拟桌面的测试指针依次点中上层、开启穿透后的下层和关闭穿透后的上层。右键仅关闭最上层。这个额外测试的驱动没有打入库。
- 早期测试遇到 GTK 隐藏启动后窗口没有映射、关闭时绘制线程仍在工作，以及自动化销毁窗口后重复触发关闭的问题。窗口现在等待映射，主界面在退出前让空画面替换最后的纹理，并使用统一关闭入口。调整后连续三轮完整桌宠场景的 15 个客户端退出码均为 0。`scripts/tools/check_pet.py` 单独检查每个桌面客户端的返回码。
- 实测 Live2D 49 个 ArtMesh 的模型和 Spine 3.8 二进制骨骼的 84 个插槽。覆盖独立实例、待机与互动往返、视线控制、暂停时的命中查询、皮肤切换和生命周期回收。连续点按后恢复指定循环另有固定输入的 SDK 替身测试。外部素材没有进入样例或归档。

### 安装和边界

- 临时 venv 从 0.5.0 升级通用 wheel。在 `python -I` 下不安装 flet-desktop、flet-web、OpenGL、NumPy 和动画 SDK，七种轻量动画均能通过 Windows 原生窗口播放。添加模型依赖和独立运行时后验证 Live2D、Spine 分别双开，卸载运行时后仍能读取 Spine JSON。
- 核对主包和运行时无共同文件，检查官方 Rive 扩展安装顺序、旧版修复、源码构建及卸载。ruff、mypy 与 `twine check --strict` 均通过。类型检查覆盖 46 个源码模块，分别选择 Windows、Linux、Darwin 目标，并对外部调用和文档示例进行检查。桌宠文档的示例在干净的已安装环境运行。
- Windows 便携版检查启动、实际桌宠控制和 14 个动态画面。核对窗口程序中的 Python 文件，校验通用包、运行时、源码包、Studio、离线包和静态站点。自有代码尚未选定许可证，Studio 的 Flutter 与 Rive 二进制仍含工程路径。见[分发检查](distribution.md)。
- 暂未验证 Apple Silicon 真机上的 0.6.0、Intel Mac、Linux ARM64、原生 Wayland、不同缩放比例的物理多显示器或长时间睡眠唤醒。在 macOS 执行 `bash scripts/tools/verify_mac.sh` 可一并检查独立窗口。

## 0.5.0 模型结构与网页 · 本地预览

2026-12-13，HEDT，模型结构基于本地提交 `06b6ffc`，下表包含后续网页支持。见[模型查询](../guide/inspection.md)和[网页接入](../guide/web.md)。此版本尚未推送，也未在新的 GitHub Actions 或 Mac 实机上运行。

| 运行环境 | pytest | 额外验证 |
| --- | --- | --- |
| Windows x64，CPython 3.11.18 / 3.12.16 / 3.13.18 / 3.14.11 | 各 179 通过 | 每套环境均检查双模型、重挂载、错误恢复和 14 个动态画面 |
| Windows，lite 和 minimum | 各 137 通过，42 跳过 | 基础包读取 JSON、显示信息和构造检查面板。跳过项需要可选运行时或外部模型 |
| Debian 12 x86_64，QEMU / Xvfb / Mesa，CPython 3.11 | 177 通过，2 跳过 | 从离线缓存重编译四个 Spine 版本。两项独立 Core 与大模型检查仅在 Windows 执行 |

### 结构与交互

- 内置 Lumi 在 3.8、4.0、4.1、4.2 四种导出版本上的静态 JSON、脱离图集的原生读取和实际加载结果一致，均为 19 根骨骼、18 个插槽和 36 条皮肤附件记录。测试还覆盖父子关系、动画改变绘制顺序、空附件、裁剪、实际网格、像素坐标和可逆显隐。
- 一份实际 3.8 二进制骨架独立放置在无图集与贴图的目录中，得到 76 根骨骼、84 个插槽和 81 条附件。另在未安装 NumPy、OpenGL、GLFW 或 live2d-py 的 venv 中，使用主包和运行时读取独立骨架。显式提供本地 Core 时也能读取独立 `.moc3`。
- 通过本地 Cubism Core 只读检查 7 份 V3+ 模型，合计 3,052 个 ArtMesh、490 个 Part 和 105 个带遮罩的网格。验证 ID 关联、父级、遮罩引用与 JSON 往返。另以带显示信息的文件核对部件名称和参数名称。没有向仓库添加这些模型或 Core。
- 真实 Live2D 样例验证了 49 个网格且没有 Part 的情况。另一份 608 网格、99 部件的样例用于检查部件显隐和原透明度恢复。未使用 Core 的默认路径保留未知的父级和顺序。
- 实际 Flet 窗口验证搜索定位、骨骼与网格叠加、隐藏整条分支、点击画面反选、单独读取文件不替换当前播放器。剪贴板按钮使用替代服务验证复制的 ID，不触碰测试机剪贴板。
- Linux 在移除 DISPLAY 和 WAYLAND_DISPLAY 的子进程中成功读取外部 Spine 与 Live2D 清单。正常桌面测试中，修复取消信号早于资源清理完成导致的退出竞态后，连续两轮窗口验收通过。13 项画廊检查通过。Debian 12 预编译客户端缺少 Rive 扩展，未运行该项。QEMU 下切换 Live2D 首次超出 20 秒，Studio 检查改用与其他窗口测试一致的 `FLET_ANIM_TEST_TIMEOUT` 环境变量，设为 110 秒后通过，默认值仍为 20 秒。

### 网页与安装实测

[运行示例和浏览器检查命令](../guide/web.md)。动态服务使用 Flet 1.1.4、flet-web 1.1.4 与 CPython。静态演示使用 Flutter Web、Pyodide 314.0.7 及浏览器版 Pillow 12.2.0。以下为 Windows 上的 Playwright 实测。

| 浏览器 | 动态网页 | 预渲染静态站点 |
| --- | --- | --- |
| Chrome 158.0.8127.109 | 13 项通过 | 断网交互通过 |
| Edge 159.0.4402.55 | 13 项通过 | 断网交互通过 |
| Playwright Firefox 162.0 | 13 项通过 | 断网交互通过 |
| Playwright WebKit 27.2 | 13 项通过 | 断网交互通过 |

- 动态页切换 11 个内置示例和两份本地模型。测试了 PNG 和 WebP、真实鼠标点选、窄屏坐标、暂停、隐藏和恢复、两个同时连接的页面、整页重载与仅重连 WebSocket。通过模拟浏览器可见性事件验证隐藏时停帧，窄屏使用 390 像素视口。逐项检查已替换控件能否回收。没有把 WebKit 构建等同于 Safari 或手机真机。
- 在独立 venv 安装通用 wheel、配套运行时和网页依赖，不安装 flet-desktop。用 `python -I` 从源码目录外运行指南示例和完整网页，并检查浏览器像素变化、进程回收和退出。另建 Python 3.14.11 环境，仅安装通用 wheel、Flet Web 和测试驱动，不安装桌面、原生后端或 NumPy。网页自动选择 GIF，浏览器截图有变化，服务正常退出。
- 由 Debian 12 虚拟机运行服务，Windows Chrome 经本机回环转发接收 46 帧 PNG，完成点选身体、选择骨骼、切换 Live2D、切换二进制 Spine 及查询姿势。关闭页面后虚拟机报告零个渲染子进程，再退出服务。此项只验证本机虚拟网络，未评估公网延迟或多用户容量。
- 在一个网页会话连续切换 16 次 GIF 的初始复现中发现 17 个残留数据通道。修复后，100 次切换的每一步都只保留当前通道。移除最后一个控件后通道数为 0，旧控件全部可回收。另有 Windows 浏览器在最后一帧发送时突然关闭的场景。只调整事件循环时，10 轮中有 2 轮等待帧确认超时。使用 `run_web` 和断线处理后连续 12 轮正常退出。
- 静态测试解压最终 ZIP，在加载页面后禁用浏览器网络，检查播放、暂停、拖动、选骨骼、搜索和继续播放。另在 Pyodide 中直接运行七类轻量格式，分别验证两帧非空且不同。对本地 Live2D 和 Spine 另行生成各 24 帧的临时预览，分别核对默认省略结构和显式添加结构的结果。演示 ZIP 只使用原创示例。
- Rive 独立测试使用 Chrome、CanvasKit、仅包含原创示例的站点资源目录和本地缓存的官方 WebAssembly 引擎。浏览器截图验证播放、暂停和重启。自动渲染模式曾显示灰块，CanvasKit 下 Flet 的控件截图可能完全透明。此项没有计入上表的 13 项，也没有把 Rive 引擎装入静态站点。

同一台主机 384 × 384 画面编码微测。每一组连续 40 帧，记录单帧编码时间和字节数的中位数，不计网络和客户端解码。WebP 使用质量 85，透明通道逐字节与输入一致。各组在连续播放时采样，所处姿势会有差异。

| 模型 | PNG 等级 3 | WebP |
| --- | ---: | ---: |
| Lumi | 67,802 B · 2.58 ms | 23,993 B · 7.16 ms |
| Live2D | 52,826 B · 2.58 ms | 14,271 B · 5.98 ms |
| Spine 二进制 | 79,054 B · 2.61 ms | 16,986 B · 5.04 ms |

Chrome 上的 Lumi 动态页面还实测到平均每帧约 67 KB 的 PNG 或 25 KB 的 WebP 载荷。原始预乘 RGBA 单帧为 589,824 字节。这些数据只用于选型，实际效果随尺寸、帧率和画面细节变化。

### 安装与性能

- 使用全新环境验证旧版 0.4 运行时仍能播放，诊断显示 `structure_queries=false`。升级配套 wheel 后该能力变为 true。旧运行时收到不支持的读取请求后还能继续绘制。
- 以 mypy 检查 39 个源码模块及外部调用方。在独立环境中运行中英文 README、API、安装与结构文档示例。对主 wheel、运行时 wheel 和源码包执行 `twine check --strict`。Windows Studio 的独立运行检查覆盖 12 个内置样例和两份外部模型。
- 主机短时测量使用 512 × 512 的单个模型离屏会话。Spine 3.8 具有 84 个插槽，Live2D 具有 608 个网格。普通绘制各 500 帧，单个图层线框各 150 帧，另外各读取 8 次姿势。下表为中位数，不含桌面合成与首次加载。

| 后端 | 普通绘制 | 线框开启 | 单次读取姿势 |
| --- | ---: | ---: | ---: |
| Spine | 1.55 ms | 2.53 ms | 2.15 ms |
| Live2D | 2.07 ms | 3.42 ms | 7.13 ms |

上述数值只用于说明按需查询的开销。未覆盖所有二进制导出版本的实际模型、Live2D 旧版 `.moc`、macOS / Linux 的独立 Core 或完整编辑器功能。用户模型和运行时各自适用的授权要求仍见[分发说明](distribution.md)。

## 0.4.0 本地开发预览

2026-12-13，HEDT，基于 [2797003](https://github.com/Moeary/flet-anim/commit/27970034f292194d5c65789c9cafd27bf30ebcd9) 的本地工作区。此轮没有向 GitHub 提交、推送或触发远端 CI。下方 Mac 真机和三平台 CI 数据均属于 0.3。

### 本轮实测

| 环境 | 测试 | 桌面 |
| --- | --- | --- |
| Windows x64，CPython 3.11.18 | 124 通过 | 14/14 |
| Windows x64，CPython 3.12.16 | 124 通过 | 14/14 |
| Windows x64，CPython 3.13.18 | 124 通过 | 14/14 |
| Windows x64，CPython 3.14.11 | 124 通过 | 14/14 |
| Windows，Pixi lite，Python 3.13 | 97 通过，27 项依赖可选后端的检查跳过 | 另用干净环境运行基础示例 |
| Windows，Pixi minimum，Python 3.11，Pillow 11.0.0 | 97 通过，27 项跳过 | 独立 venv 安装 wheel 也复验通过 |
| Debian 12 x86_64 本地 QEMU，Python 3.11，Xvfb 和 Mesa llvmpipe | 124 通过 | 11 个内置示例和两份自有模型通过。Debian 客户端缺少 Rive，已确认预检报告该限制 |

四个 Windows 环境均使用 Pixi 0.86.0、Flet 1.1.4。桌面检查包含 12 个内置动画和本地 Live2D、Spine 3.8 二进制模型。Debian 在虚拟机内构建主包、sdist 和 `linux_x86_64` 运行时 wheel，将它们安装至隔离目录，移除运行时路径覆盖，在安装后进行检查。Linux 在客体系统内从缓存源码重新编译 Spine 4.2，复用已校验的其他三个 ABI 2 运行时。另用 softpipe 和本地兼容绑定验证 Live2D。关闭 Flet 测试窗口时，Linux 客户端仍有 Flutter 引擎移除视图的警告，测试正常结束且没有残留播放器子进程。

### 安装和升级

1. pip 26.2.2 复现 0.3 同名 wheel 问题。对 Windows、macOS arm64 和 Linux x64 进行目标平台解析时，0.3 选中平台包，0.4 默认安装只选通用包。后三项为解析测试，不能代替对应系统实机运行。
2. 0.3 和 flet-rive 1.1.4 共有 4 个 Flutter 文件，两种安装顺序都能复现卸载破坏。0.4 重新验证双向安装、强制重装、分别卸载及 Spine 运行时的独立移除。Windows 完整客户端在只保留任意一方时都能播放 Orbit。
3. 使用 pip 正常升级旧版，无论原先是否已安装 flet-rive，都观察到旧 RECORD 删除扩展文件而 `pip check` 仍通过。新诊断识别出 `rive_extension_damaged`，按[迁移说明](../guide/installation.md)重装官方包后，文件、扩展注册和依赖检查通过。
4. 通用包、Windows 运行时和 sdist 通过 Twine 7.0.0 严格检查。在隔离构建中从 sdist 还原的通用 wheel 与直接生成的通用 wheel 同 SHA-256。分别从源代码缓存编译和从独立运行时 wheel 加载四个 Spine 版本，两种路径都完成了 14 项客户端画面检查。
5. mypy 2.4.1 使用 `--check-untyped-defs --follow-imports=silent` 检查 30 个库源文件和独立调用方。验证中英文 README 的 4 个桌面示例，包括实际调用按钮和检查状态，同时运行 API 和安装文档的 4 段 Python 示例。Live2D 文档片段验证构造和命令，不含用户模型。
6. Windows 的 Flet 构建检查实际生成的 Dart 文件只注册一次 Rive，确认四个 Spine 运行时、上游版权文件和 Flutter 通知均保留。单独测试 GIF、APNG 和 WebP 透明边界、dotLottie 默认动画与嵌套图片。
7. 在独立的 Python 3.11 和 Pillow 11.0.0 环境复现 3 项 GIF 导出失败。固定透明调色板索引后，最低依赖与当前依赖都通过了透明背景和帧处置检查。检查主包、四套本地桥接库与 Studio 的路径信息，结果见[分发说明](distribution.md)。

### 生命周期与性能

- 同一控件以约 68 ms 间隔重载 16 次。修正前最多同时存在 4 个渲染进程，修正后为 1。重挂载、隐藏和显示、失败重试后继续出帧。暂停时隐藏并显示，前后截图一致。
- 30 轮并行 Live2D、Spine、Lottie 会话，轮流执行正常关闭、启动时取消和绘制时取消，共 90 个会话。每轮结束活跃子进程为 0。此检查不等于长期无泄漏证明。
- 以每秒 60 次并发驱动本地 Live2D V3 和 Spine 3.8，每路 512 × 512、9,000 帧。耗时约 150 秒，双模型往返中位数 3.404 ms、P95 3.789 ms、P99 4.124 ms，最大值 6.112 ms，结束时残留 0 个工作进程。另测 Studio 在 518 × 518 下客户端确认约 60.0 FPS。模型不同，本次往返数据不用于推断与 0.3 的性能差异。

```powershell
pixi install --locked --all
pixi run --locked native
pixi run --locked matrix --desktop
pixi run --locked -e lite python -m pytest -q
pixi run --locked -e quality release-check
pixi run --locked verify --parallel --pace 60 --frames 9000 --size 512
```

需在当前测试会话设置 `LIVE2D_MODEL`、`SPINE_MODEL` 和可选的 `SPINE_ATLAS` 才会复现自有模型检查。旧版迁移另传 `--previous` 和可信的 0.3.0 wheel 路径给 `release-check`。该任务只做本地检查，需要支持 Rive 的完整 Flet 桌面客户端。

### 未验证范围

0.4 无新版 Mac 运行结论。使用先前 CI 的四个 Mac arm64 动态库验证了架构和最低系统版本读取，并用模拟文件测试标签不匹配被拒绝。待验证实机 SDK 兼容构建、Retina 交互、带遮罩的 Live2D、外部 Spine 骨骼、Intel Mac、Linux ARM、纯 Wayland、跨发行版二进制可移植性。另需确认[授权与分发](distribution.md)后才能决定公开测试的范围。

## 0.3.0 Mac 真机反馈

以下是使用者在提交 [2797003](https://github.com/Moeary/flet-anim/commit/27970034f292194d5c65789c9cafd27bf30ebcd9) 上完成的测试。它与托管 CI、HEDT 本地复验分别记录。此处数据不能当作 0.4 真机验收。

- Apple M5，macOS 26.6 arm64，Homebrew Pixi 0.86.0，CPython 3.13.18，CMake 3.31.10，Flet 1.1.4。Pixi 0.84.0 无法解析 `subdir`，升级后锁文件、lint 和 `bash scripts/tools/verify_mac.sh` 通过。
- pytest 93 项通过，2 项外部模型跳过。重挂载、错误恢复、完整桌面画廊 12/12 通过。四套 Spine 和 Live2D 本地构建均为 arm64。Spine 使用 OpenGL 4.1 Metal，Live2D 使用 2.1 Metal / EXT。Live2D SDK 和帧缓冲通过，尚未验证真机上的实际 Live2D 模型、遮罩、Retina 及外部 Spine 二进制。
- Studio 换肤、暂停定位和重载通过。Lumi 在 518 × 518 的客户端确认速率为 60.0 FPS。Spine 4.2 在 512 × 512 下预热后测量 180 帧，往返中位数为 0.43 ms，P95 为 0.74 ms，不含 Flet 合成。
- 在仓库外的独立 venv 以 `python -I` 验证基础安装。Aseprite、DragonBones、图集、序列、GIF、WebP 和 APNG 均有两帧非空、变化且无渲染子进程。通用 wheel、Mac arm64 wheel、源码包均通过 `twine check --strict`。
- 这次真机反馈发现了 Rive 文件归属冲突、同名平台 wheel 抢占基础安装、静态判断和实际探测差异、SDK 日志混入 JSON、README 类型错误。0.4 将这些问题纳入安装和接口测试。

## 0.3.0 桌面验收

### 三平台构建与安装

[同一份源码的 Desktop CI](https://github.com/Moeary/flet-anim/actions/runs/48991460252) 验证提交 [2ecacc8](https://github.com/Moeary/flet-anim/commit/2ecacc806943b92f443dfc6bba1d73c70ac16ecd)。每个系统先构建四个 Spine 运行时和平台 wheel，然后安装 wheel，清空构建缓存的路径覆盖，启动真实 Flet 桌面客户端。

| 平台与运行记录 | 图形环境 | pytest | 挂载、错误恢复 | 画廊像素检查 |
| --- | --- | --- | --- | --- |
| [Windows Server 2025 x64](https://github.com/Moeary/flet-anim/actions/runs/48991460252/job/150686753882) | Mesa llvmpipe，OpenGL 4.6 | 93 通过，2 跳过 | 通过 | 12/12 |
| [Ubuntu 24.04 x64](https://github.com/Moeary/flet-anim/actions/runs/48991460252/job/150686754329) | Xvfb、Mesa llvmpipe，OpenGL 4.5 | 93 通过，2 跳过 | 通过 | 12/12 |
| [macOS 26.7.3 arm64](https://github.com/Moeary/flet-anim/actions/runs/48991460252/job/150686754117) | Apple Software Renderer，CGL 2.1 和 4.1 | 93 通过，2 跳过 | 通过 | 12/12 |

- 三套 CI 都使用 CPython 3.13 和 Flet 1.1.4。跳过的是外部 Live2D 模型和外部 Spine 骨骼测试。Live2D 实际通过了 SDK 和图形上下文初始化、帧缓冲清除和像素读回。CI 中的 Spine 使用自制骨骼做真实渲染。
- macOS 另以 Pixi 0.86.0、Python 3.13.18 和 CMake 3.31.10 跑通 `bash scripts/tools/verify_mac.sh`，随后在另一套 Python 3.13.17 环境独立安装 arm64 wheel 并复验。尚需在 Mac 实机以自有素材验证硬件显卡、Retina 和 Live2D 遮罩。
- 已下载并核对这次 CI 的三份归档 SHA-256。检查 wheel 内源文件、12 个原生库的架构、动态依赖和相邻许可文件。Mac 的四个 Spine 库均为 arm64，最低系统版本 14.0。Live2D 另走[本机构建](../guide/platforms.md)，不随 wheel 分发。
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

[画廊测试](../../examples/gallery_check.py) 实际启动 Flet 桌面客户端。它依次载入 12 个内置样例、外部 Live2D 和 Spine 二进制样例，截取不同时间或变换状态的画面。比较时裁掉侧栏、时间及 FPS 标签，要求模型区域内有足够的像素发生变化。用户素材截图仅在内存中比较。画面检查证明控件能显示和变化，不能证明每个像素与原始编辑器一致。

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
