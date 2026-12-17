"""Build an optional, deterministic source ZIP independently of the Python distribution."""

import hashlib
import tempfile
import zipfile
from pathlib import Path

from release_files import DIST, ROOT, VERSION

from flet_anim import fetch_examples
from flet_anim.examples import _ALL, _manifest, _read


def main():
    DIST.mkdir(exist_ok=True)
    name = f"FletAnim-Examples-{VERSION}"
    out = DIST / f"{name}.zip"
    with tempfile.TemporaryDirectory(dir=DIST) as work:
        tmp = Path(work)
        archive = tmp / out.name
        with zipfile.ZipFile(archive, "w") as files:
            revision = _manifest()["revision"]
            source = f"https://github.com/Moeary/flet-anim/tree/{revision}/examples\n"
            files.writestr(zipfile.ZipInfo(f"{name}/LICENSE"), (ROOT / "LICENSE").read_bytes())
            files.writestr(zipfile.ZipInfo(f"{name}/SOURCE.txt"), source)
            for rel in _ALL:
                files.writestr(
                    zipfile.ZipInfo(f"{name}/examples/{rel}"),
                    _read(ROOT / "examples", rel),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
        target = fetch_examples("all", source=archive, destination=tmp / "test")
        if any(_read(target, n) != _read(ROOT / "examples", n) for n in _ALL):
            raise RuntimeError("Example archive round trip failed")
        archive.replace(out)
    h = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix(".zip.sha256").write_text(f"{h}  {out.name}\n", encoding="ascii")
    print(f"Verified {len(_ALL)} optional example files in {out}")


if __name__ == "__main__":
    main()
