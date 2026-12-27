# 发布与授权检查

项目自有代码、文档和原创样例采用 [Apache-2.0](https://github.com/Moeary/flet-anim/blob/main/LICENSE)。该许可不涵盖第三方运行时、SDK 和模型。默认发布通用 wheel 和源码包。经授权的平台包可由[发布流程](releasing.md)单独加入。安装后，许可正文位于 `flet_anim-0.9.0.dist-info/licenses/LICENSE`。以下按实际产物列出需要核对的事项，不能视作法律意见。

| 产物 | 实际包含 | 对外分发前的检查 |
| --- | --- | --- |
| 通用 wheel、sdist | Python 控件、Spine 与 Live2D 的桥接源码、构建辅助代码、说明与示例校验清单。不含示例应用、角色素材、Cubism Core 或其头文件、Cubism Framework、spine-cpp 或第三方 Flutter 包 | 随附 Apache-2.0 文本。编译或使用桥接代码时另须遵守 Spine 与 Live2D 的条款。依赖项由用户另行安装 |
| 桌面 wheel | 通用包的控件、五套 Spine 桥接库、集成 Cubism Framework 的桥接库、原样复制的 Core、许可与来源说明和 12 种原创示例素材。Rive 和 rlottie-python 由 pip 安装 | 见下文。需单独核对 SDK 集成、应用类别、对最终用户的保护条款及发布许可。仅在发行者确认授权并启用平台发布后，才加入已核验的五个 wheel |
| 可选示例 | 固定提交中的源文件和原创演示素材。示例 ZIP 还附项目许可和来源说明 | 按选取范围复核源码及素材授权。校验文件来源不授予使用权 |
| Spine 运行时 wheel | 五个已链接 spine-cpp 的本地动态库，分别附上游许可和来源 | 核对开发者和集成方的许可证。面向其他开发者的运行时包与终端应用有不同用途，不直接套用成品分发结论 |
| Live2D 本地构建 | 在用户机器上由官方框架与用户自备的 SDK 编译，Core 动态库原样复制。单独保存在环境或工作区缓存，附许可文本与 `source.txt` | 核对所用 SDK 的 `RedistributableFiles.txt`。通用包不会收集本地 SDK |
| Studio | 嵌入 Python、Flutter、Spine、Live2D、Rive、rlottie、演示素材和其他本机组件 | 复核所有打包依赖的许可、告知、源码获取或替换要求，并确认任意模型加载功能属于哪类应用 |
| 动态网页 | Python 主机运行模型。浏览器接收画面、控件和可见的结构数据。Rive 会下载站点公开的资源 | 检查服务端 SDK 使用条件、图像和元数据展示权、访问权限和并发限制 |
| 静态网页示例 | Flutter Web、Pyodide、WebAssembly 依赖、不含示例媒体的通用 Python 包、单独导出的 WebP 预览和可选模型结构。未嵌入桌面渲染 SDK | 浏览器可以读取打包文件。复核生成内容、第三方运行时、字体及通知文件。自选模型的导出单独保存 |
| 离线开发包 | 主包、运行时包、第三方 wheel 和 Flet 客户端压缩包。示例另行获取 | 逐件核对开发工具和原始依赖再分发权限。能离线安装不能证明可以公开托管 |

**用户和开发者下载、安装或使用含相应运行时的桌面包，即表示接受适用的第三方协议。** 请先阅读[Cubism Core](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_cn.html)、[Cubism Framework](https://www.live2d.com/eula/live2d-open-software-license-agreement_cn.html)、[Spine Runtimes](https://esotericsoftware.com/spine-runtimes-license) 和 [Spine Editor 第 2 条](https://esotericsoftware.com/spine-editor-license)。如不同意，请勿获取或使用相应组件。开发者仍须自行取得所需的编辑器许可和发布许可。仅下载不含这些组件的通用包时，无需确认 SDK 协议。

## 跨平台编译依赖

Windows x64 和 manylinux 产物使用 Zig 0.14.1 工具链。`flet_anim/_runtimes/licenses/` 保留 Zig、libc++、libc++abi、libunwind 的声明，Windows 另附 MinGW-w64 声明。编译工具只用于构建。Linux ARM64 使用 SDK 的 `dll/experimental/linux/arm64` 条目，仍须逐项核对该版本的分发清单。

## Windows 本机构建的路径信息

本地 Studio 使用锁定依赖的 wheel 目录和具名安装，不携带本机 wheel 的 `direct_url.json`、构建机专用脚本启动器或预编译应用字节码。Python 源码随 Studio 安装。检查本轮构建时，Flutter 的 `data/app.so` 和 `rive_native_plugin.dll` 内各保留一处构建工程路径。主包和当前 Windows 运行时另行扫描，未发现对应路径。对外提供 Studio 前，需在没有个人目录信息的干净构建环境中重建并检查最终产物。

## Spine

[运行时协议](https://esotericsoftware.com/spine-runtimes-license)和[编辑器协议第 2 条](https://esotericsoftware.com/spine-editor-license)涉及不同的使用和分发情形。第 2.4 条特别提到通过 SDK 或软件库创建、修改包含运行时的应用的开发者。应分别核对集成者、下游开发者和终端产品的条件，包括有效的编辑器许可、产品所增加的主要功能、避免替代编辑器，以及保留版权和许可文本。独立运行时 wheel 的外发方式尚未确认，发布前宜取得权利方针对该交付形态的说明。

构建器按提交和 SHA-256 固定五份源码。各版本随附的协议标注不同年份（3.8 与 4.0 为 2019 年，4.1 为 2023 年，4.2 为 2025 年，4.3 为 2026 年），不得用一份通用许可证覆盖历史文本。每个原生库旁都附有 `LICENSE.spine-runtimes` 和 `source.txt`。

## Live2D

桥接库包含 [Cubism Native Framework](https://github.com/Live2D/CubismNativeFramework)，适用 [Live2D 开放软件协议](https://www.live2d.com/eula/live2d-open-software-license-agreement_cn.html)。[Cubism Core](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) 适用[专有软件协议](https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_cn.html)。两者都不属于本库的 Apache-2.0 授权。桌面 wheel 仅含运行所需的二进制文件和对应说明，不含 SDK 压缩包、Core 头文件或 Live2D 模型。

两份协议开头都将下载、安装或使用对应软件列为接受条款的方式。新版 FletAnim 在下载说明中提供协议链接，`python -m flet_anim licenses` 也能查看。构建和播放无需再次勾选或输入确认，不会自动生成个人同意记录。授权仍由使用者与 Live2D 直接订立。下载告知不能代替开发者所需的许可，也不能单独证明已满足再分发要求。

把应用连同桥接库和 Core 发给他人之前，对照专有软件协议第 5、6 条，确认 SDK 版本、`RedistributableFiles.txt` 中允许分发的文件、下游条款和必要告知。Core 的头文件不在允许分发的名单内。应用分发 Core 时，还要让分发者和最终用户同意对它的同等保护条款（第 5.2.2 条）。上一会计年度销售额达到 1000 万日元的主体，发布应用前需要与 Live2D 签订发布许可，详见[发布规则](https://www.live2d.com/en/sdk/license/)。构建工具不改写 Core 或官方框架。

能载入任意模型的应用可能属于扩展型应用，不论规模大小，发布前都要申请并获得批准。普通 SDK 的发布规则与[扩展型应用规则](https://www.live2d.com/en/sdk/license/expandable/)不同。Studio 可载入用户选择的模型。其具体用途、面向人群和功能是否落入后者有待权利方确认，不能只依靠个人或小规模企业身份判断。未经确认不外发 Studio 或含 SDK 的离线包。

## 其他依赖与素材

官方 [Flet Rive](https://pypi.org/project/flet-rive/1.1.4/) 独占 Flutter 扩展文件。独立打包时保留 Flet、[Rive](https://pub.dev/packages/rive/license) 和 Flutter 原生组件的相关声明。rlottie-python 1.3.8 的 wheel 中包含 LGPL 2.1 文本，需同时核对 [Python 包](https://pypi.org/project/rlottie-python/1.3.8/)和[底层 rlottie](https://github.com/Samsung/rlottie/blob/master/COPYING)的版本、链接方式及第三方依赖。详见[第三方清单](../../THIRD_PARTY.md)。

私人模型、截图、SDK 源码归档、测试虚拟机和离线安装包均不应随源代码仓库上传。Desktop 工作流只做验证。Release 工作流在 GitHub Release 中另附示例 ZIP 和对应的 SHA-256 校验文件。
