"""The bibtidy GUI's main window: a searchable, sortable entry table with an edit panel."""
from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path

import flet as ft

from ..core import (
    Entry,
    Library,
    addEntry,
    keyProblem,
    parseString,
    removeEntry,
    removeField,
    search,
    setField,
    sortedEntries,
    uniqueKey,
    unsupportedBlocks,
    writeFile,
)
from . import theme as tokyoNight
from .editor import buildEditor
from .table import SORT_FIELDS, buildTable


class _State:
    """The window's state: the library, where it came from, and the active view.

    Every mutation lives here rather than in a handler closure, so the editing
    behaviour can be exercised without a running Flet app — the same way
    `visibleEntries` already is. Each mutator reports whether it changed
    anything, which is what tells the window whether to save and redraw.
    """

    def __init__(self, library: Library, path: Path) -> None:
        self.library = library
        self.path = path
        self.query = ""
        self.sortColumnIndex: int | None = None
        self.sortAscending = False
        self.selected: Entry | None = None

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
            entries = sortedEntries(Library(entries), sortBy=[field], reverse=not self.sortAscending)
        return entries

    def selectedProblem(self) -> str:
        """What is wrong with the selected entry's citation key, if anything."""
        if self.selected is None:
            return ""
        return keyProblem(self.library, self.selected)

    def save(self) -> bool:
        """Write the library back to its file; return whether anything was written.

        Every committed edit saves — there is no dirty flag and no save button.
        The one exception is an entry whose key is blank: the writer would emit
        ``@misc{,`` and the parser drops a key-less entry, so saving then would
        lose the entry the user is in the middle of naming. The edit stays in
        memory and the panel flags the key; naming it saves normally.
        """
        if any(not entry.key.strip() for entry in self.library):
            return False
        writeFile(self.library, self.path)
        return True

    def select(self, entry: Entry | None) -> bool:
        """Make `entry` the one the edit panel shows."""
        if entry is self.selected:
            return False
        self.selected = entry
        return True

    def setKey(self, value: str) -> bool:
        """Rename the selected entry's citation key."""
        if self.selected is None or value == self.selected.key:
            return False
        self.selected.key = value
        return True

    def setType(self, value: str) -> bool:
        """Change the selected entry's type. Unknown types are accepted, as in the model."""
        if self.selected is None or value.lower() == self.selected.entryType:
            return False
        self.selected.entryType = value.lower()
        return True

    def setFieldValue(self, name: str, value: str) -> bool:
        """Store a raw field value on the selected entry.

        Blur fires whenever focus moves, so most commits carry an unchanged
        value; reporting those as no-ops keeps saving to one write per real edit
        and stops a redraw from swallowing the click that caused the blur.
        """
        if self.selected is None or self.selected.get(name) == value:
            return False
        setField(self.selected, name, value)
        return True

    def addField(self, name: str) -> bool:
        """Give the selected entry a new, empty field."""
        if self.selected is None or not name.strip() or self.selected.get(name) is not None:
            return False
        setField(self.selected, name, "")
        return True

    def dropField(self, name: str) -> bool:
        """Remove a field from the selected entry."""
        if self.selected is None or self.selected.get(name) is None:
            return False
        removeField(self.selected, name)
        return True

    def createEntry(self) -> bool:
        """Add a fresh entry, select it, and clear the search so it is visible."""
        self.selected = addEntry(self.library, "misc", uniqueKey(self.library))
        self.query = ""
        return True

    def deleteSelected(self) -> bool:
        """Remove the selected entry and leave nothing selected."""
        if self.selected is None:
            return False
        removeEntry(self.library, self.selected)
        self.selected = None
        return True


def main(page: ft.Page, library: Library, path: Path, warnings: tuple[str, ...] = ()) -> None:
    """The Flet app target: a themed window with a search box, entry table and edit panel."""
    page.title = f"bibtidy — {path.name}"
    page.window.width = 1000
    page.window.height = 700
    page.theme = tokyoNight.theme()
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = tokyoNight.BG
    page.padding = 12

    state = _State(library, path)
    tableHolder = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO)
    editorHolder = ft.Column()
    statusText = ft.Text(value="", color=tokyoNight.COMMENT, size=12)

    def render() -> None:
        problem = state.selectedProblem()
        tableHolder.controls = [
            buildTable(
                state.visibleEntries(),
                onSort=handleSort,
                sortColumnIndex=state.sortColumnIndex,
                sortAscending=state.sortAscending,
                onSelect=lambda entry: apply(lambda: state.select(entry), save=False),
                selectedEntry=state.selected,
            )
        ]
        editorHolder.controls = [
            buildEditor(
                state.selected,
                onKeyCommit=lambda value: apply(lambda: state.setKey(value)),
                onTypeChange=lambda value: apply(lambda: state.setType(value)),
                onFieldCommit=lambda name,
                value: apply(lambda: state.setFieldValue(name, value)),
                onFieldRemove=lambda name: apply(lambda: state.dropField(name)),
                onFieldAdd=lambda name: apply(lambda: state.addField(name)),
                onDelete=lambda: apply(state.deleteSelected),
                keyIsSuspect=bool(problem),
                keyProblem=problem,
            )
        ]
        searchField.value = state.query
        page.update()

    def apply(mutate: Callable[[], bool], save: bool = True) -> None:
        """Run a state change; save and redraw only if it changed something."""
        if not mutate():
            return
        if save:
            statusText.value = "" if state.save() else "Not saved: an entry has no citation key."
        render()

    def handleSearchChange(event: ft.Event[ft.TextField]) -> None:
        state.query = event.control.value or ""
        render()

    def handleSort(event: ft.DataColumnSortEvent) -> None:
        state.sortColumnIndex = event.column_index
        state.sortAscending = event.ascending
        render()

    searchField = tokyoNight.textField(
        hint_text="author:smith year:2020 tag:reading-list",
        label="Search",
        expand=True,
        on_change=handleSearchChange,
    )
    toolbar = ft.Row(
        controls=[
            searchField,
            ft.FilledButton(
                content="New entry",
                icon=ft.Icons.ADD,
                on_click=lambda _event: apply(state.createEntry),
            ),
        ]
    )

    page.add(*_banner(warnings), toolbar, statusText, tableHolder, editorHolder)
    render()


def _banner(warnings: tuple[str, ...]) -> list[ft.Control]:
    """A notice about file content a save would drop, or nothing when there is none."""
    if not warnings:
        return []
    return [
        ft.Container(
            content=ft.Text(
                value=f"{', '.join(warnings)} will be lost when this file is saved — "
                "bibtidy keeps entries only.",
                color=tokyoNight.BG,
            ),
            bgcolor=tokyoNight.YELLOW,
            padding=8,
            border_radius=6,
        )
    ]


def run(path: Path) -> None:
    """Parse `path` and launch the window (blocks until closed)."""
    text = path.read_text(encoding="utf-8")
    library = parseString(text)
    warnings = unsupportedBlocks(text)
    ft.run(partial(main, library=library, path=path, warnings=warnings))
