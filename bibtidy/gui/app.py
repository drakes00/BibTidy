"""The bibtidy GUI's main window: a searchable, sortable entry table."""
from __future__ import annotations

from functools import partial
from pathlib import Path

import flet as ft

from ..core import Entry, Library, parseFile, search, sortedEntries
from . import theme as tokyoNight
from .table import SORT_FIELDS, buildTable


class _State:
    """The window's mutable view state: the library plus the active search/sort."""

    def __init__(self, library: Library) -> None:
        self.library = library
        self.query = ""
        self.sortColumnIndex: int | None = None
        self.sortAscending = False

    def visibleEntries(self) -> list[Entry]:
        """The entries to show: filtered by `query`, then sorted if a column was clicked."""
        if self.query.strip():
            try:
                entries = search(self.library, self.query)
            except ValueError:
                entries = list(self.library)
        else:
            entries = list(self.library)

        field = SORT_FIELDS[self.sortColumnIndex] if self.sortColumnIndex is not None else None
        if field is not None:
            entries = sortedEntries(
                Library(entries), sortBy=[field], reverse=not self.sortAscending
            )
        return entries


def main(page: ft.Page, library: Library) -> None:
    """The Flet app target: a themed window with a search box and entry table."""
    page.title = "bibtidy"
    page.window.width = 1000
    page.window.height = 700
    page.theme = tokyoNight.theme()
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = tokyoNight.BG
    page.scroll = ft.ScrollMode.AUTO

    state = _State(library)
    tableHolder = ft.Column()

    def render() -> None:
        tableHolder.controls = [
            buildTable(
                state.visibleEntries(),
                onSort=handleSort,
                sortColumnIndex=state.sortColumnIndex,
                sortAscending=state.sortAscending,
            )
        ]
        tableHolder.update()

    def handleSearchChange(event: ft.Event[ft.TextField]) -> None:
        state.query = event.control.value or ""
        render()

    def handleSort(event: ft.DataColumnSortEvent) -> None:
        state.sortColumnIndex = event.column_index
        state.sortAscending = event.ascending
        render()

    searchField = ft.TextField(
        hint_text="author:smith year:2020 tag:reading-list",
        label="Search",
        color=tokyoNight.FG,
        bgcolor=tokyoNight.BG_HIGHLIGHT,
        border_color=tokyoNight.FG_GUTTER,
        cursor_color=tokyoNight.BLUE,
        on_change=handleSearchChange,
    )

    page.add(searchField, tableHolder)
    render()


def run(path: Path) -> None:
    """Parse `path` and launch the window (blocks until closed)."""
    library = parseFile(path)
    ft.run(partial(main, library=library))
