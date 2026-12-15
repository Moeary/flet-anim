"""Summarize macOS crash reports of the Flet client. `open` hides its exit status."""

import json
from pathlib import Path


def summarize(path: Path) -> str:
    _, body = path.read_text(encoding="utf-8").split("\n", 1)
    report = json.loads(body)
    thread = report["threads"][report.get("faultingThread", 0)]
    images = report["usedImages"]
    lines = [path.name, f"  {report.get('exception')} {report.get('termination')}"]
    for frame in thread["frames"][:25]:
        image = images[frame["imageIndex"]].get("name")
        lines.append(f"  {image} {frame.get('symbol') or hex(frame['imageOffset'])}")
    return "\n".join(lines)


if __name__ == "__main__":
    folder = Path.home() / "Library/Logs/DiagnosticReports"
    reports = sorted(folder.glob("Flet-*.ips"))
    print(f"{len(reports)} Flet crash reports")
    for report in reports:
        try:
            print(summarize(report))
        except (ValueError, KeyError, IndexError, OSError) as exc:
            print(report.name, "could not be read:", repr(exc))
