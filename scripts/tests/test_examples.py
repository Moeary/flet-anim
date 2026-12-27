"""Optional source imports are isolated from normal installation and playback."""

import base64
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError
from zipfile import ZipFile

import pytest

import flet_anim as anim
from flet_anim import examples

SOURCE = Path(__file__).resolve().parents[2] / "examples"


def offline_env(tmp_path, monkeypatch):
    root = tmp_path / "optional demos"
    monkeypatch.setenv("FLET_ANIM_EXAMPLES", str(root))
    monkeypatch.setattr(
        examples, "_download", Mock(side_effect=AssertionError("no network expected"))
    )
    return root


def committed_examples(tmp_path):
    """Check all packaged hashes against the committed examples, even during Studio edits."""
    if not (SOURCE.parent / ".git").exists():
        return SOURCE
    archive = tmp_path / "checkout.zip"
    # HEAD is also present in shallow CI clones. A commit without its follow-up
    # pin still fails the full import, just like a downloaded source archive.
    subprocess.run(
        ["git", "archive", "--format=zip", "-o", str(archive), "HEAD", "examples"],
        cwd=SOURCE.parent,
        check=True,
    )
    return archive


async def test_missing_examples_never_fetch_or_change_diagnostics(tmp_path, monkeypatch):
    root = offline_env(tmp_path, monkeypatch)
    assert anim.examples_dir() == root
    assert not any(i["ready"] for i in anim.example_status()["components"].values())
    with pytest.raises(FileNotFoundError, match="examples fetch spine"):
        anim.sample()
    result = await anim.probe("gif", "webp", "apng", "sequence", "aseprite", "sheet", "dragonbones")
    assert all(
        p["status"] == "rendered" and p["source_kind"] == "generated" for p in result.values()
    )
    assert not root.exists()
    assert anim.list_actions(SOURCE / "lumi" / "lumi.json").pairs() == ((0, "idle"), (1, "wave"))
    examples._download.assert_not_called()


def test_requested_components_only_and_no_import_side_effects(tmp_path, monkeypatch):
    root = offline_env(tmp_path, monkeypatch)
    before = set(sys.modules)
    assert anim.fetch_examples("minimal", source=SOURCE.parent) == root
    assert [p.name for p in root.iterdir()] == ["minimal.py"]
    assert not (set(sys.modules) - before) & {"studio", "pet_panel", "minimal", "actions"}
    anim.fetch_examples("actions", "spine", "spine", source=SOURCE)
    assert len([p for p in root.rglob("*") if p.is_file()]) == 5
    assert anim.sample() == root / "lumi" / "lumi.json"
    assert anim.example_status()["components"]["actions"]["ready"]
    assert not anim.example_status()["components"]["studio"]["ready"]
    assert anim.fetch_examples("actions") == root
    examples._download.assert_not_called()
    with pytest.raises(FileNotFoundError, match="fetch gif"):
        anim.sample("gif")
    anim.fetch_examples(source=committed_examples(tmp_path))
    index = anim.example_status()
    assert all(part["ready"] for part in index["components"].values())
    assert not index["changed"] and len(index["revision"]) == 40
    assert len(list(anim.sample("sequence").glob("*.png"))) == 24
    assert anim.sample("spine", root=SOURCE).is_file()


def test_unpinned_local_script_cannot_be_installed(tmp_path, monkeypatch):
    root = offline_env(tmp_path, monkeypatch)
    source = tmp_path / "working"
    source.mkdir()
    (source / "minimal.py").write_bytes((SOURCE / "minimal.py").read_bytes() + b"\n# edit\n")
    with pytest.raises(ValueError, match="checksum mismatch: minimal.py"):
        anim.fetch_examples("minimal", source=source)
    assert not root.exists()
    examples._download.assert_not_called()


def test_bad_remote_content_cannot_partially_install_or_run(tmp_path, monkeypatch):
    calls = []

    def supply(name, timeout):
        calls.append(name)
        return b"unexpected" if name.endswith(".png") else (SOURCE / name).read_bytes()

    monkeypatch.setattr(examples, "_download", supply)
    root = tmp_path / "dest"
    with pytest.raises(ValueError, match="checksum"):
        anim.fetch_examples("actions", destination=root)
    assert not root.exists() and calls[-1] == "lumi/lumi.png"
    assert len(calls) == 4
    with pytest.raises(ValueError, match="Unknown example"):
        anim.fetch_examples("../examples", destination=root)
    assert len(calls) == 4


def test_preserve_changes_and_reject_local_edits_before_launch(tmp_path, monkeypatch):
    root = offline_env(tmp_path, monkeypatch)
    anim.fetch_examples("minimal", source=SOURCE)
    modified = root / "minimal.py"
    modified.write_text("raise AssertionError('do not execute')", encoding="utf8")
    with pytest.raises(FileExistsError, match="will not overwrite|Will not overwrite"):
        anim.fetch_examples("minimal", source=SOURCE)
    with pytest.raises(ValueError, match="checksum"):
        examples._run("minimal", [], root)
    assert "do not execute" in modified.read_text()
    assert anim.example_status()["changed"] == ["minimal.py"]
    assert not anim.example_status()["components"]["minimal"]["ready"]


def test_fetch_uses_immutable_git_revision_and_only_missing_members(tmp_path, monkeypatch):
    requests = []

    def serve(url, timeout):
        prefix = f"https://raw.githubusercontent.com/Moeary/flet-anim/{anim.example_status(root=tmp_path)['revision']}/examples/"
        assert url.startswith(prefix)
        name = url.removeprefix(prefix)
        requests.append(name)
        assert timeout == 7
        data = examples._canonical(name, (SOURCE / name).read_bytes())
        if name.endswith(".py"):
            data = data.replace(b"\n", b"\r\n")
        return io.BytesIO(data)

    monkeypatch.setattr("urllib.request.urlopen", serve)
    root = anim.fetch_examples("gif", "minimal", destination=tmp_path, timeout=7)
    assert requests == ["samples/orbit.gif", "minimal.py"]
    assert (root / "minimal.py").read_bytes() == examples._canonical(
        "minimal.py", (SOURCE / "minimal.py").read_bytes()
    )
    assert (
        examples._read_limit("samples/orbit.gif")
        == len((root / "samples/orbit.gif").read_bytes()) + 1
    )
    anim.fetch_examples("minimal", destination=root)
    assert len(requests) == 2
    assert anim.sample("gif", root=root).read_bytes() == (SOURCE / "samples/orbit.gif").read_bytes()


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_raw_server_failure_uses_one_pinned_zip_for_remaining_files(tmp_path, monkeypatch, status):
    revision = anim.example_status(root=tmp_path)["revision"]
    raw = f"https://raw.githubusercontent.com/Moeary/flet-anim/{revision}/examples/"
    archive_url = f"https://codeload.github.com/Moeary/flet-anim/zip/{revision}"
    names = ["actions.py", "lumi/lumi.json", "lumi/lumi.atlas", "lumi/lumi.png"]
    buf = io.BytesIO()
    with ZipFile(buf, "w") as archive:
        for name in [*names[1:], "minimal.py"]:
            archive.writestr(f"flet-anim-{revision}/examples/{name}", (SOURCE / name).read_bytes())
        archive.writestr("../ignore.txt", b"ignore")
    buf.seek(0)
    requests = []

    def serve(url, timeout):
        requests.append(url)
        assert timeout == 7
        if url == raw + names[0]:
            return io.BytesIO((SOURCE / names[0]).read_bytes())
        if url == raw + names[1]:
            raise HTTPError(url, status, "unavailable", {}, None)
        assert url == archive_url
        return buf

    monkeypatch.setattr("urllib.request.urlopen", serve)
    root = anim.fetch_examples("actions", destination=tmp_path / "out", timeout=7)
    assert requests == [raw + names[0], raw + names[1], archive_url]
    assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == set(names)
    assert not (tmp_path / "ignore.txt").exists()
    for name in names:
        assert (root / name).read_bytes() == examples._canonical(name, (SOURCE / name).read_bytes())


@pytest.mark.parametrize("status", [403, 404, 429])
def test_client_error_never_triggers_archive_download(tmp_path, monkeypatch, status):
    serve = Mock(side_effect=HTTPError("raw", status, "denied", {}, None))
    monkeypatch.setattr("urllib.request.urlopen", serve)
    with pytest.raises(OSError, match="--source"):
        anim.fetch_examples("minimal", destination=tmp_path / "out")
    serve.assert_called_once()
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("failure", ["checksum", "limit", "invalid", "offline"])
def test_archive_failure_is_atomic(tmp_path, monkeypatch, failure):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as archive:
        archive.writestr("examples/minimal.py", b"modified")
    buf.seek(0)
    if failure == "limit":
        monkeypatch.setattr(examples, "_ARCHIVE_LIMIT", 12)
    if failure == "invalid":
        buf = io.BytesIO(b"not a zip")
    serve = Mock(
        side_effect=[
            io.BytesIO((SOURCE / "samples/orbit.gif").read_bytes()),
            HTTPError("raw", 503, "unavailable", {}, None),
            ConnectionError("offline") if failure == "offline" else buf,
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", serve)
    message = {"invalid": "Invalid examples ZIP", "offline": "--source"}.get(failure, failure)
    with pytest.raises(OSError if failure == "offline" else ValueError, match=message):
        anim.fetch_examples("gif", "minimal", destination=tmp_path / "out")
    assert serve.call_count == 3
    assert not (tmp_path / "out").exists()


def test_cli_no_network_listing_and_missing_asset_diagnostic(tmp_path):
    root = tmp_path / "absent"
    env = dict(os.environ, FLET_ANIM_EXAMPLES=str(root), PYTHONUTF8="1")

    def cli(*args):
        return subprocess.run(
            [sys.executable, "-m", "flet_anim", *args], env=env, capture_output=True, timeout=45
        )

    result = cli("examples", "list")
    assert not json.loads(result.stdout)["components"]["gif"]["ready"]
    assert not root.exists()
    result = cli("play", "--sample", "gif")
    assert (
        result.returncode == 1
        and b"examples fetch gif" in result.stderr
        and b"Traceback" not in result.stderr
    )
    assert not root.exists()
    assert cli("examples", "fetch", "minimal", "--source", str(SOURCE)).returncode == 0
    run = cli("examples", "run", "minimal", "--help")
    assert run.returncode == 0 and b"--atlas" in run.stdout


@pytest.mark.parametrize("prefix", ["flet-anim-a1b2/examples/", "examples/", ""])
def test_optional_source_zip_only_materializes_requested_members(tmp_path, monkeypatch, prefix):
    import zipfile

    root = offline_env(tmp_path, monkeypatch)
    path = tmp_path / "source.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name in ("minimal.py", "actions.py", "samples/orbit.gif"):
            archive.writestr(prefix + name, (SOURCE / name).read_bytes())
        archive.writestr("../../ignore.txt", b"not part of any demo")
        archive.writestr(prefix + "never_run.py", b"raise AssertionError()")
    assert anim.fetch_examples("minimal", source=path) == root
    assert [p.name for p in root.iterdir()] == ["minimal.py"]
    assert not (tmp_path / "ignore.txt").exists()
    with pytest.raises(ValueError, match="matching"):
        anim.fetch_examples("spine", source=path)
    examples._download.assert_not_called()


def test_error_receiving_examples_leaves_user_files_untouched(tmp_path, monkeypatch):
    root = tmp_path / "demos"

    def unavailable(*args, **kw):
        raise ConnectionError("offline")

    monkeypatch.setattr("urllib.request.urlopen", unavailable)
    with pytest.raises(OSError, match="--source"):
        anim.fetch_examples("minimal", destination=root)
    assert not root.exists()
    from http.client import IncompleteRead

    monkeypatch.setattr("urllib.request.urlopen", Mock(side_effect=IncompleteRead(b"truncated")))
    with pytest.raises(OSError, match="--source"):
        anim.fetch_examples("actions", destination=root)
    assert not root.exists()
    for timeout in (0, False, float("nan")):
        with pytest.raises(ValueError):
            anim.fetch_examples("minimal", timeout=timeout)


def test_run_stages_only_verified_files(monkeypatch, tmp_path):
    root = offline_env(tmp_path, monkeypatch)
    anim.fetch_examples("live2d", source=SOURCE)
    assert not (root / "lumi").exists()
    monkeypatch.setenv("GH_TOKEN", "test-only")
    monkeypatch.setenv("GITHUB_TOKEN", "test-only")
    (root / "flet.py").write_text("raise AssertionError()", encoding="utf8")

    invocations = []

    def run(args, **kwargs):
        invocations.append(args[2:])
        stage = Path(args[1]).parent
        assert stage != root and sorted(p.name for p in stage.iterdir()) == ["actions.py"]
        assert not {"PYTHONPATH", "GH_TOKEN", "GITHUB_TOKEN"} & kwargs["env"].keys()
        assert kwargs["env"]["FLET_ANIM_EXAMPLES"] == str(stage)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    assert examples._run("actions", ["user model.model3.json"], root) == 0
    assert examples._run("actions", [], root) == 0
    assert invocations == [["user model.model3.json"], []]


def test_private_files_use_pinned_gh_requests_and_share_the_local_cache(tmp_path, monkeypatch):
    root = offline_env(tmp_path, monkeypatch)
    monkeypatch.setattr("shutil.which", lambda name: "/bin/gh" if name == "gh" else None)
    monkeypatch.setenv("GH_TOKEN", "not-a-real-secret")
    revision = anim.example_status()["revision"]
    requested = []

    def serve(args, **kwargs):
        assert args[:-1] == ["/bin/gh", "api", "--hostname", "github.com", "--method", "GET"]
        assert kwargs["stdin"] == kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["timeout"] == 6
        assert kwargs["env"]["GH_PROMPT_DISABLED"] == "1"
        prefix = "repos/Moeary/flet-anim/contents/examples/"
        assert args[-1].startswith(prefix) and args[-1].endswith("?ref=" + revision)
        name = args[-1].removeprefix(prefix).split("?")[0]
        requested.append(name)
        data = (SOURCE / name).read_bytes()
        body = {
            "type": "file",
            "path": f"examples/{name}",
            "size": len(data),
            "encoding": "base64",
            "content": base64.encodebytes(data).decode("ascii"),
        }
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(body).encode())

    monkeypatch.setattr(subprocess, "run", serve)
    assert anim.fetch_examples("actions", github_auth=True, timeout=6) == root
    assert requested == ["actions.py", "lumi/lumi.json", "lumi/lumi.atlas", "lumi/lumi.png"]
    assert (root / "lumi/lumi.png").read_bytes() == (SOURCE / "lumi/lumi.png").read_bytes()
    monkeypatch.setattr("shutil.which", Mock(side_effect=AssertionError("no CLI on cache hit")))
    anim.fetch_examples("spine", github_auth=True)
    anim.fetch_examples("actions")
    examples._download.assert_not_called()


@pytest.mark.parametrize(
    "failure", ["absent", "access", "timeout", "response", "wrong-path", "binary", "corrupt"]
)
def test_gh_failure_never_falls_back_or_writes_files(failure, tmp_path, monkeypatch):
    root = offline_env(tmp_path, monkeypatch)
    monkeypatch.setattr("shutil.which", lambda cmd: None if failure == "absent" else "gh")

    def fail(args, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, 2, stderr=b"private text")
        if failure == "access":
            return subprocess.CompletedProcess(args, 1, stderr=b"private text")
        data = {
            "type": "file",
            "path": "examples/minimal.py",
            "size": 3,
            "encoding": "base64",
            "content": "YWJj",
        }
        if failure == "wrong-path":
            data["path"] = "examples/other.py"
        if failure == "binary":
            data["content"] = "!!!"
        body = b"private text" if failure == "response" else json.dumps(data).encode()
        return subprocess.CompletedProcess(args, 0, stdout=body)

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises((OSError, ValueError)) as exc:
        anim.fetch_examples("minimal", github_auth=True)
    assert "private text" not in str(exc.value)
    assert "GitHub" in str(exc.value) or "checksum" in str(exc.value)
    assert not root.exists()
    examples._download.assert_not_called()


def test_gh_requires_explicit_opt_in_and_cannot_mix_sources(tmp_path, monkeypatch):
    root = offline_env(tmp_path, monkeypatch)
    monkeypatch.setenv("GH_TOKEN", "test-only")
    monkeypatch.setattr("shutil.which", Mock(side_effect=AssertionError("unexpected CLI")))
    with pytest.raises(TypeError, match="boolean"):
        anim.fetch_examples("minimal", github_auth="yes")
    with pytest.raises(ValueError, match="source"):
        anim.fetch_examples("minimal", github_auth=True, source=SOURCE)
    assert anim.fetch_examples("minimal", source=SOURCE) == root
    examples._download.assert_not_called()
