"""Name the Flet extra that matches the installed Flet."""

from importlib.metadata import PackageNotFoundError, version


def requirement(extra: str) -> str:
    """Flet releases its clients in step, so a hint must not change the version."""
    try:
        return f"flet[{extra}]=={version('flet')}"
    except PackageNotFoundError:  # Packaged applications may drop the metadata.
        return f"flet[{extra}]"
