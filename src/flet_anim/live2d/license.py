"""Record that the person using Live2D accepted its agreements.

Live2D licenses its SDK to each user directly and forbids sublicensing, so
FletAnim cannot accept for anyone. Nothing of Live2D is downloaded, built or
loaded before the person at this computer agreed. The record stays in their
account and is never part of a project, a package or the runtime folder.
"""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from .._python import has_python

AGREEMENTS = {
    "Live2D Proprietary Software License Agreement (Cubism Core)": (
        "https://www.live2d.com/eula/live2d-proprietary-software-license-agreement_en.html"
    ),
    "Live2D Open Software License Agreement (Cubism Native Framework)": (
        "https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html"
    ),
}
PUBLISHING = "https://www.live2d.com/en/sdk/license/"


def hint() -> str:
    command = "Run python -m flet_anim build-live2d or call" if has_python() else "Call"
    return f"{command} anim.setup_live2d(page)"


def record_path() -> Path:
    """One record per user account. FLET_ANIM_CONFIG_DIR moves it."""
    if value := os.environ.get("FLET_ANIM_CONFIG_DIR"):
        base = Path(value).expanduser()
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "flet-anim"
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support/flet-anim"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "flet-anim"
    return base / "live2d-license.json"


def accepted() -> bool:
    """Whether this user accepted exactly the agreements that apply now."""
    try:
        record = json.loads(record_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(record, dict) and record.get("agreements") == list(AGREEMENTS.values())


def accept() -> Path:
    """Save the acceptance. Call this only after the user agreed, never on their behalf."""
    path = record_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "agreements": list(AGREEMENTS.values()),
        "accepted_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    part = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    part.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    part.replace(path)
    return path


def revoke() -> None:
    """Forget the acceptance. Live2D stays off until the user agrees again."""
    record_path().unlink(missing_ok=True)


def require() -> None:
    if not accepted():
        raise RuntimeError(f"Live2D needs your consent to its license agreements. {hint()}")


def ask() -> bool:
    """Show the agreements in a terminal and record an explicit yes."""
    print("Live2D support uses software that Live2D Inc. licenses to you directly:\n")
    for name, url in AGREEMENTS.items():
        print(f"  {name}\n  {url}\n")
    print("Publishing an application can need a separate license from Live2D:")
    print(f"  {PUBLISHING}\n")
    try:
        answer = input("Read both agreements. Type 'agree' to accept them: ")
    except EOFError:
        return False
    if answer.strip().lower() != "agree":
        return False
    print("Saved to", accept())
    return True
