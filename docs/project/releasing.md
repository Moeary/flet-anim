# 发布到 PyPI

[Release 工作流](https://github.com/Moeary/flet-anim/actions/workflows/release.yml)使用 [Trusted Publishing](https://docs.pypi.org/trusted-publishers/)，无需在仓库中保存 PyPI 令牌。开始前先确认触发方式。

| 操作 | 结果 |
| --- | --- |
| 在本机执行 `pixi run --locked -e quality pypi-check` | 检查主包并将 wheel 和源码包放入 `dist/pypi/0.9.0/`，不上传 |
| 在 GitHub Actions 手动运行 **Release**，选择 `main` | 默认上传到 **TestPyPI**。取消勾选 `publish_testpypi` 时只构建和验收，产物保存在这次运行的附件中 |
| 向仓库推送 `v0.9.0` 这样的版本标签 | 检查版本与 CI，等待正式环境审核，上传到 **PyPI**，随后创建 GitHub Release |

默认发布通用 wheel、源码包，GitHub Release 另附示例 ZIP 和校验文件。满足下方条件时，可附加五个与通用包同名、同版本的桌面 wheel。独立 Spine 包、SDK 存档、Studio 和离线开发包不在发布目录内。不要上传整个 `dist/`。

## 可选的平台包发布

确认[第三方授权及下游分发条件](distribution.md)后，维护者可在仓库设置中配置以下值。安装应用的用户不需要设置它们。

| 名称 | 类型 | 用途 |
| --- | --- | --- |
| `CUBISM_LICENSE_ACCEPTED` | Actions 变量 | `true` 启用 SDK 检查 |
| `CUBISM_SDK_URL` | Actions 密钥 | 获准用于构建的 Cubism SDK ZIP 的 HTTPS 地址。可使用限时链接，避免公开存放 SDK |
| `CUBISM_SDK_SHA256` | Actions 变量 | 预先核对的 ZIP SHA-256，64 位小写十六进制 |
| `FLET_ANIM_RELEASE_PLATFORMS` | Actions 变量 | 确认允许分发平台包后设为 `true`。未启用时沿用通用包流程 |

启用后，Release 在 macOS 26 上构建全部平台包，只将 `platform-check --stage` 核验的五个 wheel 加入 `release/pypi/`，连同通用 wheel 和源码包共七个文件。Windows、Linux x86_64 / ARM64、macOS Apple Silicon / Intel 的独立任务下载同一批产物，按包名安装、打开 Flet 窗口进行播放和重载测试，最后卸载。缺少 SDK、哈希不符、平台选错或任一测试失败都会阻止上传。`desktop.yml` 也可在受信任的运行中使用相同 SDK，拉取请求不接收下载密钥。

首次引入平台包请使用新版本号，避免现有通用包继续被判定为已安装。下文的 0.9.0 是命令示例，已有公开文件不能覆盖。

## 首次设置

1. 分别注册 [PyPI](https://pypi.org/account/register/) 与 [TestPyPI](https://test.pypi.org/account/register/)，在各自的邮件中验证邮箱。两个站点的账号独立。
2. 按[双因素认证说明](https://docs.pypi.org/your-account/two-factor-authentication/)生成、保存并验证恢复码，再设置安全密钥或身份验证器。不要将恢复码、验证码或密钥写进项目。
3. 若项目尚未创建，在 [PyPI 发布设置](https://pypi.org/manage/account/publishing/)和 [TestPyPI 发布设置](https://test.pypi.org/manage/account/publishing/)中分别选择 GitHub，按下表添加待发布项目。若已有项目，在该项目的 Publishing 设置中核对发布者。

| 字段 | PyPI | TestPyPI |
| --- | --- | --- |
| PyPI Project Name | `flet-anim` | `flet-anim` |
| Owner | `Moeary` | `Moeary` |
| Repository name | `flet-anim` | `flet-anim` |
| Workflow name | `release.yml` | `release.yml` |
| Environment name | `pypi` | `testpypi` |

[待发布项目](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)不会预留包名。首次成功发布后，该站点的待发布项目将转为正式项目。两个站点要分别检查。

在仓库的 **Settings → Environments** 核对 `testpypi` 和 `pypi`。正式环境只允许 `v*` 标签，当前配置了一名审核人。若工作流文件名、仓库名称或环境名发生变化，同步检查两个站点的发布者配置。

## 1. 准备候选提交

- 以下命令以 `0.9.0` 为例。版本号在 `pyproject.toml`、`runtime/pyproject.toml`、`pixi.toml` 和 `src/flet_anim/__init__.py` 中保持一致。同步更新文档中的文件名与命令。按 [Python 版本规范](https://packaging.python.org/en/latest/specifications/version-specifiers/#pre-releases)，`0.9.0` 为普通发行版，Beta 预发布版本号可写为 `0.9.0b1`。
- 在 `CHANGELOG.md` 顶部写好 `## 0.9.0 · 标题` 和本次改动。工作流用这一节生成 GitHub Release 说明。
- 检查 `PYPI.md`、中英文 README、[使用指南](../guide/getting-started.md)和[安装说明](../guide/installation.md)中的安装命令及可选依赖。若改过 `examples/`，按[开发说明](development.md)重新固定提交，确保公开仓库可以访问该提交。
- 在仓库根目录运行以下检查。最后一条只打印发布说明，不创建标签。

```bash
pixi run --locked lint
pixi run --locked test
pixi run --locked -e quality typecheck
pixi run --locked -e quality pypi-check
pixi run --locked python scripts/tools/release_notes.py --tag v0.9.0
```

将候选改动合入 `main` 后，记录完整提交号。确认[Desktop 工作流](https://github.com/Moeary/flet-anim/actions/workflows/desktop.yml)在该提交上通过。若本次推送只改了 Markdown、`docs/` 或 `release.yml`，请在 Desktop 页面选择 **Run workflow → main** 手动运行。

## 2. 发布演练

只需验证候选包时，运行 `gh workflow run release.yml --ref main -f publish_testpypi=false`。这会执行与正式发布相同的构建和安装测试，不向包索引上传。下载本次 `release` 附件，核对安装包、示例与发布说明。需要验证测试站的上传和下载时再执行下方步骤。

在 **Actions → Release → Run workflow** 选择 `main`。这一步会实际上传测试包。核对运行详情里的提交号，再从该次运行的 **Artifacts** 下载 `release` 并解压。解压后核对 `pypi/` 目录中的文件清单。下方以通用 wheel 为例，下载到桌面 wheel 时用实际文件名替换 `*-none-any.whl`。

在新的虚拟环境和空目录中，按 [PyPA 的 TestPyPI 指南](https://packaging.python.org/en/latest/guides/using-testpypi/)只从测试站下载主包。依赖稍后从正式 PyPI 安装。[pip 会同时比较多个索引的候选文件](https://pip.pypa.io/en/stable/cli/pip_install/#finding-packages)，因此演练时分两步进行。

```bash
python -m pip download --no-deps --only-binary=:all: --index-url https://test.pypi.org/simple/ --dest ./candidate "flet-anim==0.9.0"
python -m pip hash ./candidate/flet_anim-0.9.0-py3-none-any.whl
```

对工作流产物中的每个发行文件分别运行 `python -m pip hash 文件路径`，与 [TestPyPI 文件页](https://test.pypi.org/project/flet-anim/0.9.0/#files)的 SHA-256 比对。下载的 wheel 也应匹配。测试工作流打开了 `skip-existing`，同名文件已存在时会跳过上传。若哈希不同，先查明原因，换用未占用的版本号重新演练，不能沿用旧包的验证结果。

确认一致后安装刚下载的文件并检查介绍页、导入和示例下载。

```bash
python -m pip install --index-url https://pypi.org/simple/ ./candidate/flet_anim-0.9.0-py3-none-any.whl
python -m pip check
python -c "import flet_anim as anim; print(anim.__version__)"
python -m flet_anim doctor --backend gif --strict
python -m flet_anim examples fetch gif
```

期望版本为 `0.9.0`，`probes.gif.status` 为 `rendered`。在有图形桌面的机器上，可另装 `flet[desktop]==1.1.4` 并运行 `python -m flet_anim play --sample gif`。

## 3. 正式发布与审核

先在仓库根目录同步引用，核对远端主分支和已有标签。

```bash
git fetch origin --tags
git rev-parse origin/main
git tag --list v0.9.0
```

确认 `origin/main` 的完整提交号与 Desktop 通过、发布演练成功的提交号一致，并确认没有同名标签。若主分支已更新，先重新核对候选提交。以下命令会触发正式发布。

```bash
git tag v0.9.0 origin/main
git push origin refs/tags/v0.9.0
```

工作流会核对标签、版本、更新日志、提交是否在 `main` 历史中及该提交的 Desktop 结果。正式流程会重新构建。进入等待审核状态后，审核人应核对标签目标和本次 `release` 产物中各文件的 SHA-256，确认与演练产物一致。在运行详情中选择 [Review deployments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments)，勾选 `pypi`，再选择 **Approve and deploy**。有差异时先暂停审核并查明原因。

## 4. 发布后核验

在另一个全新虚拟环境中，从正式 PyPI 指定版本试装。

```bash
python -m pip install --index-url https://pypi.org/simple/ "flet-anim==0.9.0"
python -m pip check
python -c "import flet_anim as anim; print(anim.__version__)"
python -m flet_anim doctor --backend gif --strict
```

核对 [PyPI 项目页](https://pypi.org/project/flet-anim/)的介绍、版本、发行文件及哈希。包含平台包时还要确认 `python -m flet_anim doctor --strict` 中的 `desktop_wheel` 为 `true`、`wheel_tag` 与目标匹配，并运行 `python -m flet_anim play --sample spine`。检查 [GitHub Release](https://github.com/Moeary/flet-anim/releases) 的发布说明与全部附件。用 `python -m pip hash FletAnim-Examples-0.9.0.zip` 计算示例 ZIP 的 SHA-256，与同名 `.zip.sha256` 文件比对。

若 PyPI 上传成功但 GitHub Release 创建失败，只重跑失败的任务。PyPI 已上传的文件不能覆盖。若已发布版本存在严重问题，可按 [PyPI 撤回版本说明](https://docs.pypi.org/project-management/yanking/)标记为 yanked，修复后使用新版本号发布。
