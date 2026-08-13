"""The GUI's entry table: row shaping and table construction."""

from __future__ import annotations

from pathlib import Path

import flet as ft

from bibtidy import parseFile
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
        state = _State(library)
        assert [e.key for e in state.visibleEntries()] == ["Smith2020", "Doe2019"]

    def test_query_narrows_results(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library)
        state.query = "year:2019"
        assert [e.key for e in state.visibleEntries()] == ["Doe2019"]

    def test_invalid_query_falls_back_to_everything(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library)
        state.query = "unterminated \"quote"
        assert [e.key for e in state.visibleEntries()] == ["Smith2020", "Doe2019"]

    def test_sort_by_key_ascending(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library)
        state.sortColumnIndex = SORT_FIELDS.index("key")
        state.sortAscending = True
        assert [e.key for e in state.visibleEntries()] == ["Doe2019", "Smith2020"]

    def test_sort_direction_toggles(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        state = _State(library)
        state.sortColumnIndex = SORT_FIELDS.index("key")
        state.sortAscending = False
        assert [e.key for e in state.visibleEntries()] == ["Smith2020", "Doe2019"]

    def test_sort_applies_within_the_filtered_results(self) -> None:
        library = parseFile(_FIXTURES / "duplicates.bib")
        state = _State(library)
        state.query = "smith"
        state.sortColumnIndex = SORT_FIELDS.index("year")
        state.sortAscending = True
        results = state.visibleEntries()
        assert all("smith" in (e.get("author") or "").lower() for e in results)
        years = [e.get("year") or "" for e in results]
        assert years == sorted(years)
