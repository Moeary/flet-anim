"""Help with misspelled names of animations, skins, bones and the like."""

from collections.abc import Iterable
from difflib import get_close_matches


def unknown(what: str, name: object, known: Iterable[str]) -> ValueError:
    """The error for a name that a model does not have, with similar or available ones."""
    names = [str(item) for item in known]
    lowered: dict[str, str] = {}
    for item in names:
        lowered.setdefault(item.lower(), item)
    close = [lowered[key] for key in get_close_matches(str(name).lower(), lowered, 3)]
    if close:
        hint = f"Did you mean {' or '.join(close)}?"
    elif names:
        rest = len(names) - 8
        hint = f"Available: {', '.join(names[:8])}" + (f" and {rest} more" if rest > 0 else "")
    else:
        hint = "There is none"
    return ValueError(f"Unknown {what}: {name}. {hint}")
