"""Frame comparisons shared by the native graphics tests."""

from itertools import islice

import pytest


@pytest.fixture
def assert_same_pose():
    def compare(actual, expected):
        assert (actual.width, actual.height) == (expected.width, expected.height)
        left, right = actual.pixels, expected.pixels
        if left == right:
            return
        # Apple Software Renderer differs by one 8-bit RGB level at a single
        # subpixel edge on an otherwise identical pose. This allowance is for
        # the entire image, not per channel or per pixel. Alpha stays exact.
        error = sum(abs(x - y) for x, y in zip(left, right, strict=True))
        if error > 1:
            changed = (
                (i // 4, "RGBA"[i % 4], a, b)
                for i, (a, b) in enumerate(zip(left, right, strict=True))
                if a != b
            )
            pytest.fail(
                f"Restored pose total absolute RGBA error: {error}. "
                f"First changes (pixel, channel, actual, expected): {list(islice(changed, 8))}"
            )
        assert left[3::4] == right[3::4], "A restored pose changed coverage"
        print(f"Restored pose rounding difference: {error} in {len(left)} bytes")

    return compare
