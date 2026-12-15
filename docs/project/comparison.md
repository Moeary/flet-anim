# 动画库对照与取舍

这个包面向 Flet 桌面应用，优先解决模型能否稳定加载、交互何时生效、卸载后能否释放资源三个问题。以下对照以公开接口和本项目实测为依据。

| 参照 | 可借鉴的设计 | FletAnim 0.8 的落实和边界 |
| --- | --- | --- |
| [Spine 动画轨道](https://esotericsoftware.com/spine-applying-animations) 与 [spine-flutter](https://en.esotericsoftware.com/spine-flutter) | 主轨排队、混合、附加轨道和固定构图 | 五个 spine-cpp 版本使用一致的轨道、事件、换装、骨骼和约束接口。用跨越过渡点的帧检查剩余时间，叠加前后对比像素。每个模型保留独立进程，尚无跨实例骨骼共享 |
| [Cubism Native Framework](https://github.com/Live2D/CubismNativeFramework)、[live2d-py](https://github.com/EasyLive2D/live2d-py) 与 [Cubism 更新顺序](https://docs.live2d.com/en/cubism-sdk-manual/model-param-updater/) | 官方的动作、表情、物理和渲染实现。后者提供了控制接口的参考 | 自己的 C 接口直接使用官方框架，Core 与 OpenGL 在运行时解析。子进程隔离，每个模型独立初始化和释放。口型可由外部强度或 WAV 音量控制，手动参数在物理之前提交。时间轴定位通过重新模拟实现 |
| [pixi-live2d-display](https://github.com/guansss/pixi-live2d-display) | 资源就绪、动作事件和指针交互 | `on_ready` 等实际首帧确认，支持命中、跟随、表情和动作事件。下一步可按加载阶段报告耗时，定位模型、贴图或上下文瓶颈 |
| [Flutter AnimationController](https://api.flutter.dev/flutter/animation/AnimationController-class.html) 与 [Flet Video](https://flet.dev/docs/controls/video/) | 生命周期、查询状态和可等待的控制操作 | `progress`、`iterations`、`on_loop`、`flush()`，隐藏时冻结、自定义低帧率时仍按真实时间推进。Flet 的帧确认和桌面实际合成有先后，分别用离屏帧和客户端截图检查 |
| [dotLottie 播放器](https://docs.lottiefiles.com/en/runtimes/distributions/react/v0.x/api-reference) 与 [Lottie Flutter](https://pub.dev/packages/lottie) | 片段、停止绘制、事件、可选缓存 | 支持标记、暂停、变速和离屏导出。主题、完整状态机、反向和任意区间播放还需要各后端单独验证 |
| [Flet Rive 绑定](https://pypi.org/project/flet-rive/1.1.4/) | Flutter 原生播放器可以直接在客户端工作 | 由官方 flet-rive 独占 Flutter 文件，本库负责 Python 控件与播放接口。Rive 保留原生状态机和画面捕获，不能承诺 Python 离屏渲染或导出 |
| [Live2DViewerEX 桌面模式](https://live2d.pavostudio.com/doc/zh-cn/pc/manual/)与[兼容模式](https://live2d.pavostudio.com/doc/zh-cn/vtuber/live-setup/) | 多个独立模型、控制面板与不同显示方式 | 选择窗口层，保留 Flet 主界面。逐像素透明与颜色键在 Windows 分开实现，提供收回及找回入口。没有接管壁纸、修改系统设置或注册全局快捷键 |

## 仍需验证的方向

1. **模型正确性**。增加获准分发的 Live2D 测试模型，逐一检验 macOS 兼容上下文上的遮罩、眨眼、透明边缘和不同像素倍率。官方样例只在本机验证，普通 CI 不会接触这些原画。
2. **常驻应用的资源成本**。保持当前单帧共享内存和模型隔离，记录多实例的进程内存、客户端确认延迟、窗口隐藏和快速切换的资源回收。只有测出明确收益后再考虑按进程共享贴图或骨骼。
3. **统一时间轴**。先在逐帧、Lottie、Spine 验证区间播放、单帧定位、暂停时切换与音频对齐，再评估物理驱动的模型。对不能精确 seek 的后端继续明确能力边界。
4. **分发和生态**。保留一个公共 Python API，Spine 原生桥接库单独构建和安装。新增格式时应同时交付路径检测、最小示例、错误恢复、确认帧和真实桌面检查。公开发布前另行确认各运行时许可、二进制来源及维护责任。
