"""Threads of the library, apart from those of the application.

asyncio.to_thread() shares a few threads with the whole application, six on a
computer with two cores. Long jobs of the application would stop every player until
its renderer seems lost, and many players would hold up the application.
"""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import TypeVar

Result = TypeVar("Result")

# Starts a thread only when all others are busy.
_pool = ThreadPoolExecutor(max_workers=256, thread_name_prefix="FletAnim")


def in_thread(
    function: Callable[..., Result], *args: object, **options: object
) -> asyncio.Future[Result]:
    call = partial(function, *args, **options)
    return asyncio.get_running_loop().run_in_executor(_pool, call)
