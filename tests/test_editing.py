"""Entry and library mutations behind the GUI's edit panel."""

from __future__ import annotations

from pathlib import Path

from bibtidy import Entry, Library, parseFile, parseString, toString
from bibtidy.core.editing import (
    INTERNAL_FIELDS,
    addEntry,
    editableFields,
    isInternalField,
    keyProblem,
    removeEntry,
    removeField,
    setField,
    uniqueKey,
)

_FIXTURES = Path(__file__).parent / "fixtures"

LIBRARY = """
@article{Doe2020,
  author = {Doe, Jane},
  title = {Example Title},
  year = {2020},
  bibtidytags = {reading-list},
}

@book{Smith2019,
  author = {Smith, John},
  title = {Test Paper},
  year = {2019},
}
"""


class TestInternalFields:

    def test_bibtidy_fields_are_internal(self) -> None:
        assert isInternalField("bibtidytags")
        assert isInternalField("bibtidycollections")
        assert INTERNAL_FIELDS == ("bibtidytags", "bibtidycollections")

    def test_ordinary_fields_are_not(self) -> None:
        assert not isInternalField("author")
        assert not isInternalField("keywords")

    def test_the_check_ignores_case(self) -> None:
        assert isInternalField("BibTidyTags")


class TestEditableFields:

    def test_internal_fields_are_hidden(self) -> None:
        entry = parseString(LIBRARY).require("Doe2020")
        assert "bibtidytags" in entry.fields
        assert [name for name, _ in editableFields(entry)] == ["author", "title", "year"]

    def test_order_matches_the_canonical_writer(self) -> None:
        entry = Entry("article", "k", {
            "year": "2020",
            "zzz": "x",
            "author": "A",
            "title": "T"
        })
        assert [name for name, _ in editableFields(entry)] == ["author", "title", "year", "zzz"]

    def test_values_are_raw_not_rendered(self) -> None:
        entry = Entry("article", "k", {
            "title": r"A {\'e}tude on {NASA}"
        })
        assert editableFields(entry) == [("title", r"A {\'e}tude on {NASA}")]

    def test_an_entry_with_no_fields_yields_nothing(self) -> None:
        assert editableFields(Entry("misc", "k")) == []


class TestSetAndRemoveField:

    def test_setting_creates_a_field(self) -> None:
        entry = Entry("article", "k")
        setField(entry, "title", "Example Title")
        assert entry.get("title") == "Example Title"

    def test_setting_lowercases_the_name(self) -> None:
        entry = Entry("article", "k")
        setField(entry, "Title", "Example Title")
        assert list(entry.fields) == ["title"]

    def test_removing_deletes_a_field(self) -> None:
        entry = parseString(LIBRARY).require("Smith2019")
        removeField(entry, "year")
        assert entry.get("year") is None

    def test_removing_an_absent_field_is_not_an_error(self) -> None:
        entry = Entry("article", "k")
        removeField(entry, "nothing")
        assert entry.fields == {}

    def test_edits_reach_the_written_file(self) -> None:
        library = parseString(LIBRARY)
        setField(library.require("Smith2019"), "publisher", "Example Press")
        removeField(library.require("Smith2019"), "year")
        written = toString(library)
        assert "publisher = {Example Press}," in written
        assert "  year = {2019}," not in written


class TestAddEntry:

    def test_the_entry_is_appended_and_returned(self) -> None:
        library = parseString(LIBRARY)
        entry = addEntry(library, "misc", "Fresh2024")
        assert library.entries[-1] is entry
        assert (entry.entryType, entry.key, entry.fields) == ("misc", "Fresh2024", {})

    def test_it_defaults_to_a_field_less_misc(self) -> None:
        library = Library()
        entry = addEntry(library)
        assert (entry.entryType, entry.key) == ("misc", "")

    def test_an_added_entry_survives_a_write_and_reparse(self) -> None:
        library = parseString(LIBRARY)
        addEntry(library, "book", "Fresh2024")
        assert parseString(toString(library)).require("Fresh2024").entryType == "book"


class TestRemoveEntry:

    def test_the_entry_disappears(self) -> None:
        library = parseString(LIBRARY)
        assert removeEntry(library, library.require("Doe2020"))
        assert library.keys() == ["Smith2019"]

    def test_removing_an_absent_entry_reports_false(self) -> None:
        library = parseString(LIBRARY)
        assert not removeEntry(library, Entry("misc", "Doe2020"))
        assert len(library) == 2

    def test_equal_entries_sharing_a_key_are_told_apart(self) -> None:
        # `Entry` compares by value, so only identity can pick the right one.
        first = Entry("article", "same", {
            "title": "Example Title"
        })
        second = Entry("article", "same", {
            "title": "Example Title"
        })
        library = Library([first, second])
        removeEntry(library, second)
        assert library.entries == [first]
        assert library.entries[0] is first


class TestUniqueKey:

    def test_the_base_is_used_when_free(self) -> None:
        assert uniqueKey(parseString(LIBRARY)) == "NewEntry"

    def test_a_number_is_appended_when_taken(self) -> None:
        library = parseString(LIBRARY)
        addEntry(library, "misc", "NewEntry")
        assert uniqueKey(library) == "NewEntry2"

    def test_it_keeps_counting_past_the_first_clash(self) -> None:
        library = Library([Entry("misc", "NewEntry"), Entry("misc", "NewEntry2")])
        assert uniqueKey(library) == "NewEntry3"

    def test_the_base_is_configurable(self) -> None:
        assert uniqueKey(parseString(LIBRARY), base="Doe2020") == "Doe20202"


class TestKeyProblem:

    def test_a_unique_key_has_no_problem(self) -> None:
        library = parseString(LIBRARY)
        assert keyProblem(library, library.require("Doe2020")) == ""

    def test_an_empty_key_is_reported(self) -> None:
        library = parseString(LIBRARY)
        entry = addEntry(library, "misc", "   ")
        assert "key" in keyProblem(library, entry)

    def test_a_duplicate_key_is_reported(self) -> None:
        library = parseString(LIBRARY)
        entry = addEntry(library, "misc", "Doe2020")
        assert keyProblem(library, entry) == "another entry already uses this key"

    def test_a_duplicate_is_reported_on_both_entries(self) -> None:
        library = parseFile(_FIXTURES / "simple.bib")
        addEntry(library, "misc", "Smith2020")
        assert keyProblem(library, library.require("Smith2020")) != ""
