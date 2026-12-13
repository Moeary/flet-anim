"""Flet main window with independent desktop pets. The preview stays in the app."""

import argparse
from pathlib import Path

import flet as ft

import flet_anim as anim

if __package__:
    from .studio import DEFAULT_SAMPLE, Studio
else:
    from studio import DEFAULT_SAMPLE, Studio


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, nargs="?", default=DEFAULT_SAMPLE)
    parser.add_argument("--atlas", type=Path)
    args = parser.parse_args()

    async def main(page: ft.Page):
        studio = Studio(page)
        page.title = "FletAnim · 桌面伙伴"
        page.add(studio.root)
        studio.pets.show()
        if args.model.is_dir():
            if not await studio.add_models(args.model):
                studio.load(DEFAULT_SAMPLE)
                page.show_dialog(
                    ft.SnackBar(ft.Text("没有找到 Live2D 或 Spine 模型，已载入示例。"))
                )
        else:
            studio.load(args.model, args.atlas)

    anim.run_desktop(main)


if __name__ == "__main__":
    run()
