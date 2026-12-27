"""Web transport and Pyodide compatibility without installing a web server or browser."""

import asyncio
import io
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import flet as ft
import pytest
from PIL import Image, features

import flet_anim as anim
from flet_anim import capabilities, export, inspection
from flet_anim.core import raster, session
from flet_anim.core.view import _encode_web_frame
from flet_anim.web import _FinishDisconnect

PYODIDE = SimpleNamespace(platform="emscripten")


def test_install_hints_keep_the_installed_flet(monkeypatch):
    from flet_anim import _flet_extra

    monkeypatch.setattr(_flet_extra, "version", lambda name: "1.2.0")
    assert _flet_extra.requirement("web") == "flet[web]==1.2.0"

    def missing(name):
        raise _flet_extra.PackageNotFoundError(name)

    monkeypatch.setattr(_flet_extra, "version", missing)
    assert _flet_extra.requirement("desktop") == "flet[desktop]"


def test_light_import_without_shared_memory_or_web_server():
    # Pyodide has multiprocessing stubs but no _posixshmem extension.
    roots = [str(Path(mod.__file__).resolve().parents[1]) for mod in (anim, ft, Image)]
    code = f"""
import sys
sys.path[:0] = {roots!r}
sys.modules["multiprocessing.shared_memory"] = None
sys.modules["flet_web"] = None
import flet_anim as anim
assert len(anim.inspect_model(anim.sample()).bones) == 19
try:
    anim.web_app(lambda p: None)
except RuntimeError as exc:
    assert 'flet[web]' in str(exc)
else:
    raise AssertionError("Missing web dependency was not reported")
"""
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=45)


@pytest.mark.parametrize("kind", ["live2d", "spine", "lottie"])
async def test_pyodide_explains_native_requirements(monkeypatch, kind):
    monkeypatch.setattr(capabilities, "sys", PYODIDE)
    monkeypatch.setattr(session, "sys", PYODIDE)
    result = anim.check_backend(kind)
    assert result.status == "incompatible" and result.code == "requires_native_host"
    assert not anim.available(kind) and "dynamic Flet" in result.hint
    renderer = anim.RenderSession(f"flet_anim.{kind}.renderer", {}, 32, 32)
    with pytest.raises(anim.RenderError, match="Pyodide"):
        async with renderer:
            pytest.fail("Started a native process in the browser")
    assert renderer.pid is None


def test_pyodide_inventory(monkeypatch, tmp_path):
    monkeypatch.setattr(inspection, "sys", PYODIDE)
    data = anim.inspect_model(anim.sample())
    assert anim.ModelStructure.from_dict(data.to_dict()) == data
    display = tmp_path / "demo.cdi3.json"
    display.write_text('{"Parts":[{"Id":"Hair","Name":"Bangs"}]}')
    assert anim.inspect_model(display).part("Hair").name == "Bangs"
    moc = tmp_path / "demo.moc3"
    moc.write_bytes(b"MOC3")
    with pytest.raises(anim.RenderError, match="ModelStructure.from_dict"):
        anim.inspect_model(moc)


@pytest.mark.parametrize(
    "kind", ["aseprite", "dragonbones", "gif", "webp", "apng", "sheet", "sequence"]
)
async def test_web_worker_does_not_spawn_threads(monkeypatch, kind):
    monkeypatch.setattr(raster, "sys", PYODIDE)
    monkeypatch.setattr(raster, "ThreadPoolExecutor", lambda *a, **kw: pytest.fail("thread"))
    control = anim.Player(anim.sample(kind), width=72, height=72)
    async with control.session() as renderer:
        first = await renderer.frame()
        other = await renderer.frame(0.37)
        assert first.pixels != other.pixels and other.image().getbbox()
    await renderer.close()
    with pytest.raises(anim.RenderError, match="No open renderer"):
        await renderer.frame()
    with pytest.raises(RuntimeError, match="new session"):
        async with renderer:
            pytest.fail("Reused a closed browser renderer")


async def test_web_worker_export(monkeypatch, tmp_path):
    monkeypatch.setattr(raster, "sys", PYODIDE)
    monkeypatch.setattr(export, "sys", PYODIDE)

    async def forbidden(*args):
        pytest.fail("Thread unavailable")

    monkeypatch.setattr(asyncio, "to_thread", forbidden)
    output = tmp_path / "preview.apng"
    await anim.Gif(anim.sample("gif"), width=64, height=64).export(output, duration=0.6, fps=10)
    with Image.open(output) as preview:
        assert preview.n_frames >= 4


def test_web_format_validation():
    with pytest.raises(ValueError, match="web_format"):
        anim.Spine(anim.sample(), web_format="jpg")
    assert anim.Live2D("demo.model3.json").web_format == "png"


@pytest.mark.parametrize("codec", ["png", "webp"])
async def test_remote_preserves_alpha_and_waits_for_ack(monkeypatch, codec):
    if codec == "webp" and not features.check("webp"):
        pytest.skip("Pillow lacks WebP support")
    player = anim.Gif(anim.sample("gif"), web_format=codec, width=96, height=96)
    assert player.web_format == codec
    player._remote = True
    frame = anim.Frame(
        2, 2, bytes([0, 0, 0, 0, 64, 32, 16, 128, 20, 40, 60, 255, 4, 4, 4, 4]), {}, []
    )
    waiting = asyncio.Event()
    ack = asyncio.Event()
    sent = []

    async def transfer(payload):
        sent.append(payload)
        waiting.set()
        await ack.wait()

    monkeypatch.setattr(player._image, "render_encoded", transfer)
    task = asyncio.create_task(player._present(frame))
    try:
        await asyncio.wait_for(waiting.wait(), 3)
        assert not task.done() and len(sent) == 1
        with Image.open(io.BytesIO(sent[0])) as payload:
            assert payload.format == codec.upper()
            assert payload.getchannel("A").tobytes() == frame.pixels[3::4]
            if codec == "png":
                assert payload.tobytes() == frame.image().tobytes()
    finally:
        ack.set()
        await task


def test_missing_webp_advises_png(monkeypatch):
    def unavailable(*args, **kwargs):
        raise KeyError("WEBP")

    monkeypatch.setattr(Image.Image, "save", unavailable)
    with pytest.raises(RuntimeError, match="web_format='png'"):
        _encode_web_frame(anim.Frame(1, 1, bytes(4), {}, []), "webp")


async def test_paused_disconnect_releases_and_reconnects_without_replacing_page_hooks(monkeypatch):
    session_ref = SimpleNamespace(connection=object())

    def original(e):
        return None

    transitions = []
    tasks = []

    def run(fn, *args):
        task = asyncio.create_task(fn(*args))
        tasks.append(task)
        return task

    page = SimpleNamespace(
        web=True,
        app_visible=True,
        session=session_ref,
        run_task=run,
        on_connect=original,
        on_disconnect=original,
    )

    def before(event):
        transitions.append(event.state)
        page.app_visible = True

    page.before_event = before
    page.wait_until_visible = asyncio.Event().wait
    player = anim.Gif(anim.sample("gif"), width=48, height=48, autoplay=False)

    async def receive(self, data):
        assert data.startswith(b"\x89PNG")

    monkeypatch.setattr(anim.Gif, "page", property(lambda _: page))
    monkeypatch.setattr(player, "update", lambda: None)
    monkeypatch.setattr(ft.RawImage, "render_encoded", receive)
    closed = []
    channel = SimpleNamespace(on_bytes=lambda fn: None, close=lambda: closed.append(True))
    monkeypatch.setattr(ft.RawImage, "get_data_channel", lambda self, i: channel)
    player.did_mount()
    old = player._image
    try:
        await player.flush()
        assert player.frames_rendered == 1
        page.app_visible = False
        session_ref.connection = None
        async with asyncio.timeout(4):
            while not player._suspended or not tasks[0].done():
                await asyncio.sleep(0.02)
        assert player._image is not old and player._latest is None and player.paused
        assert player._image.key and not player.frames_rendered
        player.reload()
        assert len(tasks) == 1
        session_ref.connection = object()
        opened = SimpleNamespace(channel_id=1)
        await old.on_data_channel_open(opened)
        assert len(tasks) == 1
        await player._image.on_data_channel_open(opened)
        await player.flush()
        assert player.frames_rendered == 1 and len(tasks) == 2 and player.paused
        assert transitions == [ft.AppLifecycleState.DETACH]
        assert page.on_connect is page.on_disconnect is original
        page.app_visible = False
        await player._image.on_data_channel_open(opened)
        assert not page.app_visible and len(tasks) == 2
    finally:
        player.will_unmount()
        await player.wait_closed()
        await asyncio.gather(*tasks, return_exceptions=True)
    assert all(task.done() for task in tasks)
    assert closed == [True]


def test_rive_public_asset_does_not_expose_server_paths(monkeypatch):
    page = SimpleNamespace(web=True)
    monkeypatch.setattr(anim.Rive, "page", property(lambda _: page))
    source = anim.sample("rive")
    model = anim.Rive(source, web_asset="models/sample.riv")
    model.before_update()
    assert model.src == str(source.resolve())
    assert model.content.content.src == model.web_asset == "models/sample.riv"
    model.restart()
    assert model.content.content.src == "models/sample.riv"
    page.web = False
    model.before_update()
    assert model.content.content.src == str(source.resolve())
    page.web = True
    model.reload(source)
    assert model.content.content.src == source.name
    for invalid in (
        "/a.riv",
        r"C:\demo.riv",
        "../bad.riv",
        "https://example.test/a.riv",
        "a%2fb.riv",
    ):
        with pytest.raises(ValueError, match="web_asset"):
            model.reload(web_asset=invalid)
        assert model.web_asset == source.name


async def test_rive_transparent_capture_warning_is_web_only(monkeypatch):
    page = SimpleNamespace(web=True)
    monkeypatch.setattr(anim.Rive, "page", property(lambda _: page))
    control = anim.Rive(anim.sample("rive"))
    control.did_mount()

    async def blank(**kwargs):
        stream = io.BytesIO()
        Image.new("RGBA", (16, 16)).save(stream, format="PNG")
        return stream.getvalue()

    monkeypatch.setattr(control.content, "capture", blank)
    with pytest.raises(RuntimeError, match="browser screenshot"):
        await control.capture()
    page.web = False
    assert (await control.capture()).getbbox() is None
    control.will_unmount()


def test_data_channel_released_once_on_remount_and_unmount(monkeypatch):
    closed = []
    channels = {n: SimpleNamespace(close=lambda i=n: closed.append(i)) for n in (1, 2)}
    monkeypatch.setattr(ft.RawImage, "get_data_channel", lambda self, i: channels[i])
    player = anim.Gif(anim.sample("gif"))
    image = player.content
    image.get_data_channel(1)
    image.get_data_channel(1)
    assert not closed
    image.get_data_channel(2)
    assert closed == [1]
    image.will_unmount()
    player.will_unmount()
    assert closed == [1, 2]


@pytest.mark.parametrize("receive_first", [True, False])
async def test_disconnect_during_final_send_does_not_skip_session_cleanup(receive_first):
    calls = []

    async def receive():
        assert receive_first
        return {"type": "websocket.disconnect", "code": 1000}

    async def send(event):
        calls.append(event["type"])
        if event["type"] == "websocket.send":
            raise ConnectionResetError("client closed")

    async def app(scope, receive, send):
        await send({"type": "websocket.accept"})
        if receive_first:
            assert (await receive())["code"] == 1000
        await send({"type": "websocket.send", "bytes": b"frame"})
        await send({"type": "websocket.send", "bytes": b"late frame"})
        if not receive_first:
            assert (await receive())["type"] == "websocket.disconnect"
        calls.append("disconnected")

    await _FinishDisconnect(app)({"type": "websocket"}, receive, send)
    expected = ["websocket.accept", "disconnected"]
    if not receive_first:
        expected.insert(1, "websocket.send")
    assert calls == expected


async def test_socket_adapter_preserves_unrelated_errors():
    async def failure(event):
        if event["type"] == "websocket.send":
            raise ValueError("packing")
        raise OSError("ordinary error")

    async def app(scope, receive, send):
        await send({"type": scope["message"]})

    adapted = _FinishDisconnect(app)
    for scope in ("http", "lifespan", "websocket"):
        with pytest.raises(OSError, match="ordinary error"):
            await adapted({"type": scope, "message": scope + ".close"}, None, failure)
    with pytest.raises(ValueError, match="packing"):
        await adapted({"type": "websocket", "message": "websocket.send"}, None, failure)


def test_run_web_port_validation():
    with pytest.raises(ValueError, match="port"):
        anim.run_web(lambda page: None, port=65536)


async def test_run_web_rejects_nested_event_loop():
    with pytest.raises(RuntimeError, match="web_app"):
        anim.run_web(lambda page: None)


def test_public_web_type_hints_do_not_require_the_server():
    import inspect
    from typing import get_type_hints

    for name in anim.__all__:
        value = getattr(anim, name)
        if callable(value) and not isinstance(value, type):
            get_type_hints(value)
        elif inspect.isclass(value) and value.__module__.startswith("flet_anim"):
            for key, attr in vars(value).items():
                if key.startswith("_") and key != "__init__":
                    continue
                if isinstance(attr, property):
                    attr = attr.fget
                if isinstance(attr, (classmethod, staticmethod)):
                    attr = attr.__func__
                if inspect.isfunction(attr):
                    get_type_hints(attr)
    assert get_type_hints(anim.web_app)["return"] is not None


def test_preview_cli_serves_one_selected_source_on_loopback(monkeypatch):
    from unittest.mock import Mock

    from flet_anim import __main__ as cli
    from flet_anim import _preview, web

    monkeypatch.delenv("FLET_ASSETS_DIR", raising=False)
    monkeypatch.delenv("FLET_UPLOAD_DIR", raising=False)
    runner = Mock()
    display = Mock()
    monkeypatch.setattr(web, "run_web", runner)
    monkeypatch.setattr(_preview, "BrowserPreview", display)
    monkeypatch.setattr(
        sys, "argv", ["flet-anim", "play", "--web", "--sample", "spine", "--action", "1"]
    )
    cli.main()
    options = runner.call_args.kwargs
    assert (
        options["host"] == "127.0.0.1"
        and "assets_dir" not in options
        and "upload_dir" not in options
    )
    (main,) = runner.call_args.args
    for _ in range(2):
        asyncio.run(main(object()))
    assert display.call_count == 2
    assert display.call_args.args[1:] == (
        anim.sample("spine"),
        "spine",
        {"animation": "wave", "loop": True},
    )


@pytest.mark.parametrize(
    "args",
    [
        ("--port", "8123"),
        ("--host", "127.0.0.1"),
        ("--web", "--sample", "rive"),
        ("--web", "--sample", "gif", "also.gif"),
        ("--web", "--kind", "unsupported"),
        ("--web", "--sample", "gif", "--atlas", "other.atlas"),
    ],
)
def test_preview_cli_rejects_ambiguous_targets(monkeypatch, args):
    from flet_anim import __main__ as cli

    monkeypatch.setattr(sys, "argv", ["flet-anim", "play", *args])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2


@pytest.mark.parametrize("name", ["FLET_ASSETS_DIR", "FLET_UPLOAD_DIR"])
def test_preview_cli_refuses_implicit_file_serving(monkeypatch, tmp_path, name, capsys):
    from flet_anim import __main__ as cli

    monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["flet-anim", "play", "--web", "--sample", "gif"])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2 and name in capsys.readouterr().err
