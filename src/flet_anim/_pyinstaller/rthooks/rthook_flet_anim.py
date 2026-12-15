"""Runs before the application. A renderer process must not start the application again.

PyInstaller's own hook only prepares freeze_support(), which the application would
have to call, and it may run later than this one. So recognize both kinds of helper
processes here.
"""

import sys
from multiprocessing import spawn

spawn.freeze_support()  # Renderer processes. Does not return in one.

if "-c" in sys.argv[1:-1]:
    command = sys.argv[sys.argv.index("-c") + 1]
    if command.startswith("from multiprocessing.resource_tracker import main;main("):
        from multiprocessing.resource_tracker import main

        main(int(command.rpartition("(")[2].rstrip(")")))
        sys.exit()
