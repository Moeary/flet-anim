# 发布流程

[Release 工作流](https://github.com/Moeary/flet-anim/actions/workflows/release.yml)只发布通用主包 `flet-anim` 的 wheel 和源码包。Spine 运行时、Studio 和离线开发包不在其中，原因见[分发与授权](distribution.md)。

## 首次设置

发布使用 PyPI 的 [Trusted Publishing](https://docs.pypi.org/trusted-publishers/)，仓库不保存令牌。用 PyPI 账号在[待发布项目](https://pypi.org/manage/account/publishing/)中添加一项。[TestPyPI](https://test.pypi.org/manage/account/publishing/) 使用独立账号，需要另加一项。

| 字段 | PyPI | TestPyPI |
| --- | --- | --- |
| PyPI Project Name | `flet-anim` | `flet-anim` |
| Owner | `Moeary` | `Moeary` |
| Repository name | `flet-anim` | `flet-anim` |
| Workflow name | `release.yml` | `release.yml` |
| Environment name | `pypi` | `testpypi` |

## 每次发布

1. 修改版本号，以下四处保持一致：`pyproject.toml`、`runtime/pyproject.toml`、`pixi.toml` 和 `src/flet_anim/__init__.py`。文档中的版本号一并更新。
2. 在 `CHANGELOG.md` 顶部写好 `## 版本号 · 标题` 一节。它会成为 GitHub Release 的说明。
3. 改过示例时，按[开发说明](development.md)重新固定提交。
4. 在本机检查，再推送到 `main`，等待 [Desktop 工作流](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml)通过。只改文档的提交不会自动触发它，需要手动运行。

   ```bash
   pixi run --locked lint
   pixi run --locked test
   pixi run --locked -e quality pypi-check
   ```

5. 在 Release 工作流中选择 **Run workflow**，先发布到 TestPyPI，再从新环境试装。

   ```bash
   python -m pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ "flet-anim==0.8.0"
   ```

6. 给通过检查的提交打标签并推送。

   ```bash
   git tag v0.8.0
   git push origin v0.8.0
   ```

标签触发的流程会确认版本号、更新日志、提交位于 `main` 且 Desktop 检查已通过。随后构建并核对文件，在干净环境试装，发布到 PyPI，最后创建附带安装包和示例 ZIP 的 GitHub Release。

PyPI 不允许覆盖已有文件。发现问题时在 PyPI 上将该版本标为 yanked，修正后发布新的补丁版本。
