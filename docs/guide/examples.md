# 按需获取示例

使用自己的文件时，直接传入路径即可。0.9 的通用 wheel 和源码发行包不包含演示应用、模型或媒体。桌宠窗口、动作选择器、模型检查和导出接口仍可直接导入。诊断会在临时目录中生成微型测试图。安装库、`import flet_anim`、`doctor`、`sample()` 和 `examples list` 均不会为示例访问网络。

[桌面 wheel](installation.md#安装桌面-wheel) 内置全部 12 种示例素材，示例脚本按需获取。可以直接使用 `anim.sample()` 或 `python -m flet_anim play --sample spine`。默认先读取本地缓存，缺少入口文件时使用包内副本。`examples list` 的 `bundled` 表示当前使用包内素材。显式指定 `root=`、`--root` 或 `FLET_ANIM_EXAMPLES` 后只查询指定目录。执行 `fetch` 时，若未指定本地来源，随包已有的文件会经过校验并复制到目标目录。

## 从示例 ZIP 或本地源码开始

在 [GitHub Releases](https://github.com/Moeary/flet-anim/releases) 选择与安装版本一致的示例 ZIP 和 `.zip.sha256` 校验文件。下文假设把这两个文件放在 `dist/` 中。使用 `python -m pip hash ./dist/FletAnim-Examples-0.9.0.zip` 计算 SHA-256 并与校验文件比对。ZIP 根目录附有 `LICENSE` 和 `SOURCE.txt`，示例程序位于 `examples/` 下。若只需一个组件，可以跳到[从 GitHub 获取指定组件](#从-github-获取指定组件)。

从源码检出目录运行 `pixi run --locked actions` 可直接打开[动作浏览器](actions.md)。若只拿到 wheel，请先[安装所需后端](installation.md)，再选择以下任一来源。

```bash
python -m flet_anim examples list
python -m flet_anim examples fetch actions --source ./dist/FletAnim-Examples-0.9.0.zip
python -m flet_anim examples run actions
```

命令中的 `--source` 也可指向仓库根目录、`examples` 目录或与本版本相符的 GitHub 源码 ZIP。仓库根目录下可用 `--source .`。该选项只读取本地文件。要在其他机器上离线使用，先在源码环境执行 `pixi run --locked examples-zip`，把生成的 ZIP 与需要的安装包分开携带。

## 从 GitHub 获取指定组件

不指定来源时，随包提供的示例素材从本地复制，其余文件从公开的 [GitHub 仓库](https://github.com/Moeary/flet-anim)匿名读取固定提交中的文件，无需登录。

```bash
python -m flet_anim examples fetch minimal
python -m flet_anim examples run minimal ./character.model3.json
python -m flet_anim examples fetch actions companion
python -m flet_anim examples run actions ./skeleton.skel --atlas ./skeleton.atlas
```

Python 接口为 `anim.fetch_examples("actions")`。网络受限时可加 `--github-auth`，改由已登录的 GitHub CLI（`gh`）读取，对应参数为 `github_auth=True`，不能与 `--source` 同时使用。已缓存的完整组件无需网络。默认超时时间为每个文件 30 秒，可用 `--timeout` 指定。

在已检出的仓库中，Pixi 环境默认先找到仓库内的示例。要专门验证远端下载，可选一个空目录，并在运行时明确指定它。

```bash
pixi run --locked python -m flet_anim examples fetch actions --dest .local/demo-check
pixi run --locked python -m flet_anim examples list --root .local/demo-check
pixi run --locked python -m flet_anim examples run --root .local/demo-check actions
```

`fetch` 默认从固定提交逐个获取缺少的文件。若 GitHub 单文件服务返回 500、502、503 或 504，程序会尝试下载同一提交的源码 ZIP 一次（上限 16 MiB），只读取仍缺少的指定文件。`--source` 和 `--github-auth` 不会触发这个备用下载。

所有文件都通过大小和 SHA-256 校验后，程序才会写入目标目录。文本统一换成 LF，二进制按原始字节校验。不会执行下载的代码。已有文件若与发行版本不一致会停止，不覆盖修改。换用空的 `--dest` 目录可以保留自己的副本。缺少组件时，`run` 会提示先导入。运行前再次检查内容，只在临时目录中准备该示例需要的文件。需要改代码时请直接在副本上开发，并自行检查改动。

| 组件名 | 内容与适用场景 | 运行入口 |
| --- | --- | --- |
| `minimal` | 一个 Python 文件。用自己的 Live2D 或 Spine 模型填充动作下拉框 | `examples run minimal PATH` |
| `actions` | 动作浏览器与 Lumi。按键、名称或下标搜索，循环或播放一次，复制调用代码或整个动作表。无后端时可查看 JSON 清单 | `examples run actions [PATH]` |
| `live2d` | 仅取最小选择器、动作浏览器和伙伴程序的源码。可以直接点「打开模型」选择自己的文件 | `examples run actions [PATH]` |
| `companion` | 独立 Flet 项目，带 Lumi 和 Aseprite 样例，可召唤与管理透明窗口 | `examples run companion [PATH]` |
| `export` | 传入文件与动作序号，离屏生成 WebP 等预览 | `examples run export PATH --index 0` |
| `studio` 或 `pet` | 完整桌面画廊、结构检查、互动与布局 | `examples run studio` 或 `examples run pet` |
| `web` | 动态 Web 入口和轻量素材，另装 Flet Web。可选择本机模型 | `examples run web` |
| `static` | 静态网页构建模板 | 在完整源码中运行 `pixi run --locked web-build` |
| `spine`、`gif`、`apng`、`webp`、`sheet`、`sequence`、`aseprite`、`dragonbones`、`lottie`、`dotlottie`、`tgs`、`rive` | 单种格式的演示素材和必要的同目录文件 | `anim.sample(name)` 或 `play --sample NAME` |
| `all` | 全部示例、样例、README 和画廊测试。省略组件名执行 `fetch` 的结果相同 | 选择具体入口运行 |

命令前加 `python -m flet_anim`。桌面入口使用 `flet[desktop]==1.1.4`。Spine 示例使用 4.2 运行时。Live2D 组件不携带角色或 SDK。能读取标题与动作不能保证能渲染，请用 `validate PATH --runtime --render` 复核。只使用你有权访问且可信的模型和代码。

## 在项目中留下可编辑的副本

```bash
python -m flet_anim examples fetch actions --source . --dest ./my-examples
python -m flet_anim examples list --root ./my-examples
python -m flet_anim examples run --root ./my-examples actions
python ./my-examples/actions.py
```

Python 也能从本地目录导入。这里的示例在仓库根目录执行。

```python
import flet_anim as anim

base = anim.fetch_examples("gif", source=".", destination="my-examples")
assert anim.example_status(root=base)["components"]["gif"]["ready"]
print(anim.sample("gif", root=base))
```

- `anim.example_status()` 和 `examples list` 报告根目录、固定的 Git 提交、组件文件数、是否齐全和已改动的文件。通用包中只存校验清单，桌面包另有内置素材。
- `sample(name, root=...)` 优先使用明确指定的目录。省略时，若设有 `FLET_ANIM_EXAMPLES`，只查该目录。否则先查可编辑源码树或当前版本缓存，缺少入口时查桌面包的内置副本。仍缺少文件会报 `FileNotFoundError`。`sample()` 默认查找 Spine 示例。
- `fetch_examples()` 优先写入 `destination`、`FLET_ANIM_EXAMPLES` 或版本缓存。缓存默认位于 Windows 的 `%LOCALAPPDATA%\flet-anim`、macOS 的 `~/Library/Caches/flet-anim` 或 Linux 的 XDG 缓存目录下。可用 `FLET_ANIM_CACHE_DIR` 覆盖父目录，实际文件位于其下的 `examples/版本号`。
- 从 0.7 升级到通用包后，原来依赖示例名称的脚本和布局要先获取对应样例。自有项目可改成传入自己的资源路径。卸载主包不会删除已获取的示例和自己的修改。

## 维护示例版本

开发者先提交 `examples/` 的内容，在仓库根目录运行 `pixi run --locked pin-examples` 更新提交号与校验清单，再运行 `pixi run --locked examples-zip` 和 `pixi run --locked build`。发布前应确认固定提交可以在目标机器访问，并从干净安装验证远端获取。更换版本后应重新生成 ZIP 和主包。
