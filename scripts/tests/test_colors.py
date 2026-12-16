"""Colors of models in the spellings that Flet applications use."""

import flet as ft
import pytest

import flet_anim as anim
from flet_anim.core.tint import parse_color

RED = [0xF4 / 255, 0x43 / 255, 0x36 / 255]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("#f00", [1, 0, 0, 1]),
        ("#FF0000", [1, 0, 0, 1]),
        ("#ff000000", [1, 0, 0, 0]),
        ((1, 0, 0), [1, 0, 0, 1]),
        (ft.Colors.RED, [*RED, 1]),
        ("Red", [*RED, 1]),
        (ft.Colors.RED_500, [*RED, 1]),
        (ft.Colors.BLACK_54, [0, 0, 0, 0x8A / 255]),
        (ft.Colors.TRANSPARENT, [0, 0, 0, 0]),
        (ft.Colors.with_opacity(0.5, ft.Colors.RED), [*RED, 0.5]),
        (ft.Colors.with_opacity(0.25, "#ff0000"), [1, 0, 0, 0.25]),
    ],
)
def test_spellings(value, expected):
    assert parse_color(value) == pytest.approx(expected)
    assert parse_color(value, 3) == pytest.approx(expected[:3])


def test_every_color_of_flet_has_a_value_or_an_explanation():
    themed = 0
    for color in ft.Colors:
        try:
            assert len(parse_color(color)) == 4
        except ValueError as exc:
            assert "depends on the theme" in str(exc)
            themed += 1
    assert 40 <= themed < 60


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("ff0000", "not 'ff0000'"),
        ("#ff00", "#RRGGBB"),
        ("", "#RRGGBB"),
        ("rad", "Did you mean red"),
        ("red,2", "opacity"),
        ("red,nan", "opacity"),
        ("red,", "opacity"),
        ((1, 2, 3), "0..1"),
    ],
)
def test_wrong_colors_are_explained(value, message):
    with pytest.raises(ValueError, match=message):
        parse_color(value)


def test_models_take_flet_colors():
    spine = anim.Spine(anim.sample())
    spine.set_slot_color("slot-body", ft.Colors.RED)
    assert spine._take_commands()[0][2] == pytest.approx([*RED, 1])
