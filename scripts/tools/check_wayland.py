"""Test native GTK Wayland clients inside a private Weston desktop on X11."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    if sys.platform != "linux" or not os.getenv("DISPLAY"):
        raise SystemExit("Use Linux with an X11 test display or Xvfb for nested Weston")
    weston = shutil.which("weston")
    if not weston or not shutil.which("dbus-run-session"):
        raise SystemExit("Install Weston and dbus-run-session")
    version = subprocess.check_output([weston, "--version"], text=True).strip()
    print("Starting", version, flush=True)
    major = int(version.split()[-1].split(".")[0])
    with tempfile.TemporaryDirectory(prefix="flet-anim-weston-") as work:
        socket = Path(work) / "wayland-flet"
        env = dict(os.environ, XDG_RUNTIME_DIR=work)
        env.pop("WAYLAND_DISPLAY", None)
        compositor = subprocess.Popen(
            [
                weston,
                "--backend=x11-backend.so",
                "--shell=desktop-shell.so",
                "--width=1380",
                "--height=890",
                "--renderer=pixman" if major >= 12 else "--use-pixman",
                "--no-config",
                "--idle-time=0",
                f"--socket={socket.name}",
            ],
            env=env,
        )
        try:
            start = time.monotonic()
            while not socket.is_socket():
                if compositor.poll() is not None or time.monotonic() - start > 25:
                    raise RuntimeError("Weston did not create its display socket")
                time.sleep(0.1)
            env.update(WAYLAND_DISPLAY=socket.name, XDG_SESSION_TYPE="wayland")
            for key in (
                "DISPLAY",
                "GDK_BACKEND",
                "PYOPENGL_PLATFORM",
                "EGL_PLATFORM",
                "PYGLFW_LIBRARY_VARIANT",
            ):
                env.pop(key, None)
            for script in (
                "scripts/tools/check_actions.py",
                "examples/gallery_check.py",
                "scripts/tools/check_pet.py",
            ):
                subprocess.run(
                    ["dbus-run-session", "--", sys.executable, "-u", script],
                    env=env,
                    cwd=ROOT,
                    check=True,
                    timeout=600,
                )
                if compositor.poll() is not None:
                    raise RuntimeError("Wayland compositor exited during the test")
            print("Wayland gallery and companion windows passed", flush=True)
        finally:
            if compositor.poll() is None:
                compositor.terminate()
                try:
                    compositor.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    compositor.kill()
                    compositor.wait()


if __name__ == "__main__":
    main()
