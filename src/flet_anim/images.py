"""Pillow image timelines, directories of frames and JSON or grid sprite sheets."""

import io
import json
import re
from pathlib import Path

from PIL import Image

from .core.raster import RasterView, Timeline, rate, tag_frames

IMAGE_TYPES = {".png", ".apng", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tga", ".tiff", ".tif"}


def _natural(path):
    return tuple(
        (1, int(p)) if p.isdigit() else (0, p.casefold()) for p in re.split(r"([0-9]+)", path.name)
    )


def _open_image(src):
    reader = Image.open(src)
    # Some animated WebP encoders omit the VP8X alpha hint for fully
    # opaque frame rectangles on a transparent canvas. Pillow then
    # discards the decoder's alpha channel. Request RGBA on an in-memory
    # copy only. The original file and compressed pixel data stay intact.
    if (
        reader.format == "WEBP"
        and reader.mode == "RGB"
        and getattr(reader, "is_animated", False)
        and reader.info.get("background", (255,))[-1] == 0
    ):
        reader.close()
        data = io.BytesIO(Path(src).read_bytes())
        head = data.read(21)
        if len(head) == 21 and head[8:16] == b"WEBPVP8X" and head[20] & 0x02:
            data.seek(20)
            data.write(bytes([head[20] | 0x10]))
        data.seek(0)
        return Image.open(data)
    return reader


class ImageSource(Timeline):
    def __init__(self, src, frame_rate=None):
        self.path = src
        self.reader = _open_image(src)
        try:
            self.first = 1 if self.reader.info.get("default_image") else 0
            holds = []
            for index in range(self.first, getattr(self.reader, "n_frames", 1)):
                self.reader.seek(index)
                # Pillow populates WebP timestamps when the frame is decoded.
                if self.reader.format == "WEBP":
                    self.reader.load()
                ms = float(self.reader.info.get("duration", 0) or 100)
                holds.append(
                    1 / rate(frame_rate) if frame_rate is not None else max(ms / 1000, 0.001)
                )
            super().__init__(holds)
            self.info.update(format=self.reader.format, size=self.reader.size)
        except BaseException:
            self.close()
            raise

    def image(self, index):
        # Some Pillow versions leave the APNG sequence counter at the
        # previous offset after a backward seek. Reopen at the loop boundary.
        if self.reader.format == "PNG" and index + self.first < self.reader.tell():
            self.reader.close()
            self.reader = Image.open(self.path)
        self.reader.seek(index + self.first)
        return self.reader.convert("RGBA")

    def close(self):
        self.reader.close()


class DirectorySource(Timeline):
    def __init__(self, src, frame_rate, pattern, files):
        if files is None:
            folder = Path(src)
            if not folder.is_dir():
                raise ValueError(f"Expected a frame directory: {folder}")
            self.paths = sorted(
                (
                    p
                    for p in folder.glob(pattern)
                    if p.is_file() and p.suffix.lower() in IMAGE_TYPES
                ),
                key=_natural,
            )
        else:
            self.paths = [Path(p) for p in files]
        if not self.paths:
            raise ValueError("No image frames found")
        super().__init__([1 / rate(frame_rate)] * len(self.paths))

    def image(self, index):
        with Image.open(self.paths[index]) as frame:
            return frame.convert("RGBA")


def _rect(value):
    return tuple(int(value[k]) for k in ("x", "y", "w", "h"))


class SheetSource(Timeline):
    def __init__(self, src, frame_size, frame_rate, tag, metadata):
        file = Path(src)
        description = (
            Path(metadata) if metadata else file if file.suffix.lower() == ".json" else None
        )
        tags = {}
        if description:
            doc = json.loads(description.read_text(encoding="utf-8-sig"))
            meta = doc.get("meta", {})
            if file == description:
                file = description.parent / meta["image"]
            records = doc.get("frames", [])
            self.records = list(records.values()) if isinstance(records, dict) else records
            for t in meta.get("frameTags", []):
                tags[t["name"]] = tag_frames(t["from"], t["to"], t.get("direction", "forward"))
            durations = [
                1 / rate(frame_rate)
                if frame_rate is not None
                else float(r.get("duration", 100)) / 1000
                for r in self.records
            ]
        with Image.open(file) as raw:
            self.bitmap = raw.convert("RGBA")
        if not description:
            if (
                not frame_size
                or len(frame_size) != 2
                or not all(type(v) is int and v > 0 for v in frame_size)
            ):
                raise ValueError("A grid requires frame_size=(width, height)")
            w, h = frame_size
            if self.bitmap.width % w or self.bitmap.height % h:
                raise ValueError("Grid size must divide the sprite sheet exactly")
            count = self.bitmap.width // w * (self.bitmap.height // h)
            if count > 100000:
                raise ValueError("Sprite sheet exceeds 100000 grid frames")
            self.records = [
                {"frame": {"x": x, "y": y, "w": w, "h": h}}
                for y in range(0, self.bitmap.height, h)
                for x in range(0, self.bitmap.width, w)
            ]
            durations = [1 / rate(12 if frame_rate is None else frame_rate)] * count
        super().__init__(durations, tags, tag)

    def image(self, index):
        record = self.records[index]
        x, y, w, h = _rect(record["frame"])
        if record.get("rotated"):
            # TexturePacker records unrotated w/h for clockwise-packed sprites.
            w, h = h, w
        if (
            x < 0
            or y < 0
            or w < 1
            or h < 1
            or x + w > self.bitmap.width
            or y + h > self.bitmap.height
        ):
            raise ValueError(f"Sprite {index} is outside its source texture")
        part = self.bitmap.crop((x, y, x + w, y + h))
        if record.get("rotated"):
            part = part.transpose(Image.Transpose.ROTATE_90)
        if record.get("trimmed") and "sourceSize" in record:
            size = record["sourceSize"]
            if not all(0 < int(size[k]) <= 8192 for k in ("w", "h")):
                raise ValueError("Invalid source canvas size")
            target = Image.new("RGBA", (size["w"], size["h"]))
            pos = record["spriteSourceSize"]
            target.paste(part, (pos["x"], pos["y"]))
            return target
        return part

    def close(self):
        self.bitmap.close()


class AnimatedImage(RasterView):
    """GIF, animated WebP and PNG/APNG. Respect per-frame timings by default."""

    def __init__(self, src, *, frame_rate=None, **kwargs):
        super().__init__(src, ImageSource, options={"frame_rate": frame_rate}, **kwargs)


class Gif(AnimatedImage):
    """Animated GIF control."""


class ImageSequence(RasterView):
    """Natural numeric directory ordering, or the order of an explicit file list."""

    def __init__(self, src, *, frame_rate=24, pattern="*", **kwargs):
        files = None
        if isinstance(src, (list, tuple)):
            if not src:
                raise ValueError("A sequence cannot be empty")
            files = [str(Path(f).expanduser().resolve()) for f in src]
            src = Path(files[0]).parent
        super().__init__(
            src,
            DirectorySource,
            options={"frame_rate": frame_rate, "pattern": pattern, "files": files},
            **kwargs,
        )

    def reload(
        self, src: str | Path | list[str | Path] | tuple[str | Path, ...] | None = None
    ) -> None:
        """Replace a directory or ordered file list, or reload the same selection."""
        if isinstance(src, (list, tuple)):
            if not src:
                raise ValueError("A sequence cannot be empty")
            files = [str(Path(f).expanduser().resolve()) for f in src]
            self._options["files"] = files
            super().reload(Path(files[0]).parent)
        else:
            if src is not None:
                self._options["files"] = None
            super().reload(src)


class SpriteSheet(RasterView):
    """TexturePacker or Aseprite JSON, or a regular row-major grid."""

    def __init__(self, src, *, frame_size=None, frame_rate=None, tag=None, metadata=None, **kwargs):
        super().__init__(
            src,
            SheetSource,
            options={
                "frame_size": frame_size,
                "frame_rate": frame_rate,
                "tag": tag,
                "metadata": str(Path(metadata).resolve()) if metadata else None,
            },
            **kwargs,
        )
