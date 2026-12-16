"""Start helper processes that do not run the application's main module again."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from multiprocessing.process import BaseProcess

_guard = threading.Lock()


def start(process: BaseProcess) -> None:
    """Start a spawned process whose target and arguments come from this package.

    By default, a spawned child imports the script of its parent. Flet scripts
    commonly end with a bare ft.run(main), which would open the application once more
    inside the renderer. Our workers never use that module, so leave it out. This
    also spares them the imports of the application.
    """
    from multiprocessing import spawn

    with _guard:
        prepare = spawn.get_preparation_data
        caller = threading.get_ident()

        def without_main(name):
            data = prepare(name)
            if threading.get_ident() == caller:
                data.pop("init_main_from_name", None)
                data.pop("init_main_from_path", None)
            return data

        spawn.get_preparation_data = without_main
        try:
            process.start()
        finally:
            spawn.get_preparation_data = prepare
