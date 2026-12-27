# Flet 网页适配

实时模型选[动态网页](https://flet.dev/docs/publish/web/dynamic-website/)。作品展示、只读清单和离线预览可选[静态网页](https://flet.dev/docs/publish/web/static-website/)。两者都使用 `import flet_anim as anim`，示例以 Flet 1.1.4 为基线。

| 能力 | 动态网页 | 静态网页 |
| --- | --- | --- |
| Python 运行位置 | 服务器或本机的 CPython | 浏览器 Web Worker 内的 Pyodide |
| Live2D、Spine | 服务器实时渲染，支持动作、皮肤、网格拾取和可逆显隐 | 在有运行时的主机预渲染为 WebP，可播放、暂停、定位 |
| 结构面板 | 同一会话可以查询当前姿势和网格 | 可读 Spine JSON、Cubism 显示信息或导出的结构清单。选择对象显示属性 |
| GIF、APNG、WebP、图集、序列帧、Aseprite、DragonBones | 服务器逐帧渲染 | 在浏览器直接播放，保留时间轴 |
| Lottie、TGS、dotLottie | 安装 `[lottie]` 后由服务器渲染 | 需要先转换为轻量动画 |
| Rive | Flutter 客户端需要公开的素材和相应 WebAssembly 引擎 | 随附静态示例没有集成该扩展 |

动态示例复用桌面端的 `MotionPlayer`、`SkinSelector`、`ParameterEditor` 和 `AnimationTimeline`。控件只持有本会话的播放器。选择相同素材的两个标签页可以各自换肤、定位和暂停。Live2D 动作声明了时长时也可定位，参数编辑器可以单独释放某个覆盖值。桌面窗口属于本机操作，浏览器会话不能调用 `summon` 或创建 `PetManager`。

## 手机触控预览

在装有[桌面 wheel](installation.md#安装桌面-wheel) 的电脑上运行以下命令。安装一次 Web 依赖后，只需运行第二条。将 `--sample spine` 换成自己的动画路径即可预览单个文件。

```bash
python -m pip install "flet[web]==1.1.4"
python -m flet_anim play --sample spine --web --port 8550
```

源码用户可直接用 `pixi run --locked -e web python -m flet_anim play --sample spine --web`。未安装 Spine 运行时时可先试 `--sample gif`。在电脑浏览器打开 `http://127.0.0.1:8550/`。结束时按 Ctrl+C。

<img src="../images/phone-preview.png" alt="手机竖屏预览，Lumi 下方为时间轴、暂停、重播、动作和皮肤选择器" width="292">

手机可任选一种连接方式。

- **Android USB** 电脑安装了 ADB、已在受信任的手机上授权 USB 调试时，可在另一个终端运行 `adb reverse tcp:8550 tcp:8550`。在手机浏览器打开 `http://127.0.0.1:8550/`。用完执行 `adb reverse --remove tcp:8550`。参见 [Android 端口转发说明](https://developer.android.com/develop/ui/views/layout/webapps/access-local-server)。
- **可信局域网** 在启动命令里加 `--host 电脑的局域网地址`，手机浏览器访问相同地址及端口。例如电脑为 `192.168.1.23` 时指定 `--host 192.168.1.23`，手机打开 `http://192.168.1.23:8550/`。该预览没有登录验证或传输加密，请勿暴露到公网。默认仅监听本机，端口依次取 `--port`、`FLET_SERVER_PORT` 或 8550。

电脑负责渲染。每个标签页有独立的播放状态，竖屏时画面和按钮上下排列，横屏有足够宽度时并排显示。点击暂停或重新播放，拖动时间轴后松手定位。动作、换装和表情按模型能力出现。单文件预览优先发送 WebP，缺少编码支持时回退到 PNG。Rive 需要单独配置公开资源，见下文。

预览不会把模型文件夹设成静态目录。启动前请在当前终端取消 `FLET_ASSETS_DIR` 和 `FLET_UPLOAD_DIR`，防止 Flet 自动公开其他目录。

## 本机启动动态网页

有 Pixi 0.86.0 及以上时从仓库根目录运行。`web` 环境包含 Flet Web 和浏览器测试驱动。播放 Lumi 需要 Spine 4.2 运行时。已经编译过时可跳过构建，缺少运行时会优先展示可播放的轻量示例。

```bash
pixi run --locked python -m flet_anim build-spine 4.2
pixi run --locked -e web web
```

浏览器访问 `http://127.0.0.1:8550/`。用 `--port` 换端口。只在启动命令里指定可信的本地模型，网页下拉框只会切换预设条目。示例不提供上传和任意路径读取。

```bash
pixi run --locked -e web web --live2d "models/actor.model3.json" --spine "models/actor.skel" --web-format webp
```

服务器需要对应的原生依赖、图形驱动和模型引用的文件。Live2D 桥接库及 Linux 的无显示 EGL 与 Xvfb 环境见[平台说明](platforms.md)。只读查询文件时不需要创建图形窗口。

![浏览器里的动态模型与结构树](../images/web.png)

## 接入自己的 Flet 应用

在独立环境里安装 Web 依赖。此处无需桌面客户端。若已安装配套的本地 Spine 4.2 运行时 wheel，可以跳过编译。

```bash
python -m pip install "flet-anim[spine]" "flet[web]==1.1.4"
python -m flet_anim build-spine 4.2
python -m flet_anim examples fetch spine
```

若使用自己的模型，可跳过最后一条，将下方的 `anim.sample("spine")` 换成自己的文件路径。将下面的代码保存成 `main.py`，用 `python main.py` 运行。每次进入 `main` 都为该页面新建播放器和面板。原生进程使用 spawn，保留主模块保护。

```python
import flet as ft
import flet_anim as anim


async def main(page: ft.Page) -> None:
    panel = anim.ModelInspector(width=310, height=520)
    player = anim.Spine(
        anim.sample("spine"),
        action=0,
        width=384,
        height=384,
        fps=24,
        web_format="webp",
        on_ready=panel.on_ready,
        on_hit=panel.on_hit,
    )
    page.add(ft.Row([player, panel], wrap=True))


if __name__ == "__main__":
    anim.run_web(main)
```

换成 `anim.Live2D` 时使用服务器上的模型设置文件，同样可以用 `action=0` 选首个动作。没有动作的模型请省略该参数。通过 `anim.list_actions(path)` 生成[完整列表](actions.md)。也可以像[完整示例](../../examples/web.py)一样，在 `on_ready` 里先处理信息，再调用 `panel.bind(player)`。已有 ASGI 项目可用 `app = anim.web_app(main)`，并在自己的服务器上挂载。两个入口按需导入 Flet Web，基础安装无需 FastAPI、Uvicorn 或浏览器驱动。

`run_web(main, host="127.0.0.1", port=None, **options)` 适合本机运行，端口默认取 `FLET_SERVER_PORT` 或 8550。服务启动后打开终端显示的地址。Windows 入口只对本次服务使用 `asyncio.SelectorEventLoop`，避开实测中 Proactor 在浏览器突然关闭连接时偶发的退出卡住。不会更改系统或其他应用的事件循环。在已有事件循环内使用 `web_app`。该入口把参数传给 `flet.fastapi.app`，默认 `no_cdn=True`。

直接调用 Flet 的 `ft.run` 也能显示这些控件。实测 Flet 1.1.4 在最后一帧写入与关闭连接同时发生时，发送任务异常可能阻止会话收到断开事件。两个库入口都处理这一顺序，依据 [ASGI 的断开约定](https://asgi.readthedocs.io/en/latest/specs/www.html#disconnected-client-send-exception)停止向已断开的浏览器写入，不拦截普通 HTTP、握手和应用异常。

### 网络与生命周期

- `AnimationView` 在远程 Flet Web 连接上将帧转成普通透明通道，再在工作线程中压缩。默认 `web_format="png"` 无损。`"webp"` 用质量 85 压缩颜色并保留透明度。桌面与 Pyodide 继续使用预乘 RGBA。Rive 有独立的客户端渲染路径。
- 每个播放器一次只等一帧确认。384 × 384 的 RGBA 帧约 590 KB。此机在不同素材上测得 PNG 约 53 至 79 KB，WebP 约 14 至 25 KB。即使是每帧 25 KB，24 FPS 仍约为每位观看者每秒 600 KB 的图像载荷。尺寸、`pixel_ratio`、帧率和往返延迟都会影响体验。测量见[验证记录](../project/verification.md)。
- 收到隐藏状态时停止推进，恢复后重置计时基准。断线由 Flet 判定。控件在渲染器活动期间每 0.5 秒检查一次连接，暂停的模型也会释放。这个间隔不包含网络层检测中断和进程退出所需的时间。
- 同一 Flet 会话重新打开图像通道时，已释放的播放器按构造参数重新创建，保持暂停或播放状态，重新触发 `on_ready`。在回调里重新应用需要持久化的动作、皮肤和显隐设置。时间、物理状态和选中项没有逐帧恢复保证。会话过期后 Flet 重新调用 `main`。
- 控件不会覆盖应用原有的 `page.on_connect` 和 `page.on_disconnect`。如果主动替换播放器，先移出页面并更新，再 `await old.wait_closed()`。连接检查、回调与重连行为针对 Flet 1.1.4 验证，升级 Flet 后请重新运行网页测试。

### 素材与 Rive

Live2D 和 Spine 的模型、贴图与 SDK 由 Python 主机读取。浏览器收到可见画面、面板列出的 ID 和属性。不要把模型目录设为公开的 `assets_dir`，也不要把原始异常、服务器路径或整份调试信息显示给访客。示例只监听本机。若日后开放给多人，还要按应用需求配置身份验证、连接数限制、WebSocket 代理和主机资源配额。每个同时播放的原生模型有独立的渲染进程。

Rive 由 Flutter 在浏览器绘制，访客可以下载对应的 `.riv`。例如在应用的 `assets/models` 下提供 `badge.riv`，使用 `anim.Rive("assets/models/badge.riv", web_asset="models/badge.riv")`。设置 `anim.run_web(main, assets_dir="assets", web_renderer=ft.WebRenderer.CANVAS_KIT)`。省略 `web_asset` 时只传本地文件名，嵌套目录需要显式指定。库不会把本地文件自动复制到公开目录。

本次 CanvasKit 验收使用了独立缓存的官方 `@rive-app/flutter-native-wasm@44.0.0`。Flet 1.1.4 的 Rive 扩展会另外请求这个引擎，`no_cdn=True` 不会为它打包依赖。默认渲染器曾显示灰块。浏览器中 `capture()` 若收到完全透明的图片会报告错误，可用浏览器截图检查实际画面。

## 构建静态预览

在原生主机上准备 Flutter、Flet CLI 和模型后端。默认 Pixi 环境已声明 CLI。构建会下载必要的工具与依赖。以下命令只生成本地文件。

```bash
pixi run --locked web-build
pixi run --locked web-preview
```

第一条命令生成 `dist/FletAnim-Web-0.9.0.zip` 及旁边的 `.zip.sha256`。第二条校验压缩包并在 `http://127.0.0.1:8551/` 提供临时静态服务。也可以解压后在含 `index.html` 的目录执行 `python -m http.server 8551 --bind 127.0.0.1`。需要 HTTP 加载资源，直接打开本地 HTML 文件不适用。首次加载后，当前页面可断网继续使用。未承诺关闭标签后离线重新打开。

![静态页面离线定位并查看骨骼属性](../images/web-static.png)

仓库中的 `scripts/tools/build_static.py` 用原生播放器导出一段动画，在独立目录中只准备 `main.py`、`preview.webp` 与可选的 `structure.json`。随后 Flet 打包通用 wheel、Pyodide、浏览器版 Pillow 等依赖。静态站点里能直接读取 Python 应用、导出的预览和放入站点的一切数据。通用 wheel 不再携带示例素材。对外使用前请检查[分发说明](../project/distribution.md)。

自选模型单独生成到命令输出的预览目录，不覆盖默认站点压缩包。默认省略模型清单。要让访客查看 ID、名称、附件路径和结构，显式加 `--include-structure`。

```bash
pixi run --locked web-build --model "models/actor.model3.json" --duration 3
pixi run --locked web-build --model "models/actor.skel" --animation idle --include-structure
```

在自己的静态项目中，构建时用 `await player.export("preview.webp", duration=3, fps=20)` 生成预览。需要树形清单时将 `player.inspect().to_dict()` 序列化为 JSON。页面端用 `anim.AnimatedImage` 播放，用 `anim.ModelStructure.from_dict(data)` 和 `anim.ModelInspector` 显示属性。完整实现见[静态页面](../../examples/static_web.py)。浏览器内直接创建 Live2D、Spine 或 rlottie 会话会得到 `requires_native_host` 诊断。Pyodide 的播放器在 Web Worker 中串行执行，适合较小的动画。

## 本地验收

```bash
pixi run --locked -e web web-test
pixi run --locked -e web out-of-view-test
pixi run --locked -e web static-test
```

动态检查需要 Lumi 的 4.2 运行时。可用环境变量 `LIVE2D_MODEL` 和 `SPINE_MODEL` 增加两种本地模型。静态检查需要先执行 `web-build`。`out-of-view-test` 检查播放器滚出列表、切走标签页或被父容器隐藏后能否恢复，不需要模型。几项检查都使用临时浏览器上下文，默认尝试已安装的 Chrome、Edge 或 Chromium。`FLET_ANIM_BROWSER` 可以指定 Chromium 系浏览器可执行文件。未安装浏览器时可以运行 `pixi run --locked -e web python -m playwright install chromium`。另可安装 Playwright 的 Firefox 或 WebKit，并分别设置 `FLET_ANIM_ENGINE=firefox` 或 `FLET_ANIM_ENGINE=webkit`。
