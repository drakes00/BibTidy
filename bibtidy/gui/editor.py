"""The edit panel pinned to the bottom of the main window.

One pure function, like :mod:`bibtidy.gui.table`: it takes the selected entry and
a set of callbacks and returns a control tree, so the whole panel can be built
and inspected in a test without a running Flet app.

Every text box holds the **raw** BibTeX value. The table above shows values
through :func:`bibtidy.core.renderText`, but that conversion drops braces and
cannot be reversed, so an editable box must never contain its output — what the
user sees here is exactly what is in the file, and exactly what gets written back.
"""
from __future__ import annotations

from collections.abc import Callable

import flet as ft

from ..core import REQUIRED_FIELDS, SUGGESTED_FIELDS, Entry, editableFields
from . import theme as tokyoNight

#: Entry types offered by the type dropdown: everything the validator knows about.
ENTRY_TYPES: tuple[str, ...] = tuple(sorted(REQUIRED_FIELDS))

_NAME_WIDTH = 160

CommitHandler = Callable[[str, str], None]
NameHandler = Callable[[str], None]


def _label(text: str) -> ft.Text:
    return ft.Text(value=text, color=tokyoNight.FG_DARK, width=_NAME_WIDTH)


def _valueBox(name: str, value: str, onCommit: CommitHandler) -> ft.TextField:
    """A raw-value box that reports its content on Enter or on losing focus.

    Committing on blur/submit rather than on every keystroke keeps the auto-save
    to one write per finished edit instead of one per character.
    """

    def commit(event: ft.Event[ft.TextField]) -> None:
        onCommit(name, event.control.value or "")

    return tokyoNight.textField(
        value=value,
        expand=True,
        dense=True,
        multiline=False,
        on_submit=commit,
        on_blur=commit,
    )


def _placeholder() -> ft.Container:
    return ft.Container(
        content=ft.Text(value="Select an entry to edit it.", color=tokyoNight.COMMENT),
        padding=16,
    )


def _header(
    entry: Entry,
    onKeyCommit: NameHandler | None,
    onTypeChange: NameHandler | None,
    onDelete: Callable[[], None] | None,
    keyIsSuspect: bool,
    keyProblem: str,
) -> ft.Row:
    """The entry's type, citation key and delete button."""
    typeDropdown = tokyoNight.dropdown(
        label="Type",
        value=entry.entryType,
        width=200,
        editable=True,
        enable_filter=True,
        options=[ft.DropdownOption(key=name, text=f"@{name}") for name in ENTRY_TYPES],
        on_select=(lambda event: onTypeChange(event.control.value or "")) if onTypeChange else None,
    )
    keyBox = tokyoNight.textField(
        label="Citation key",
        value=entry.key,
        expand=True,
        dense=True,
        error=keyProblem if keyIsSuspect else None,
        on_submit=(lambda event: onKeyCommit(event.control.value or "")) if onKeyCommit else None,
        on_blur=(lambda event: onKeyCommit(event.control.value or "")) if onKeyCommit else None,
        border_color=tokyoNight.RED if keyIsSuspect else tokyoNight.FG_GUTTER,
    )
    return ft.Row(
        controls=[
            typeDropdown,
            keyBox,
            ft.IconButton(
                icon=ft.Icons.DELETE_OUTLINE,
                icon_color=tokyoNight.RED,
                tooltip="Delete this entry",
                on_click=(lambda _event: onDelete()) if onDelete else None,
            ),
        ],
        vertical_alignment=ft.CrossAxisAlignment.START,
    )


def buildEditor(
    entry: Entry | None,
    *,
    onKeyCommit: NameHandler | None = None,
    onTypeChange: NameHandler | None = None,
    onFieldCommit: CommitHandler | None = None,
    onFieldRemove: NameHandler | None = None,
    onFieldAdd: NameHandler | None = None,
    onDelete: Callable[[], None] | None = None,
    keyIsSuspect: bool = False,
    keyProblem: str = "",
) -> ft.Container:
    """The panel for ``entry``, or a placeholder when nothing is selected.

    ``keyIsSuspect`` marks the citation key as empty or shared with another
    entry. The key is still saved either way — duplicate keys occur naturally
    when merging real ``.bib`` files, so the panel reports the clash rather than
    refusing the edit — and ``keyProblem`` says what is wrong.
    """
    if entry is None:
        return _placeholder()

    header = _header(entry, onKeyCommit, onTypeChange, onDelete, keyIsSuspect, keyProblem)

    rows: list[ft.Control] = []
    for name, value in editableFields(entry):
        rows.append(
            ft.Row(
                controls=[
                    _label(name),
                    _valueBox(name, value, onFieldCommit) if onFieldCommit else _valueBox(name, value, lambda *_: None),
                    ft.IconButton(
                        icon=ft.Icons.REMOVE_CIRCLE_OUTLINE,
                        icon_color=tokyoNight.COMMENT,
                        tooltip=f"Remove {name}",
                        on_click=(lambda _event, name=name: onFieldRemove(name)) if onFieldRemove else None,
                    ),
                ]
            )
        )

    newFieldBox = tokyoNight.dropdown(
        label="Add field",
        width=_NAME_WIDTH,
        editable=True,
        enable_filter=True,
        options=[ft.DropdownOption(key=name, text=name) for name in SUGGESTED_FIELDS],
    )

    def addField(_event: ft.Event[ft.TextButton]) -> None:
        name = (newFieldBox.value or "").strip()
        if name and onFieldAdd:
            onFieldAdd(name)

    rows.append(ft.Row(controls=[
        newFieldBox,
        ft.TextButton(content="Add", icon=ft.Icons.ADD, on_click=addField),
    ]))

    return ft.Container(
        content=ft.Column(controls=[header, *rows], scroll=ft.ScrollMode.AUTO, spacing=6),
        bgcolor=tokyoNight.BG_DARK,
        border=ft.Border(top=ft.BorderSide(width=1, color=tokyoNight.FG_GUTTER)),
        padding=12,
        height=260,
    )
