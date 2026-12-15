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

## 修改示例

安装包只记录示例的提交号和校验值。改动 `examples/` 后分两次提交。

```bash
git commit examples -m "Update examples"
pixi run --locked pin-examples
git commit src/flet_anim/_examples.json -m "Pin examples"
```

固定的提交必须留在公开历史中，合并时不要使用 squash 或 rebase。
