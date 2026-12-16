"""Names and arguments in the documentation must exist."""

import ast
import inspect
import re
import textwrap
from pathlib import Path

import flet as ft
import pytest

import flet_anim as anim

ROOT = Path(__file__).resolve().parents[2]
BLOCK = re.compile(r"^ *```python\n(.*?)^ *```", re.S | re.M)
FILES = [path for path in (*ROOT.glob("*.md"), *ROOT.glob("docs/**/*.md")) if path.is_file()]
PAGES = {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in FILES}


def lookup(node):
    if isinstance(node, ast.Name):
        return {"anim": anim, "ft": ft}.get(node.id)
    if isinstance(node, ast.Attribute) and (owner := lookup(node.value)) is not None:
        return getattr(owner, node.attr)
    return None


@pytest.mark.parametrize("page", [name for name, text in PAGES.items() if BLOCK.search(text)])
def test_documented_code_matches_the_library(page):
    for block in BLOCK.findall(PAGES[page]):
        # Examples may await at the top level.
        code = "async def example():\n" + textwrap.indent(textwrap.dedent(block), "    ")
        for node in ast.walk(ast.parse(code)):
            if isinstance(node, ast.Attribute):
                lookup(node)
            elif isinstance(node, ast.Call) and callable(target := lookup(node.func)):
                names = {item.arg: None for item in node.keywords if item.arg}
                inspect.signature(target).bind_partial(**names)
