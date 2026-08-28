"""Builds the entry table shown in the main window."""
from __future__ import annotations

from collections.abc import Callable, Iterable

import flet as ft

from ..core import Entry, renderText
from . import theme as tokyoNight

_COLUMNS = ("#", "Key", "Author", "Title", "Year")

#: The `bibtidy.core.sortedEntries` criterion each column sorts by, in the
#: same order as `_COLUMNS` — `DataColumnSortEvent.column_index` indexes here.
#: `#` is a running count of the visible rows, not an entry field, so it has
#: no sort criterion and isn't wired to `on_sort`.
SORT_FIELDS = (None, "key", "author", "title", "year")


def _row(entry: Entry) -> tuple[str, str, str, str]:
    """The four display columns for one entry.

    Author falls back to ``editor`` and year falls back to ``date``, mirroring
    the CLI search table's convention (``bibtidy/cli/commands.py`` `_resultRow`)
    so the two interfaces don't disagree about which field wins. Each value is
    passed through :func:`bibtidy.core.renderText`, so LaTeX accents and
    case-protection braces show as real text — the underlying `Entry` is
    untouched; this only affects what the table shows.
    """
    return (
        renderText(entry.key),
        renderText(entry.get("author") or entry.get("editor") or ""),
        renderText(entry.get("title") or ""),
        renderText(entry.get("year") or entry.get("date") or ""),
    )


def _cellText(value: str) -> ft.Text:
    """A table cell's text, colored to match the Tokyo Night theme."""
    return ft.Text(value=value, color=tokyoNight.FG)


def buildTable(
    entries: Iterable[Entry],
    *,
    onSort: Callable[[ft.DataColumnSortEvent], None] | None = None,
    sortColumnIndex: int | None = None,
    sortAscending: bool = False,
    onSelect: Callable[[Entry], None] | None = None,
    selectedEntry: Entry | None = None,
) -> ft.DataTable:
    """A Tokyo Night-styled table of `entries`, one row each.

    Rebuilt fresh on every search/sort change rather than mutated in place, so
    `sortColumnIndex`/`sortAscending` (the little header sort arrow) always
    matches the entries actually shown.

    Each row carries its `Entry` in `DataRow.data` and reports clicks through
    `onSelect`, which is what lets the edit panel know what to show. `Entry`
    compares by value and duplicate citation keys are legal, so the highlighted
    row is matched by identity rather than equality.
    """
    border = ft.BorderSide(width=1, color=tokyoNight.FG_GUTTER)

    def rowFor(position: int, entry: Entry) -> ft.DataRow:
        return ft.DataRow(
            cells=[ft.DataCell(content=_cellText(value)) for value in (str(position), *_row(entry))],
            data=entry,
            selected=entry is selectedEntry,
            color={
                ft.ControlState.SELECTED: tokyoNight.BG_HIGHLIGHT
            },
            on_select_change=(lambda _event, entry=entry: onSelect(entry)) if onSelect else None,
        )

    return ft.DataTable(
        columns=[
            ft.DataColumn(
                label=ft.Text(value=name, weight=ft.FontWeight.BOLD, color=tokyoNight.FG),
                on_sort=onSort if field is not None else None,
            ) for name, field in zip(_COLUMNS, SORT_FIELDS)
        ],
        rows=[rowFor(position, entry) for position, entry in enumerate(entries, start=1)],
        sort_column_index=sortColumnIndex,
        sort_ascending=sortAscending,
        bgcolor=tokyoNight.BG,
        heading_row_color=tokyoNight.BG_HIGHLIGHT,
        border=ft.Border(top=border, right=border, bottom=border, left=border),
        vertical_lines=border,
        horizontal_lines=border,
        border_radius=8,
    )
