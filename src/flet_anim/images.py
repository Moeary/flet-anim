"""Pillow image timelines, directories of frames and JSON or grid sprite sheets."""

import io
import json
import re
from pathlib import Path

from PIL import Image

from .core._paths import local_path
from .core.raster import RasterView, Timeline, rate, tag_frames

IMAGE_TYPES = {".png", ".apng", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tga", ".tiff", ".tif"}


def _natural(name):
    return tuple(
        (1, int(p)) if p.isdigit() else (0, p.casefold()) for p in re.split(r"([0-9]+)", name)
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


def _on(size, frame, at=None):
    """Place a smaller frame on the common canvas, so that every frame has the same scale."""
    if at is None:
        if frame.size == size:
            return frame
        at = (size[0] - frame.width) // 2, (size[1] - frame.height) // 2
    canvas = Image.new("RGBA", size)
    canvas.paste(frame, at)
    return canvas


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
                # Browsers show frames that claim 10 ms or less for 100 ms.
                ms = float(self.reader.info.get("duration", 0))
                ms = ms if ms > 10 else 100
                holds.append(1 / rate(frame_rate) if frame_rate is not None else ms / 1000)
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
                key=lambda p: _natural(p.name),
            )
        else:
            self.paths = [Path(p) for p in files]
        if not self.paths:
            raise ValueError("No image frames found")
        super().__init__([1 / rate(frame_rate)] * len(self.paths))
        self.size = (1, 1)
        for path in self.paths:
            with Image.open(path) as frame:
                self.size = max(self.size[0], frame.width), max(self.size[1], frame.height)

    def image(self, index):
        with Image.open(self.paths[index]) as frame:
            return _on(self.size, frame.convert("RGBA"))


def _rect(value):
    return tuple(int(value[k]) for k in ("x", "y", "w", "h"))


def _sequences(named):
    """Frame numbers by animation name."""
    if not isinstance(named, dict):
        raise ValueError("animations must map names to frame numbers, such as range(0, 4)")
    result = {}
    for name, frames in named.items():
        numbers = [] if isinstance(frames, str) else list(frames)
        if not isinstance(name, str) or not name or not numbers:
            raise ValueError(f"Invalid animation {name!r}: name at least one frame number")
        if not all(type(number) is int and number >= 0 for number in numbers):
            raise ValueError(f"Invalid animation {name!r}: use frame numbers from 0")
        result[name] = numbers
    return result


def _read_sheet(path):
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict):
        raise ValueError(f"Expected a sprite sheet description: {path.name}")
    return doc


def _frames(doc):
    """Names and records of one page, from an object by name or a list."""
    records = doc.get("frames", [])
    if isinstance(records, dict):
        return list(records.items())
    return [(record.get("filename"), record) for record in records]


def _pages(path, doc, image):
    """The textures of a sheet with their frames. Packing tools split large sheets."""
    if textures := doc.get("textures"):  # Phaser keeps all pages in one file.
        pages = [(path, page.get("image"), _frames(page)) for page in textures]
    else:
        pages = [(path, doc.get("meta", {}).get("image"), _frames(doc))]
        # PixiJS writes one file per page, and each file names the others.
        for name in doc.get("meta", {}).get("related_multi_packs") or []:
            other = path.parent / name
            if not other.is_file():
                raise ValueError(f"Missing page of the sprite sheet: {name}")
            page = _read_sheet(other)
            pages.append((other, page.get("meta", {}).get("image"), _frames(page)))
    if image is not None:
        if len(pages) > 1:
            raise ValueError("Open the JSON file itself when a sprite sheet has several pages")
        return [image], [(0, *frame) for frame in pages[0][2]]
    if not all(name and isinstance(name, str) for _, name, _ in pages):
        raise ValueError("The sprite sheet does not name its image")
    frames = [(n, *frame) for n, (_, _, page) in enumerate(pages) for frame in page]
    if len(pages) > 1 and all(isinstance(name, str) for _, name, _ in frames):
        # The tools fill pages by size, so only the names tell the order.
        frames.sort(key=lambda frame: _natural(frame[1]))
    return [file.parent / name for file, name, _ in pages], frames


class SheetSource(Timeline):
    def __init__(
        self, src, frame_size, frame_rate, tag, metadata, frame_count=None, animations=None
    ):
        file = Path(src)
        description = (
            Path(metadata) if metadata else file if file.suffix.lower() == ".json" else None
        )
        tags = {}
        files = [file]
        if description:
            doc = _read_sheet(description)
            meta = doc.get("meta", {})
            files, frames = _pages(description, doc, None if file == description else file)
            self.records = [record for _, _, record in frames]
            self.pages = [page for page, _, _ in frames]
            numbers = {name: index for index, (_, name, _) in enumerate(frames)}
            for name, frames in doc.get("animations", {}).items():
                if missing := [frame for frame in frames if frame not in numbers]:
                    raise ValueError(f"Animation {name!r} needs the missing frame {missing[0]!r}")
                tags[name] = [numbers[frame] for frame in frames]
            for t in meta.get("frameTags", []):
                tags[t["name"]] = tag_frames(t["from"], t["to"], t.get("direction", "forward"))
            durations = [
                1 / rate(frame_rate)
                if frame_rate is not None
                else float(r.get("duration", 100)) / 1000
                for r in self.records
            ]
        self.bitmaps = []
        for path in files:
            with Image.open(path) as raw:
                self.bitmaps.append(raw.convert("RGBA"))
        if not description:
            bitmap = self.bitmaps[0]
            if (
                not frame_size
                or len(frame_size) != 2
                or not all(type(v) is int and v > 0 for v in frame_size)
            ):
                raise ValueError("A grid requires frame_size=(width, height)")
            w, h = frame_size
            if bitmap.width % w or bitmap.height % h:
                raise ValueError("Grid size must divide the sprite sheet exactly")
            cells = bitmap.width // w * (bitmap.height // h)
            if cells > 100000:
                raise ValueError("Sprite sheet exceeds 100000 grid frames")
            count = cells if frame_count is None else frame_count
            if count > cells:
                raise ValueError(f"The sprite sheet has {cells} cells, not {count}")
            self.records = [
                {"frame": {"x": x, "y": y, "w": w, "h": h}}
                for y in range(0, bitmap.height, h)
                for x in range(0, bitmap.width, w)
            ][:count]
            self.pages = [0] * count
            durations = [1 / rate(12 if frame_rate is None else frame_rate)] * count
        elif frame_count is not None:
            raise ValueError("frame_count is for grids. The JSON file lists its own frames")
        super().__init__(durations, tags | (animations or {}), tag)
        # image() reports a frame outside the texture. Do not make room for it here.
        limit = max(8192, *(side for bitmap in self.bitmaps for side in bitmap.size))
        sizes = [self._size(record) for record in self.records]
        sizes = [size for size in sizes if max(size) <= limit] or [(1, 1)]
        self.size = max(w for w, _ in sizes), max(h for _, h in sizes)

    @staticmethod
    def _size(record):
        whole = record["sourceSize"] if record.get("trimmed") and "sourceSize" in record else None
        size = tuple(int((whole or record["frame"])[k]) for k in ("w", "h"))
        if whole and not all(0 < side <= 8192 for side in size):
            raise ValueError("Invalid source canvas size")
        return size

    def image(self, index):
        record, bitmap = self.records[index], self.bitmaps[self.pages[index]]
        x, y, w, h = _rect(record["frame"])
        if record.get("rotated"):
            # TexturePacker records unrotated w/h for clockwise-packed sprites.
            w, h = h, w
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > bitmap.width or y + h > bitmap.height:
            raise ValueError(f"Sprite {index} is outside its source texture")
        part = bitmap.crop((x, y, x + w, y + h))
        if record.get("rotated"):
            part = part.transpose(Image.Transpose.ROTATE_90)
        if record.get("trimmed") and "sourceSize" in record:
            pos = record["spriteSourceSize"]
            part = _on(self._size(record), part, (pos["x"], pos["y"]))
        return _on(self.size, part)

    def close(self):
        for bitmap in self.bitmaps:
            bitmap.close()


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
            files = [str(local_path(f).resolve()) for f in src]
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
            files = [str(local_path(f).resolve()) for f in src]
            self._options["files"] = files
            super().reload(Path(files[0]).parent)
        else:
            if src is not None:
                self._options["files"] = None
            super().reload(src)


class SpriteSheet(RasterView):
    """TexturePacker, PixiJS or Aseprite JSON, or a regular row-major grid.

    frame_count leaves out empty cells at the end of a grid. animations names sequences
    of frames, such as {"left": range(0, 4), "right": range(4, 8)}.
    """

    def __init__(
        self,
        src,
        *,
        frame_size=None,
        frame_rate=None,
        tag=None,
        metadata=None,
        frame_count=None,
        animations=None,
        **kwargs,
    ):
        if frame_count is not None and (type(frame_count) is not int or frame_count < 1):
            raise ValueError("frame_count must be a positive whole number")
        super().__init__(
            src,
            SheetSource,
            options={
                "frame_size": frame_size,
                "frame_rate": frame_rate,
                "tag": tag,
                "metadata": str(local_path(metadata).resolve()) if metadata else None,
                "frame_count": frame_count,
                "animations": None if animations is None else _sequences(animations),
            },
            **kwargs,
        )
