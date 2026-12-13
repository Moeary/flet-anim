# FletAnim 验证记录

## 0.6.0 桌面伙伴 · 本地预览

2026-12-13，HEDT，基于 `567a84d` 开发。使用 Flet 1.1.4、Pixi 0.86.0 和本地文件。见[接入指南](pets.md)。这一版没有推送、提交上游 PR 或运行新的远端 CI。下方 Mac 真机数据属于 0.3.0。

| 本轮环境 | pytest | 窗口与打包 |
| --- | --- | --- |
| Windows x64，CPython 3.11.18 / 3.12.16 / 3.13.18 / 3.14.11 | 各 210 通过 | 每套环境均验证重挂载、错误恢复和 14 项画廊 |
| Windows，lite 与 minimum | 各 165 通过，45 跳过 | 包括无窗口的生命周期测试。跳过项需要额外运行时或外部素材 |
| Debian 12 x86_64，QEMU / Xvfb / Mesa，CPython 3.11 | 207 通过，3 跳过 | 13 项画廊，独立 Flet 客户端，X11 SHAPE 检查。跳过 Windows 像素转换和两项独立 Core 检查。预编译客户端缺少 Rive 扩展 |
| Windows Chrome 158 | 单独执行浏览器检查 | 13 个动态来源和 Pyodide 离线播放、暂停、定位、搜索通过。网页上下文拒绝召唤桌宠 |

这是分阶段记录。Windows 在增加最小化停帧后重跑了矩阵。Linux 完整套件之后另跑了更新的桌宠、Web 和 Live2D 专项。调整 Studio 关闭入口后，重新检查了可执行文件和 Linux 客户端退出码。

### 桌宠与交互

- [示例截图](pets.png)来自隔离的 1280 × 900 虚拟桌面。主界面保留原预览。两个独立窗口分别位于 (951, 130) 与 (986, 494)，尺寸为 320 × 320 和 256 × 256。角色均为仓库原创 Lumi。短片使用逐帧定位采集的 80 帧画面，按 25 FPS 编排并循环三遍。左侧预览区域的像素不变，两个桌宠在相邻帧均有变化。此录制不代表虚拟机实时性能。
- Windows 用自建测试底板核对逐像素透明、半透明混色、颜色键、深色面板、透明度、镜像和整窗穿透。向受测窗口发送输入消息，确认点选身体、拖动、锁定位置、滚轮缩放和中右键操作。30 轮反复创建、切换与关闭后，测试进程的 GDI 和 USER 句柄数量均回到起点，没有残留窗口线程。
- HEDT 同时运行两只 320 × 320 桌宠，目标 60 FPS。预热后每段计时约两秒，两只都约 60 FPS。隐藏 Live2D 后它的出帧数为零，Spine 仍约 60 FPS。独立检查主界面最小化时，0.75 秒内预览从优化前的 45 帧降至 0 帧，桌宠仍有 45 帧。测的是应用确认的帧数，不能据此保证其他模型、显卡或网络下的合成帧率。
- Linux 无合成器环境中，直接读取 X11 的实际可见区域和输入轮廓，192 × 192 时均为 13,831 个像素，镜像并缩放到 288 × 288 后测得 31,556 个输入像素。隐藏后两种区域均为空。另将两个 240 × 240 的窗口叠放，经虚拟桌面的测试指针依次点中上层、开启穿透后的下层和关闭穿透后的上层。右键仅关闭最上层。这个额外测试的驱动没有打入库。
- 早期测试遇到 GTK 隐藏启动后窗口没有映射、关闭时绘制线程仍在工作，以及自动化销毁窗口后重复触发关闭的问题。窗口现在等待映射，主界面在退出前让空画面替换最后的纹理，并使用统一关闭入口。调整后连续三轮完整桌宠场景的 15 个客户端退出码均为 0。`scripts/check_pet.py` 单独检查每个桌面客户端的返回码。
- 实测 Live2D 49 个 ArtMesh 的模型和 Spine 3.8 二进制骨骼的 84 个插槽。覆盖独立实例、待机与互动往返、视线控制、暂停时的命中查询、皮肤切换和生命周期回收。连续点按后恢复指定循环另有固定输入的 SDK 替身测试。外部素材没有进入样例或归档。

### 安装和边界

- 临时 venv 从 0.5.0 升级通用 wheel。在 `python -I` 下不安装 flet-desktop、flet-web、OpenGL、NumPy 和动画 SDK，七种轻量动画均能通过 Windows 原生窗口播放。添加模型依赖和独立运行时后验证 Live2D、Spine 分别双开，卸载运行时后仍能读取 Spine JSON。
- 核对主包和运行时无共同文件，检查官方 Rive 扩展安装顺序、旧版修复、源码构建及卸载。ruff、mypy 与 `twine check --strict` 均通过。类型检查覆盖 46 个源码模块，分别选择 Windows、Linux、Darwin 目标，并对外部调用和文档示例进行检查。桌宠文档的示例在干净的已安装环境运行。
- Windows 便携版检查启动、实际桌宠控制和 14 个动态画面。核对窗口程序中的 Python 文件，校验通用包、运行时、源码包、Studio、离线包和静态站点。自有代码尚未选定许可证，Studio 的 Flutter 与 Rive 二进制仍含工程路径。见[分发检查](distribution.md)。
- 暂未验证 Apple Silicon 真机上的 0.6.0、Intel Mac、Linux ARM64、原生 Wayland、不同缩放比例的物理多显示器或长时间睡眠唤醒。在 macOS 执行 `bash scripts/verify_mac.sh` 可一并检查独立窗口。

## 0.5.0 模型结构与网页 · 本地预览

2026-12-13，HEDT，模型结构基于本地提交 `06b6ffc`，下表包含后续网页支持。见[模型查询](inspection.md)和[网页接入](web.md)。此版本尚未推送，也未在新的 GitHub Actions 或 Mac 实机上运行。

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

[运行示例和浏览器检查命令](web.md)。动态服务使用 Flet 1.1.4、flet-web 1.1.4 与 CPython。静态演示使用 Flutter Web、Pyodide 314.0.7 及浏览器版 Pillow 12.2.0。以下为 Windows 上的 Playwright 实测。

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
3. 使用 pip 正常升级旧版，无论原先是否已安装 flet-rive，都观察到旧 RECORD 删除扩展文件而 `pip check` 仍通过。新诊断识别出 `rive_extension_damaged`，按[迁移说明](installation.md)重装官方包后，文件、扩展注册和依赖检查通过。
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

- Apple M5，macOS 26.6 arm64，Homebrew Pixi 0.86.0，CPython 3.13.18，CMake 3.31.10，Flet 1.1.4。Pixi 0.84.0 无法解析 `subdir`，升级后锁文件、lint 和 `bash scripts/verify_mac.sh` 通过。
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
