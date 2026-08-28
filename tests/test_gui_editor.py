"""The GUI's edit panel: what it shows, and what it reports back."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import flet as ft

from bibtidy import Entry, parseFile
from bibtidy.gui import theme as tokyoNight
from bibtidy.gui.editor import ENTRY_TYPES, buildEditor

_FIXTURES = Path(__file__).parent / "fixtures"


# The panel is navigated as a plain control tree; `Any` keeps the type checker
# out of Flet's `Control` hierarchy, which types children as the base class.
def fieldRows(panel: Any) -> list[Any]:
    """The per-field rows: everything between the header and the add-field row."""
    return list(panel.content.controls[1:-1])


def fieldNames(panel: Any) -> list[str]:
    return [row.controls[0].value for row in fieldRows(panel)]


def header(panel: Any) -> Any:
    return panel.content.controls[0]


def addRow(panel: Any) -> Any:
    return panel.content.controls[-1]


class TestPlaceholder:

    def test_no_selection_shows_a_prompt(self) -> None:
        panel = buildEditor(None)
        assert isinstance(panel, ft.Container)
        assert "Select an entry" in cast(ft.Text, panel.content).value


class TestFieldRows:

    def test_one_row_per_editable_field(self) -> None:
        entry = parseFile(_FIXTURES / "simple.bib").require("Smith2020")
        # The order the canonical writer uses, so the panel reads like the file.
        assert fieldNames(buildEditor(entry)) == ["author", "title", "journal", "volume", "pages", "year"]

    def test_internal_fields_are_not_shown(self) -> None:
        entry = parseFile(_FIXTURES / "duplicates.bib").require("Schmidhuber2015")
        assert "bibtidytags" in entry.fields
        assert "bibtidytags" not in fieldNames(buildEditor(entry))

    def test_boxes_hold_the_raw_value_not_the_rendered_one(self) -> None:
        entry = Entry("article", "k", {
            "title": r"An {\'e}tude on {NASA}"
        })
        box = fieldRows(buildEditor(entry))[0].controls[1]
        assert box.value == r"An {\'e}tude on {NASA}"

    def test_an_entry_with_no_fields_shows_only_the_add_row(self) -> None:
        assert fieldNames(buildEditor(Entry("misc", "k"))) == []

    def test_a_value_commits_on_blur_and_on_enter(self) -> None:
        entry = Entry("article", "k", {
            "title": "Example Title"
        })
        seen: list[tuple[str, str]] = []
        panel = buildEditor(entry, onFieldCommit=lambda name, value: seen.append((name, value)))
        box = fieldRows(panel)[0].controls[1]
        box.value = "A New Title"
        box.on_blur(ft.Event(name="blur", control=box, data=""))
        box.on_submit(ft.Event(name="submit", control=box, data=""))
        assert seen == [("title", "A New Title"), ("title", "A New Title")]

    def test_the_remove_button_names_its_field(self) -> None:
        entry = Entry("article", "k", {
            "title": "Example Title",
            "year": "2020"
        })
        seen: list[str] = []
        panel = buildEditor(entry, onFieldRemove=seen.append)
        fieldRows(panel)[1].controls[2].on_click(None)
        assert seen == ["year"]


class TestHeader:

    def test_the_key_box_holds_the_citation_key(self) -> None:
        entry = Entry("article", "Doe2020")
        assert header(buildEditor(entry)).controls[1].value == "Doe2020"

    def test_the_type_dropdown_offers_every_known_type(self) -> None:
        dropdown = header(buildEditor(Entry("article", "k"))).controls[0]
        assert dropdown.value == "article"
        assert [option.key for option in dropdown.options] == list(ENTRY_TYPES)
        assert "article" in ENTRY_TYPES and "misc" in ENTRY_TYPES

    def test_an_unknown_type_is_still_shown(self) -> None:
        # The model accepts any type; the panel must not silently rewrite it.
        assert header(buildEditor(Entry("weirdtype", "k"))).controls[0].value == "weirdtype"

    def test_a_sound_key_is_not_flagged(self) -> None:
        box = header(buildEditor(Entry("article", "Doe2020"))).controls[1]
        assert box.error is None
        assert box.border_color == tokyoNight.FG_GUTTER

    def test_a_suspect_key_is_flagged_but_still_editable(self) -> None:
        panel = buildEditor(Entry("article", "Doe2020"), keyIsSuspect=True, keyProblem="clash")
        box = header(panel).controls[1]
        assert box.error == "clash"
        assert box.border_color == tokyoNight.RED
        assert box.disabled is False

    def test_the_delete_button_reports_a_click(self) -> None:
        seen: list[bool] = []
        panel = buildEditor(Entry("article", "k"), onDelete=lambda: seen.append(True))
        header(panel).controls[2].on_click(None)
        assert seen == [True]


class TestAddField:

    def test_the_add_row_offers_well_known_names(self) -> None:
        names = [option.key for option in addRow(buildEditor(Entry("article", "k"))).controls[0].options]
        assert "doi" in names and "abstract" in names

    def test_adding_reports_the_typed_name(self) -> None:
        seen: list[str] = []
        row = addRow(buildEditor(Entry("article", "k"), onFieldAdd=seen.append))
        row.controls[0].value = "  doi  "
        row.controls[1].on_click(None)
        assert seen == ["doi"]

    def test_an_empty_name_adds_nothing(self) -> None:
        seen: list[str] = []
        addRow(buildEditor(Entry("article", "k"), onFieldAdd=seen.append)).controls[1].on_click(None)
        assert seen == []
