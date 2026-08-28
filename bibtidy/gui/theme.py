"""The Tokyo Night ("Night" variant) color palette.

Values are copied verbatim from upstream, not re-derived: ``night.lua``
overrides three keys of ``storm.lua``.
https://github.com/folke/tokyonight.nvim/blob/main/lua/tokyonight/colors/storm.lua
https://github.com/folke/tokyonight.nvim/blob/main/lua/tokyonight/colors/night.lua

Names match the upstream Lua keys so the mapping stays greppable back to
source. Only a handful are used by the first window; the rest exist now so
later screens (validation errors, dedup verdicts, ...) pull from the same
palette instead of re-deriving colors.
"""
from __future__ import annotations

from typing import Any

import flet as ft

BG = "#1a1b26"
BG_DARK = "#16161e"
BG_DARK1 = "#0C0E14"
BG_HIGHLIGHT = "#292e42"

FG = "#c0caf5"
FG_DARK = "#a9b1d6"
FG_GUTTER = "#3b4261"

BLUE = "#7aa2f7"
BLUE0 = "#3d59a1"
BLUE1 = "#2ac3de"
BLUE2 = "#0db9d7"
BLUE5 = "#89ddff"
BLUE6 = "#b4f9f8"
BLUE7 = "#394b70"

CYAN = "#7dcfff"
TEAL = "#1abc9c"
GREEN = "#9ece6a"
GREEN1 = "#73daca"
GREEN2 = "#41a6b5"

RED = "#f7768e"
RED1 = "#db4b4b"
ORANGE = "#ff9e64"
YELLOW = "#e0af68"

MAGENTA = "#bb9af7"
MAGENTA2 = "#ff007c"
PURPLE = "#9d7cd8"

COMMENT = "#565f89"
DARK3 = "#545c7e"
DARK5 = "#737aa2"
TERMINAL_BLACK = "#414868"

GIT_ADD = "#449dab"
GIT_CHANGE = "#6183bb"
GIT_DELETE = "#914c54"


def theme() -> ft.Theme:
    """The bibtidy GUI's Tokyo Night theme: dark background, blue accent.

    Flet's ``ColorScheme`` is Material 3, which has no ``background`` field —
    ``surface`` is the base app background; ``surface_container`` is for raised
    panels/cards.
    """
    return ft.Theme(
        color_scheme=ft.ColorScheme(
            primary=BLUE,
            on_primary=BG,
            surface=BG,
            on_surface=FG,
            on_surface_variant=FG_DARK,
            surface_container=BG_HIGHLIGHT,
            outline=FG_GUTTER,
            error=RED,
            on_error=BG,
        ),
    )


def textField(**options: Any) -> ft.TextField:
    """An ``ft.TextField`` in the GUI's colours; ``options`` go to the control.

    Flet text fields take their colours as individual keyword arguments rather
    than from the theme — there is no input-decoration theme to set them once —
    so without this every box in the edit panel repeats the same four lines. Pass
    ``border_color`` to override the default, as the panel does to flag a key.
    """
    colors: dict[str, Any] = {
        "color": FG,
        "bgcolor": BG_HIGHLIGHT,
        "border_color": FG_GUTTER,
        "cursor_color": BLUE,
    }
    return ft.TextField(**{
        **colors,
        **options
    })


def dropdown(**options: Any) -> ft.Dropdown:
    """An ``ft.Dropdown`` in the GUI's colours. Like :func:`textField`, minus the cursor."""
    colors: dict[str, Any] = {
        "color": FG,
        "bgcolor": BG_HIGHLIGHT,
        "border_color": FG_GUTTER,
    }
    return ft.Dropdown(**{
        **colors,
        **options
    })
