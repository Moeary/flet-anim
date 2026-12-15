"""Print the changelog section for the current version and check an optional tag."""

import argparse
import re

from release_files import ROOT, VERSION


def notes(text: str, version: str) -> str:
    match = re.search(
        rf"^## {re.escape(version)}(?: [^\n]*)?\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if not match or not match[1].strip():
        raise SystemExit(f"CHANGELOG.md has no notes for {version}")
    return match[1].strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Require this tag to name the package version")
    args = parser.parse_args()
    if args.tag is not None and args.tag != f"v{VERSION}":
        raise SystemExit(f"Tag {args.tag} does not match version {VERSION}")
    print(notes((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), VERSION))


if __name__ == "__main__":
    main()
