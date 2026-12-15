"""Fault injection against copies of a built release. Run via the pypi-check task."""

import base64
import csv
import hashlib
import io
import tarfile
import zipfile

import check_pypi as check
import pytest
from release_files import MAIN_WHEEL, SDIST, VERSION


def wheel_copy(tmp_path, changes, *, refresh_record):
    with zipfile.ZipFile(MAIN_WHEEL) as src:
        files = {name: src.read(name) for name in src.namelist()}
    files.update(changes)
    if refresh_record:
        record = f"{check.INFO}/RECORD"
        data = io.StringIO()
        writer = csv.writer(data, lineterminator="\n")
        for name, content in files.items():
            if name != record:
                h = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode().rstrip("=")
                writer.writerow([name, "sha256=" + h, str(len(content))])
        writer.writerow([record, "", ""])
        files[record] = data.getvalue().encode()
    altered = tmp_path / "copy.whl"
    with zipfile.ZipFile(altered, "w") as dest:
        for name, content in files.items():
            dest.writestr(name, content)
    return altered


@pytest.mark.parametrize(
    "name,refresh_record,error",
    [
        ("flet_anim/actions.py", False, "Invalid RECORD"),
        ("flet_anim/untracked.py", False, "does not cover"),
        ("flet_anim/demo.png", True, "wheel payload"),
        ("flet_anim/vendor.dll", True, "wheel payload"),
        ("flet_anim/actions.py", True, "source does not match"),
        (f"{check.INFO}/WHEEL", True, "portable"),
    ],
)
def test_changed_wheel(tmp_path, name, refresh_record, error):
    wheel = wheel_copy(tmp_path, {name: b"unexpected"}, refresh_record=refresh_record)
    with pytest.raises(ValueError, match=error):
        check.check_pair(wheel, SDIST)


@pytest.mark.parametrize(
    "requirement,error",
    [
        ("numpy", "base dependencies"),
        ('glfw; sys_platform == "darwin"', "base dependencies on darwin"),
        ("package @ file:///tmp/other-package.whl", "Direct URL"),
    ],
)
def test_unwanted_requirements(requirement, error):
    with zipfile.ZipFile(MAIN_WHEEL) as src:
        metadata = src.read(f"{check.INFO}/METADATA")
    bad = metadata.replace(b"\n\n", f"\nRequires-Dist: {requirement}\n\n".encode(), 1)
    with pytest.raises(ValueError, match=error):
        check.check_metadata(bad)


@pytest.mark.parametrize("field", [b"License-Expression: Apache-2.0\n", b"License-File: LICENSE\n"])
def test_missing_license(field):
    with zipfile.ZipFile(MAIN_WHEEL) as src:
        metadata = src.read(f"{check.INFO}/METADATA")
    assert metadata.count(field) == 1
    with pytest.raises(ValueError, match="license metadata"):
        check.check_metadata(metadata.replace(field, b""))


def test_stale_description():
    with zipfile.ZipFile(MAIN_WHEEL) as src:
        with pytest.raises(ValueError, match="description is stale"):
            check.check_metadata(src.read(f"{check.INFO}/METADATA") + b"old")


@pytest.mark.parametrize("variant", ["metadata", "extra", "symlink"])
def test_invalid_source_distribution(tmp_path, variant):
    path = tmp_path / "copy.tar.gz"
    with tarfile.open(SDIST) as src, tarfile.open(path, "w:gz") as dest:
        for member in src.getmembers():
            with src.extractfile(member) as stream:
                if member.name.endswith("/PKG-INFO") and variant == "metadata":
                    data = stream.read() + b"changed"
                    member.size = len(data)
                    dest.addfile(member, io.BytesIO(data))
                else:
                    dest.addfile(member, stream)
        if variant != "metadata":
            extra = tarfile.TarInfo(f"{check.NAME}/extra")
            if variant == "symlink":
                extra.type = tarfile.SYMTYPE
                extra.linkname = "other"
            dest.addfile(extra, io.BytesIO())
    with pytest.raises(ValueError, match="source distribution|Source distribution"):
        check.check_pair(MAIN_WHEEL, path)


def test_preview_keeps_unrelated_files(monkeypatch, tmp_path):
    monkeypatch.setattr(check, "DIST", tmp_path)
    monkeypatch.setattr(check.subprocess, "run", lambda *a, **kw: None)
    target = tmp_path / "pypi" / VERSION
    target.mkdir(parents=True)
    extra = target / "unrelated.bin"
    extra.write_bytes(b"keep")
    with pytest.raises(ValueError, match="Unexpected files"):
        check.stage()
    assert extra.read_bytes() == b"keep" and list(target.iterdir()) == [extra]
