# FletAnim Android 动态壁纸

这是独立的 Android 播放器。系统 [WallpaperService](https://developer.android.com/reference/android/service/wallpaper/WallpaperService) 负责显示，模型由手机本地的 Cubism 或 Spine C++ 运行时直接绘制。安装后即可预览项目原创的 Lumi。无需电脑常驻、Python 环境或网络连接。

**下载前请阅读[第三方条款](../../THIRD_PARTY.md)。** 本包包含 Live2D Cubism Core、Cubism Native Framework 和 Spine Runtimes。下载、安装或使用相应组件即表示用户和开发者接受适用协议。发布或商用前还须核实模型授权、编辑器许可和运行时分发条件。也可在应用右上角查看许可协议。

## 开始使用

1. 在支持动态壁纸的 Android 设备上安装 `FletAnim-Wallpaper-0.9.0-universal-debug.apk`。这是本地测试签名包，最低 API 28，支持 `arm64-v8a` 和 `x86_64`。系统会自动选择对应架构。
2. 打开 **FletAnim**，先观察 Lumi 是否实时播放。可调整大小和高度，让角色避开桌面图标或搜索栏。
3. 点 **设为动态壁纸**，在[系统预览](https://developer.android.com/reference/android/app/WallpaperManager#ACTION_CHANGE_LIVE_WALLPAPER)中确认。可选的主屏幕与锁屏范围由系统决定。若厂商未提供直接预览，请在系统壁纸设置里找「动态壁纸」和「FletAnim」。
4. 点 **导入 ZIP** 选择自己有权使用的本地模型。首帧绘制成功后保存到应用私有目录。已在使用 FletAnim 时，回到桌面即可看到更新。点 **恢复 Lumi** 可换回内置示例。
5. 若要退出，使用系统壁纸设置换回其他壁纸。应用不会自动替换用户的系统选择。

应用和系统壁纸分别在独立进程中绘制。壁纸不可见时停止逐帧工作并释放 EGL 资源。可见时以约 24 FPS 播放。当前一次显示一个模型，采用深色底图，桌面图标和前台应用由系统绘制在上层。支持触控调整的是应用预览页，壁纸不会拦截桌面手势。

## 准备模型 ZIP

把一个完整的导出目录打成 ZIP，保留相对路径和大小写。允许外层文件夹。请只使用可信的模型包，原生运行时会解析其中的二进制数据。应用不读取压缩包之外的文件，也不请求网络或整机存储权限。

**Live2D** 需要一个 `.model3.json`、对应的 `.moc3`、纹理和引用的可选物理、姿势文件。播放时优先选择 `Idle`、`待机` 或 `待機` 组，其次选择文件名含 `idle` 的动作，再尝试第一个可用动作。支持呼吸、眨眼和物理。以下是一个目录示例。

```text
Actor/
  Actor.model3.json
  Actor.moc3
  Actor.2048/texture_00.png
  Actor.physics3.json
  motions/idle.motion3.json
```

**Spine** 支持 3.8 和 4.0 至 4.3。放入单个 `.skel`、`.skel.bytes` 或标准骨骼 `.json`，配套一份 `.atlas`、`.atlas.txt` 或 `.atlas.bytes`，以及图集引用的所有图片。读取导出版本后选择匹配的运行时。优先循环播放 `idle`，没有时选择第一个动画。

```text
Hero/
  hero.skel
  hero.atlas
  hero.png
```

ZIP 上限 96 MiB，最多 2048 个条目。累计读取上限 128 MiB，最多 32 张纹理，合计不超过 24 × 1024² 像素。大模型还可能受设备内存与 GPU 纹理尺寸限制。当前不支持加密包、多套 atlas、ViewerEX 封装、Rive 或桌面端的多角色布局。

## 从仓库构建

在开发机准备 JDK 17、Android SDK Platform 35、Build Tools 35.0.0、NDK r27c 或更新版本、Pixi 和有权使用的 [Cubism SDK for Native](https://www.live2d.com/en/sdk/download/native/) 5-r.5 或更新版本。`ANDROID_HOME` 指向 SDK，`ANDROID_NDK_HOME` 指向 NDK，`java`、`javac` 和 `keytool` 需在 PATH 中。进入仓库根目录执行以下命令。

```bash
pixi run --locked -e platforms android-wallpaper --sdk "/path/to/CubismSdkForNative-5-r.5.zip"
```

`--sdk` 也接受解压后的 SDK 或 Core 目录。可改用 `CUBISM_SDK` 环境变量。默认打包两个架构，单架构可选 `--abi arm64-v8a` 或 `--abi x86_64`。首次构建读取本地 Core 并获取项目锁定的 Framework 和 Spine 源码，缓存完整后可加 `--offline`。工具链和 SDK 不会打入 Python wheel。

构建结果在 `dist/`，同时生成 `.apk.sha256`。脚本检查 Core 可分发文件清单、ELF 架构、[16 KB 加载段对齐](https://developer.android.com/guide/practices/page-sizes)、APK 签名、运行时清单和 Lumi 内容。调试密钥保存在本项目的 `.native/android/debug.jks`。发布应用请使用自己的签名流程，保留相应许可文件。

## 验证

- 首次安装后预览 Lumi，用系统选择器应用到主屏幕。打开系统设置，再退回主屏幕，确认动画恢复。可通过 `adb shell dumpsys wallpaper` 确认组件为 `dev.fletanim.wallpaper.LiveWallpaper`。
- 分别导入本地 Live2D 与 Spine，调整大小和高度，检查旋转、熄屏及唤醒。选择无模型的 ZIP，确认提示错误且保留上一个成功模型。
- 本次验证使用 Android 15 ARM64 模拟器。x86_64 完成编译和静态检查。厂商桌面、实体设备和 Android 其他版本尚需实机测试。桌面端用法请参阅[实时壁纸](../../docs/guide/wallpaper.md)。
