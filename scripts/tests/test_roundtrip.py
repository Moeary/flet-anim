"""Exercise decoders on moving opaque rectangles over transparent canvases."""

import base64
import io
import json
import zipfile

import pytest
from PIL import Image, ImageDraw

import flet_anim as anim
from flet_anim import lottie


def moving_tiles():
    frames = []
    for i in range(4):
        im = Image.new("RGBA", (64, 64))
        ImageDraw.Draw(im).rectangle((12 * i, 10, 12 * i + 14, 36), fill=(255, 0, 85, 255))
        frames.append(im)
    return frames


@pytest.mark.parametrize("fmt", ["gif", "apng", "webp"])
async def test_export_preserves_opaque_tiles_and_clear_margins(tmp_path, fmt):
    images = moving_tiles()
    sources = [tmp_path / f"{i}.png" for i in range(len(images))]
    for image, src in zip(images, sources, strict=True):
        image.save(src)
    player = anim.ImageSequence(sources, width=64, height=64, loop=False, frame_rate=10)
    progress = []
    output = await player.export(tmp_path / f"result.{fmt}", fps=10, on_progress=progress.append)
    assert progress[0] == 0 and progress[-1] == 1 and progress == sorted(progress)
    # Check both a third-party decode and the library's own path.
    with Image.open(output) as image:
        assert image.n_frames == len(images)
        for index, original in enumerate(images):
            image.seek(index)
            assert image.convert("RGBA").tobytes() == original.tobytes()
    async with anim.AnimatedImage(output, width=64, height=64).session() as s:
        for i, original in enumerate(images):
            frame = await s.frame(0 if i == 0 else 0.1)
            assert frame.image().tobytes() == original.tobytes()


def test_export_sample_plan_respects_format_clocks_and_preallocation_limit():
    for gif, limit, tick in ((True, 50, 10), (False, 90, 1)):
        durations = anim.export_frame_durations(2, 120, gif=gif)
        assert len(durations) == 2 * limit
        assert min(durations) > 10 and sum(durations) == 2000
        assert all(delay % tick == 0 for delay in durations)
    assert anim.export_frame_durations(0.39, 25) == [39] * 10
    for length in (-1, 0, float("nan"), float("inf"), 1e300):
        with pytest.raises(ValueError):
            anim.export_frame_durations(length)


@pytest.mark.parametrize(("fmt", "delays"), [("gif", [40, 40]), ("webp", [38, 37])])
async def test_short_clip_duration_is_stable_across_time_offsets(tmp_path, fmt, delays):
    images = moving_tiles()
    sources = [tmp_path / f"{i}.png" for i in range(len(images))]
    for image, src in zip(images, sources, strict=True):
        image.save(src)
    player = anim.ImageSequence(sources, width=64, height=64, frame_rate=30, loop=True)
    for index, seconds in enumerate((0.075, 0.725 - 0.65)):
        output = await player.export(tmp_path / f"short-{index}.{fmt}", duration=seconds, fps=25)
        with Image.open(output) as decoded:
            assert decoded.n_frames == 2
            for i, expected in enumerate(delays):
                decoded.seek(i)
                decoded.load()
                assert decoded.info["duration"] == expected


async def test_export_from_offset_defaults_to_remaining_track(tmp_path):
    images = moving_tiles()
    sources = [tmp_path / f"{i}.png" for i in range(len(images))]
    for image, src in zip(images, sources, strict=True):
        image.save(src)
    player = anim.ImageSequence(sources, width=64, height=64, frame_rate=10, loop=True)
    output = await player.export(tmp_path / "tail.apng", start=0.2, fps=10)
    with Image.open(output) as decoded:
        assert decoded.n_frames == 2
        for index in range(2):
            decoded.seek(index)
            assert decoded.convert("RGBA").tobytes() == images[index + 2].tobytes()
    original = output.read_bytes()
    with pytest.raises(ValueError, match="Start"):
        await player.export(output, start=0.4, duration=0.1, overwrite=True)
    assert output.read_bytes() == original


async def test_import_webp_cropped_frames_does_not_modify_source(tmp_path):
    images = moving_tiles()
    path = tmp_path / "external.webp"
    images[0].save(
        path,
        format="WEBP",
        append_images=images[1:],
        save_all=True,
        lossless=True,
        duration=[100] * 4,
    )
    original = path.read_bytes()
    async with anim.AnimatedImage(path, width=64, height=64).session() as s:
        assert (await s.frame()).image().getpixel((0, 0)) == (0, 0, 0, 0)
        assert (await s.frame(0.1)).image().getpixel((17, 15)) == (255, 0, 85, 255)
    assert path.read_bytes() == original


@pytest.mark.parametrize(("anim_root", "img_root"), [("a", "i"), ("animations", "images")])
def test_dotlottie_manifest_order_and_nested_assets(tmp_path, anim_root, img_root):
    output = io.BytesIO()
    moving_tiles()[0].save(output, "PNG")
    source = tmp_path / "multi.lottie"
    with zipfile.ZipFile(source, "w") as z:
        z.writestr("manifest.json", json.dumps({"animations": [{"id": "one"}, {"id": "two"}]}))
        # The physical order deliberately differs from the manifest.
        z.writestr(f"{anim_root}/two.json", json.dumps({"nm": "two"}))
        z.writestr(
            f"{anim_root}/one.json",
            json.dumps(
                {
                    "nm": "one",
                    "assets": [
                        {"p": "tile.png", "u": f"../{img_root}/nested/"},
                        {"p": "nested/tile.png", "u": ""},
                    ],
                }
            ),
        )
        z.writestr(f"{img_root}/tile.png", b"incorrect")
        z.writestr(f"{img_root}/nested/tile.png", output.getvalue())
    parsed = lottie._document(source, None)
    assert parsed["nm"] == "one" and lottie._document(source, "two")["nm"] == "two"
    for item in parsed["assets"]:
        assert item["u"] == "" and item["e"] == 1
        assert base64.b64decode(item["p"].split(",", 1)[1]) == output.getvalue()


def test_dotlottie_total_selected_data_budget(monkeypatch, tmp_path):
    path = tmp_path / "packed.lottie"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a/entry.json", json.dumps({"assets": [{"p": "x.png"}, {"p": "y.png"}]}))
        for name in ("x", "y"):
            z.writestr(f"i/{name}.png", b"x" * 80)
    monkeypatch.setattr(lottie, "_LIMIT", 180)
    with pytest.raises(ValueError, match="exceed"):
        lottie._document(path, None)


async def test_gif_alpha_threshold_and_disposal(tmp_path):
    paths = []
    for i in range(4):
        frame = Image.new("RGBA", (16, 16))
        if i != 2:
            frame.putpixel((i, 0), (255, 0, 0, 127))
            frame.putpixel((i, 1), (0, 255, 0, 128))
            frame.putpixel((i, 2), (0, 0, 0, 255))
        path = tmp_path / f"{i}.png"
        frame.save(path)
        paths.append(path)
    control = anim.ImageSequence(paths, width=16, height=16, frame_rate=10)
    output = await control.export(tmp_path / "alpha.gif", fps=10)
    with Image.open(output) as image:
        assert image.n_frames == 4
        for i in range(4):
            image.seek(i)
            decoded = image.convert("RGBA")
            assert decoded.getpixel((i, 0))[3] == 0
            if i != 2:
                assert decoded.getpixel((i, 1)) == (0, 255, 0, 255)
                assert decoded.getpixel((i, 2)) == (0, 0, 0, 255)
            else:
                assert decoded.getbbox() is None
            if i:
                assert decoded.getpixel((i - 1, 1))[3] == 0
