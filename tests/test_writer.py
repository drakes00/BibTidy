"""Canonical writer: field order, entry order, brace-only, layout."""

from __future__ import annotations

from pathlib import Path

import pytest

from bibtidy import Entry, Library, parseString, toString, writeFile


def test_field_priority_then_alphabetical() -> None:
    entry = Entry(
        "article",
        "k",
        {
            "zzz": "1",
            "year": "2020",
            "author": "A",
            "title": "T",
            "aaa": "2",
            "journal": "J",
        },
    )
    lib = Library([entry])
    lines = toString(lib).splitlines()
    field_names = [ln.split("=")[0].strip() for ln in lines if "=" in ln]
    # Priority fields keep their listed order; unknown fields follow, sorted.
    assert field_names == ["author", "title", "journal", "year", "aaa", "zzz"]


def test_entries_sorted_by_key() -> None:
    lib = Library(
        [
            Entry("misc", "Charlie", {
                "year": "3"
            }),
            Entry("misc", "Alpha", {
                "year": "1"
            }),
            Entry("misc", "Bravo", {
                "year": "2"
            }),
        ]
    )
    out = toString(lib)
    assert out.index("Alpha") < out.index("Bravo") < out.index("Charlie")


def test_quotes_converted_to_braces() -> None:
    lib = parseString('@misc{k, title = "Quoted", year = 2020}')
    out = toString(lib)
    assert 'title = {Quoted}' in out
    assert '"' not in out


def test_layout_shape() -> None:
    lib = Library([Entry("article", "k", {
        "title": "T",
        "year": "2020"
    })])
    assert toString(lib) == ("@article{k,\n"
                             "  title = {T},\n"
                             "  year = {2020},\n"
                             "}\n")


def test_blank_line_between_entries() -> None:
    lib = Library([Entry("misc", "a", {
        "year": "1"
    }), Entry("misc", "b", {
        "year": "2"
    })])
    assert "}\n\n@misc{b," in toString(lib)


def test_empty_library() -> None:
    assert toString(Library()) == ""


class TestWriteFile:

    def test_it_writes_canonical_text(self, tmp_path: Path) -> None:
        library = parseString("@article{k, title = {A Paper}, year = 2020}")
        target = tmp_path / "out.bib"
        writeFile(library, target)
        assert target.read_text(encoding="utf-8") == toString(library)

    def test_it_overwrites_an_existing_file(self, tmp_path: Path) -> None:
        target = tmp_path / "out.bib"
        target.write_text("@article{old, title = {Gone}}\n", encoding="utf-8")
        writeFile(parseString("@article{new, title = {A Paper}}"), target)
        assert parseString(target.read_text(encoding="utf-8")).keys() == ["new"]

    def test_it_leaves_no_temporary_file_behind(self, tmp_path: Path) -> None:
        writeFile(parseString("@article{k, title = {A Paper}}"), tmp_path / "out.bib")
        assert [p.name for p in tmp_path.iterdir()] == ["out.bib"]

    def test_a_failed_write_leaves_the_original_intact(self, tmp_path: Path) -> None:
        # The write goes to a temporary file first, so a failure part-way through
        # must not truncate the library the user already had on disk.
        target = tmp_path / "out.bib"
        writeFile(parseString("@article{k, title = {A Paper}}"), target)
        original = target.read_text(encoding="utf-8")

        class Exploding(Library):

            def __iter__(self):
                raise OSError("disk full")

        with pytest.raises(OSError):
            writeFile(Exploding(), target)

        assert target.read_text(encoding="utf-8") == original
        assert [p.name for p in tmp_path.iterdir()] == ["out.bib"]
