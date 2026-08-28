"""The main window's wiring: what the controls do when they fire.

`main` is the only part of the GUI that touches `ft.Page`, and Flet's page can
only exist inside a running app. It uses a handful of attributes, so a stub
standing in for it is enough to build the window and drive its handlers — which
is what makes the edit/auto-save path testable without a desktop.
"""

from __future__ import annotations

import types
from pathlib import Path
from typing import Any, cast

import flet as ft

from bibtidy import parseFile, parseString, unsupportedBlocks
from bibtidy.gui.app import main

_FIXTURES = Path(__file__).parent / "fixtures"


class StubPage:
    """The subset of `ft.Page` that `main` uses."""

    def __init__(self) -> None:
        self.window = types.SimpleNamespace(width=None, height=None)
        self.controls: list[Any] = []
        self.updates = 0
        self.title = ""

    def add(self, *controls: Any) -> None:
        self.controls.extend(controls)

    def update(self) -> None:
        self.updates += 1


class Window:
    """A built window, with named handles on the parts a test drives."""

    def __init__(self, path: Path) -> None:
        text = path.read_text(encoding="utf-8")
        self.path = path
        self.page = StubPage()
        main(cast(ft.Page, self.page), parseString(text), path, unsupportedBlocks(text))

    @property
    def toolbar(self) -> Any:
        return self.page.controls[-4]

    @property
    def status(self) -> Any:
        return self.page.controls[-3]

    @property
    def table(self) -> Any:
        return self.page.controls[-2].controls[0]

    @property
    def panel(self) -> Any:
        return self.page.controls[-1].controls[0]

    @property
    def fieldRows(self) -> list[Any]:
        return list(self.panel.content.controls[1:-1])

    def selectRow(self, index: int) -> None:
        self.table.rows[index].on_select_change(None)

    def commitField(self, name: str, value: str) -> None:
        """Type into a field's box and blur it, as the user would."""
        row = next(r for r in self.fieldRows if r.controls[0].value == name)
        box = row.controls[1]
        box.value = value
        box.on_blur(types.SimpleNamespace(control=box))

    def reload(self) -> Any:
        return parseFile(self.path)


def openCopy(tmp_path: Path, fixture: str = "simple.bib") -> Window:
    target = tmp_path / "library.bib"
    target.write_text((_FIXTURES / fixture).read_text(encoding="utf-8"), encoding="utf-8")
    return Window(target)


class TestLayout:

    def test_the_window_is_named_after_the_file(self, tmp_path: Path) -> None:
        assert openCopy(tmp_path).page.title == "bibtidy — library.bib"

    def test_a_clean_file_gets_no_banner(self, tmp_path: Path) -> None:
        assert len(openCopy(tmp_path).page.controls) == 4

    def test_a_lossy_file_gets_a_banner(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path, "edgecases.bib")
        assert len(window.page.controls) == 5
        assert "will be lost" in window.page.controls[0].content.value

    def test_nothing_is_selected_at_first(self, tmp_path: Path) -> None:
        assert "Select an entry" in openCopy(tmp_path).panel.content.value

    def test_opening_a_file_does_not_rewrite_it(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        assert window.path.read_text(encoding="utf-8") == (_FIXTURES / "simple.bib").read_text(encoding="utf-8")


class TestSelection:

    def test_clicking_a_row_fills_the_panel(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        assert window.panel.content.controls[0].controls[1].value == "Doe2019"
        assert [row.controls[0].value for row in window.fieldRows] == ["author", "title", "booktitle", "year"]


class TestEditing:

    def test_a_committed_value_reaches_the_file(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        window.commitField("year", "2029")
        assert window.reload().require("Doe2019").get("year") == "2029"

    def test_an_unchanged_value_writes_nothing(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        window.commitField("year", "2029")
        stamp = window.path.stat().st_mtime_ns
        window.commitField("year", "2029")
        assert window.path.stat().st_mtime_ns == stamp

    def test_adding_a_field_writes_it_empty(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        addRow = window.panel.content.controls[-1]
        addRow.controls[0].value = "doi"
        addRow.controls[1].on_click(None)
        assert window.reload().require("Doe2019").get("doi") == ""

    def test_removing_a_field_writes_the_removal(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        next(r for r in window.fieldRows if r.controls[0].value == "booktitle").controls[2].on_click(None)
        assert window.reload().require("Doe2019").get("booktitle") is None

    def test_the_table_shows_the_new_value(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        window.commitField("title", "A Different Title")
        assert window.table.rows[1].cells[3].content.value == "A Different Title"


class TestNewAndDelete:

    def test_the_toolbar_button_creates_a_named_entry(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.toolbar.controls[1].on_click(None)
        assert window.reload().keys() == ["Doe2019", "NewEntry", "Smith2020"]

    def test_the_new_entry_is_the_one_being_edited(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.toolbar.controls[1].on_click(None)
        assert window.panel.content.controls[0].controls[1].value == "NewEntry"

    def test_deleting_removes_it_from_the_file(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        window.panel.content.controls[0].controls[2].on_click(None)
        assert window.reload().keys() == ["Smith2020"]
        assert "Select an entry" in window.panel.content.value


class TestKeyEditing:

    def test_renaming_a_key_writes_it(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        keyBox = window.panel.content.controls[0].controls[1]
        keyBox.value = "Doe2020"
        keyBox.on_blur(types.SimpleNamespace(control=keyBox))
        assert window.reload().keys() == ["Doe2020", "Smith2020"]

    def test_a_duplicate_key_is_flagged_but_still_written(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        keyBox = window.panel.content.controls[0].controls[1]
        keyBox.value = "Smith2020"
        keyBox.on_blur(types.SimpleNamespace(control=keyBox))
        assert window.panel.content.controls[0].controls[1].error is not None
        assert window.reload().keys() == ["Smith2020", "Smith2020"]

    def test_an_empty_key_is_kept_in_memory_but_not_written(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        keyBox = window.panel.content.controls[0].controls[1]
        keyBox.value = ""
        keyBox.on_blur(types.SimpleNamespace(control=keyBox))
        assert "no citation key" in window.status.value
        assert window.panel.content.controls[0].controls[1].error is not None
        # Nothing was written at all, so the file still has its original bytes.
        assert window.path.read_text(encoding="utf-8") == (_FIXTURES / "simple.bib").read_text(encoding="utf-8")

    def test_naming_it_again_saves_normally(self, tmp_path: Path) -> None:
        window = openCopy(tmp_path)
        window.selectRow(1)
        keyBox = window.panel.content.controls[0].controls[1]
        keyBox.value = ""
        keyBox.on_blur(types.SimpleNamespace(control=keyBox))
        keyBox = window.panel.content.controls[0].controls[1]
        keyBox.value = "Doe2020"
        keyBox.on_blur(types.SimpleNamespace(control=keyBox))
        assert window.status.value == ""
        assert window.reload().keys() == ["Doe2020", "Smith2020"]
