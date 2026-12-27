"""Check Android service discovery and package contents without an SDK or a device."""

import io
import xml.etree.ElementTree as xml
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ANDROID = "{http://schemas.android.com/apk/res/android}"


def test_android_wallpaper_is_a_local_system_service():
    manifest = xml.parse(ROOT / "android/wallpaper/AndroidManifest.xml")
    assert not manifest.findall("uses-permission")
    app = manifest.find("application")
    assert app.get(ANDROID + "allowBackup") == "false"
    service = app.find("service")
    assert service.get(ANDROID + "permission") == "android.permission.BIND_WALLPAPER"
    assert service.get(ANDROID + "exported") == "true"
    assert service.get(ANDROID + "process") != app.get(ANDROID + "process")
    action = service.find("intent-filter/action")
    assert action.get(ANDROID + "name") == "android.service.wallpaper.WallpaperService"
    metadata = service.find("meta-data")
    assert metadata.get(ANDROID + "name") == "android.service.wallpaper"
    assert metadata.get(ANDROID + "resource") == "@xml/wallpaper"


@pytest.mark.parametrize(
    "change,error",
    [
        ("none", None),
        ("no_code", "Incomplete Android application"),
        ("missing_abi", "runtime set"),
        ("extra_model", "assets"),
        ("wrong_sample", "Sample changed"),
        ("empty_notice", "Empty Android notice"),
    ],
)
def test_android_wallpaper_payload(tmp_path, monkeypatch, change, error):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import build_android_wallpaper as android

    sample = io.BytesIO()
    with zipfile.ZipFile(sample, "w") as lumi:
        for name in ("lumi.json", "lumi.atlas", "lumi.png"):
            data = (ROOT / "examples/lumi" / name).read_bytes()
            if change == "wrong_sample" and name == "lumi.png":
                data = b"wrong image"
            lumi.writestr(name, data)

    apk = tmp_path / "wallpaper.apk"
    with zipfile.ZipFile(apk, "w") as archive:
        archive.writestr("AndroidManifest.xml", b"manifest")
        archive.writestr("resources.arsc", b"resources")
        if change != "no_code":
            archive.writestr("classes.dex", b"code")
        for name in ("NOTICE", "NOTICE.toolchain", "licenses.txt"):
            empty = change == "empty_notice" and name == "licenses.txt"
            archive.writestr(f"assets/{name}", b"" if empty else b"terms")
        archive.writestr("assets/lumi.zip", sample.getvalue())
        if change == "extra_model":
            archive.writestr("assets/other.zip", b"not bundled")
        for abi in android.ABIS:
            if change == "missing_abi" and abi == "x86_64":
                continue
            archive.writestr(f"lib/{abi}/libLive2DCubismCore.so", b"core")
            archive.writestr(f"lib/{abi}/libfletwall.so", b"bridge")
            for version in (38, 40, 41, 42, 43):
                archive.writestr(f"lib/{abi}/libfletspine{version}.so", b"spine")
    if error is None:
        android.verify_payload(apk, android.ABIS)
    else:
        with pytest.raises(ValueError, match=error):
            android.verify_payload(apk, android.ABIS)
