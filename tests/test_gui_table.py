"""The GUI's entry table: row shaping and table construction."""

from __future__ import annotations

from pathlib import Path
from collections.abc import Callable
from typing import Any, cast

import flet as ft

from bibtidy import Entry, Library, parseFile
from bibtidy.gui.app import _State
from bibtidy.gui.table import SORT_FIELDS, _row, buildTable

_FIXTURES = Path(__file__).parent / "fixtures"


class TestRow:

    def test_uses_author_title_year(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        entry = library.require("Smith2020")
        assert _row(entry) == ("Smith2020", "Smith, Jane and Doe, John", "A Study of Things", "2020")

    def test_falls_back_to_editor_and_date(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        entry = library.require("Doe2019")
        entry.fields.pop("author")
        entry.set("editor", "Editor, Ed")
        entry.fields.pop("year")
        entry.set("date", "2019-05")
        assert _row(entry) == ("Doe2019", "Editor, Ed", "On Other Things", "2019-05")

    def test_missing_fields_are_blank(self) -> None:
        library = parseFile(_FIXTURES / "edgecases.bib")
        entry = library.require("Empty2024")
        assert _row(entry) == ("Empty2024", "", "", "")

    def test_renders_braces_and_accents(self) -> None:
        library = parseFile(_FIXTURES / "edgecases.bib")
        entry = library.require("Nested2021")
        assert _row(entry) == (
            "Nested2021",
            "Doe, Jane-Anne and Doe, John",
            "Example Title: A Symbolic Approach for Testing",
            "2021",
        )


class TestBuildTable:

    def test_one_row_per_entry(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        table = buildTable(library)
        assert isinstance(table, ft.DataTable)
        assert len(table.rows) == len(library)

    def test_five_columns(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        table = buildTable(library)
        labels = []
        for column in table.columns:
            assert isinstance(column.label, ft.Text)
            labels.append(column.label.value)
        assert labels == ["#", "Key", "Author", "Title", "Year"]
        for row in table.rows:
            assert len(row.cells) == 5

    def test_count_column_reflects_visible_position(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        table = buildTable(library)
        counts = []
        for row in table.rows:
            cell = row.cells[0].content
            assert isinstance(cell, ft.Text)
            counts.append(cell.value)
        assert counts == ["1", "2"]

    def test_hash_column_has_no_sort_handler(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        table = buildTable(library, onSort=lambda _event: None)
        assert table.columns[0].on_sort is None
        assert all(column.on_sort is not None for column in table.columns[1:])


class TestSortFields:

    def test_matches_column_order(self) -> None:
        assert SORT_FIELDS == (None, "key", "author", "title", "year")


class TestStateVisibleEntries:

    def test_no_query_shows_everything_unsorted(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library, Path("unused.bib"))
        assert [e.key for e in state.visibleEntries()] == ["Smith2020", "Doe2019"]

    def test_query_narrows_results(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library, Path("unused.bib"))
        state.query = "year:2019"
        assert [e.key for e in state.visibleEntries()] == ["Doe2019"]

    def test_invalid_query_falls_back_to_everything(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library, Path("unused.bib"))
        state.query = "unterminated \"quote"
        assert [e.key for e in state.visibleEntries()] == ["Smith2020", "Doe2019"]

    def test_sort_by_key_ascending(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library, Path("unused.bib"))
        state.sortColumnIndex = SORT_FIELDS.index("key")
        state.sortAscending = True
        assert [e.key for e in state.visibleEntries()] == ["Doe2019", "Smith2020"]

    def test_sort_direction_toggles(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library, Path("unused.bib"))
        state.sortColumnIndex = SORT_FIELDS.index("key")
        state.sortAscending = False
        assert [e.key for e in state.visibleEntries()] == ["Smith2020", "Doe2019"]

    def test_sort_applies_within_the_filtered_results(self) -> None:
        library = parseFile(_FIXTURES / "duplicates.bib")
        state = _State(library, Path("unused.bib"))
        state.query = "smith"
        state.sortColumnIndex = SORT_FIELDS.index("year")
        state.sortAscending = True
        results = state.visibleEntries()
        assert all("smith" in (e.get("author") or "").lower() for e in results)
        years = [e.get("year") or "" for e in results]
        assert years == sorted(years)


class TestSelection:

    def test_each_row_carries_its_entry(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        table = buildTable(library)
        assert [row.data.key for row in table.rows] == library.keys()

    def test_clicking_a_row_reports_its_entry(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        seen: list[str] = []
        table = buildTable(library, onSelect=lambda entry: seen.append(entry.key))
        # Flet types the handler as a union of zero- and one-argument callables.
        handler = cast(Callable[[Any], None], table.rows[1].on_select_change)
        handler(None)
        assert seen == ["Doe2019"]

    def test_without_a_handler_rows_are_inert(self) -> None:
        table = buildTable(parseFile(_FIXTURES / "simple.bib"))
        assert all(row.on_select_change is None for row in table.rows)

    def test_the_selected_row_is_highlighted(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        table = buildTable(library, selectedEntry=library.require("Doe2019"))
        assert [row.selected for row in table.rows] == [False, True]

    def test_an_equal_entry_elsewhere_is_not_highlighted(self) -> None:
        # `Entry` compares by value, so a twin must not light up the wrong row.
        first = Entry("article", "same", {
            "title": "Example Title"
        })
        second = Entry("article", "same", {
            "title": "Example Title"
        })
        table = buildTable(Library([first, second]), selectedEntry=second)
        assert [row.selected for row in table.rows] == [False, True]


class TestStateEditing:

    def test_saving_writes_the_library_to_its_path(self, tmp_path: Path) -> None:
        target = tmp_path / "out.bib"
        state = _State(parseFile(_FIXTURES / "simple.bib"), target)
        assert state.save()
        assert parseFile(target).keys() == ["Doe2019", "Smith2020"]

    def test_a_key_less_entry_blocks_the_save(self, tmp_path: Path) -> None:
        # The writer emits `@misc{,` and the parser drops it, so saving here
        # would lose the entry the user is still naming.
        target = tmp_path / "out.bib"
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library, target)
        assert state.save()
        library.add(Entry("misc", ""))
        assert not state.save()
        assert parseFile(target).keys() == ["Doe2019", "Smith2020"]

    def test_the_selected_key_problem_is_reported(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library, Path("unused.bib"))
        assert state.selectedProblem() == ""
        state.selected = library.require("Smith2020")
        assert state.selectedProblem() == ""
        library.add(Entry("misc", "Smith2020"))
        assert state.selectedProblem() == "another entry already uses this key"


class TestStateMutations:
    """The edit panel's operations, driven without a running app."""

    def state(self, tmp_path: Path) -> _State:
        target = tmp_path / "out.bib"
        state = _State(parseFile(_FIXTURES / "simple.bib"), target)
        state.save()
        state.selected = state.library.require("Smith2020")
        return state

    def test_selecting_reports_a_change_only_once(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        other = state.library.require("Doe2019")
        assert state.select(other)
        assert not state.select(other)
        assert state.selected is other

    def test_setting_a_key_renames_the_entry(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert state.setKey("Smith2021")
        state.save()
        assert parseFile(state.path).keys() == ["Doe2019", "Smith2021"]

    def test_an_unchanged_key_is_a_no_op(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert not state.setKey("Smith2020")

    def test_setting_a_type_lowercases_it(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert state.setType("InProceedings")
        assert state.library.require("Smith2020").entryType == "inproceedings"

    def test_an_unknown_type_is_accepted(self, tmp_path: Path) -> None:
        # The model accepts any type and the validator reports it; the panel
        # must not quietly refuse or rewrite it.
        state = self.state(tmp_path)
        assert state.setType("weirdtype")
        assert state.library.require("Smith2020").entryType == "weirdtype"

    def test_a_field_value_is_stored_raw(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert state.setFieldValue("title", r"An {\'e}tude")
        assert state.library.require("Smith2020").get("title") == r"An {\'e}tude"

    def test_an_unchanged_value_is_a_no_op(self, tmp_path: Path) -> None:
        # Blur fires on every focus move, so this is the common case.
        state = self.state(tmp_path)
        assert not state.setFieldValue("title", "A Study of Things")

    def test_adding_a_field_creates_it_empty(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert state.addField("doi")
        assert state.library.require("Smith2020").get("doi") == ""

    def test_adding_an_existing_field_is_a_no_op(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert not state.addField("title")
        assert state.library.require("Smith2020").get("title") == "A Study of Things"

    def test_adding_a_blank_field_name_is_a_no_op(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert not state.addField("   ")

    def test_dropping_a_field_removes_it(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert state.dropField("volume")
        assert state.library.require("Smith2020").get("volume") is None

    def test_dropping_an_absent_field_is_a_no_op(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert not state.dropField("doi")

    def test_an_internal_field_is_untouched_by_editing(self, tmp_path: Path) -> None:
        target = tmp_path / "out.bib"
        state = _State(parseFile(_FIXTURES / "duplicates.bib"), target)
        state.selected = state.library.require("Schmidhuber2015")
        state.setFieldValue("title", "A New Title")
        assert state.save()
        assert parseFile(target).require("Schmidhuber2015").get("bibtidytags") == "survey"

    def test_creating_an_entry_selects_it_and_clears_the_search(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        state.query = "author:smith"
        assert state.createEntry()
        assert state.selected is not None
        assert state.selected.key == "NewEntry"
        assert state.query == ""

    def test_a_created_entry_survives_a_save_and_reload(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        state.createEntry()
        assert state.save()
        assert "NewEntry" in parseFile(state.path).keys()

    def test_deleting_removes_the_entry_and_the_selection(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        assert state.deleteSelected()
        assert state.selected is None
        assert state.save()
        assert parseFile(state.path).keys() == ["Doe2019"]

    def test_deleting_with_nothing_selected_is_a_no_op(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        state.selected = None
        assert not state.deleteSelected()
        assert len(state.library) == 2

    def test_every_mutator_is_inert_without_a_selection(self, tmp_path: Path) -> None:
        state = self.state(tmp_path)
        state.selected = None
        assert not state.setKey("x")
        assert not state.setType("book")
        assert not state.setFieldValue("title", "x")
        assert not state.addField("doi")
        assert not state.dropField("title")
        # `Library` has no `__eq__`; `Entry` does, so compare the entries.
        assert state.library.entries == parseFile(_FIXTURES / "simple.bib").entries
