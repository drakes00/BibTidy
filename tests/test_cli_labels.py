"""Tests for `bibtidy tag` and `bibtidy collection`.

Both nouns come from the same factory, so the bulk of the coverage runs against
`tag` and a smaller `TestCollection` class proves the second sub-app is bound to
the other field and that the two do not interfere.

As in `test_cli.py`, `mix_stderr=False` is required on Click 8.1 to keep the data
stream (stdout) and the change report (stderr) apart.
"""
from __future__ import annotations

import json
import re

from pathlib import Path

from click.testing import Result
from typer.testing import CliRunner

from bibtidy import COLLECTIONS_FIELD, TAGS_FIELD, parseString
from bibtidy.cli import app

runner = CliRunner(mix_stderr=False)

LIBRARY = """\
@article{Smith2020,
  author = {Smith, Jane},
  title = {Alpha Study},
  journal = {Journal of Things},
  year = {2020},
}

@book{Adams2019,
  author = {Adams, Amy},
  title = {Beta Book},
  publisher = {Some Press},
  year = {2019},
}
"""


_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def plainStderr(result: Result) -> str:
    """``result.stderr`` with ANSI styling removed.

    Typer forces coloured output when it sees ``GITHUB_ACTIONS`` in the environment,
    and Rich's option highlighter styles the two leading dashes of ``--flag``
    separately — so the literal substring ``--flag`` is present locally but absent
    from the raw stream on CI. Any assertion against Typer's own error prose has to
    strip the escapes first. Reproduce CI locally with ``GITHUB_ACTIONS=true pytest``.
    """
    return _ANSI.sub("", result.stderr)


def writeBib(tmpPath: Path, text: str = LIBRARY) -> Path:
    """Drop a .bib file into a temp dir and return its path."""
    path = tmpPath / "refs.bib"
    path.write_text(text, encoding="utf-8")
    return path


def tagsOf(text: str, key: str, field: str = TAGS_FIELD) -> list[str]:
    """Read one entry's labels back out of emitted BibTeX."""
    entry = parseString(text).require(key)
    return [p.strip() for p in (entry.get(field) or "").split(",") if p.strip()]


class TestSelection:
    def test_key_selects_one_entry(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Smith2020"])
        assert result.exit_code == 0
        assert tagsOf(result.stdout, "Smith2020") == ["x"]
        assert tagsOf(result.stdout, "Adams2019") == []

    def test_key_is_repeatable(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Smith2020", "-k", "Adams2019"],
        )
        assert tagsOf(result.stdout, "Smith2020") == ["x"]
        assert tagsOf(result.stdout, "Adams2019") == ["x"]

    def test_query_selects_matching_entries(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "add", "x", str(writeBib(tmp_path)), "--query", "author:smith"]
        )
        assert result.exit_code == 0
        assert tagsOf(result.stdout, "Smith2020") == ["x"]
        assert tagsOf(result.stdout, "Adams2019") == []

    def test_all_selects_everything(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path)), "--all"])
        assert tagsOf(result.stdout, "Smith2020") == ["x"]
        assert tagsOf(result.stdout, "Adams2019") == ["x"]

    def test_key_and_query_are_unioned(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Adams2019", "-q", "author:smith"],
        )
        assert tagsOf(result.stdout, "Smith2020") == ["x"]
        assert tagsOf(result.stdout, "Adams2019") == ["x"]

    def test_overlapping_selectors_apply_once(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app,
            ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Smith2020", "-q", "author:smith"],
        )
        assert result.exit_code == 0
        assert tagsOf(result.stdout, "Smith2020") == ["x"]
        assert result.stderr.count("Smith2020") == 1

    def test_no_selector_is_a_usage_error(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path))])
        assert result.exit_code == 2
        assert "--key" in plainStderr(result)

    def test_all_with_key_is_a_usage_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "add", "x", str(writeBib(tmp_path)), "--all", "-k", "Smith2020"]
        )
        assert result.exit_code == 2
        assert "--all" in plainStderr(result)

    def test_unknown_key_is_a_runtime_error(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Nope2020"])
        assert result.exit_code == 3
        assert "Nope2020" in result.stderr

    def test_every_unknown_key_is_named_at_once(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Aaa", "-k", "Bbb"]
        )
        assert result.exit_code == 3
        assert "Aaa" in result.stderr
        assert "Bbb" in result.stderr

    def test_query_matching_nothing_exits_one(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "add", "x", str(writeBib(tmp_path)), "-q", "author:nobody"]
        )
        assert result.exit_code == 1
        assert result.stdout == ""

    def test_invalid_query_is_a_runtime_error(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "add", "x", str(writeBib(tmp_path)), "-q", 'author:"smith']
        )
        assert result.exit_code == 3
        assert "invalid query" in result.stderr


class TestTagAdd:
    def test_reports_changed_entries_on_stderr(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path)), "--all"])
        assert "Smith2020: +x" in result.stderr
        assert "2 entries changed" in result.stderr

    def test_singular_wording_for_one_entry(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Smith2020"])
        assert "1 entry changed" in result.stderr

    def test_repeat_add_is_a_no_op(self, tmp_path: Path) -> None:
        once = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path)), "--all"]).stdout
        again = runner.invoke(app, ["tag", "add", "x", "-", "--all"], input=once)
        assert again.exit_code == 0
        assert tagsOf(again.stdout, "Smith2020") == ["x"]
        assert "no entries changed" in again.stderr

    def test_comma_separated_labels(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "beta,alpha", str(writeBib(tmp_path)), "--all"])
        assert tagsOf(result.stdout, "Smith2020") == ["alpha", "beta"]

    def test_blank_label_is_a_usage_error(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", " , ", str(writeBib(tmp_path)), "--all"])
        assert result.exit_code == 2

    def test_source_untouched_without_in_place(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path)
        runner.invoke(app, ["tag", "add", "x", str(path), "--all"])
        assert path.read_text(encoding="utf-8") == LIBRARY

    def test_in_place_rewrites_the_file(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path)
        result = runner.invoke(app, ["tag", "add", "x", str(path), "--all", "-i"])
        assert result.exit_code == 0
        assert result.stdout == ""
        assert tagsOf(path.read_text(encoding="utf-8"), "Smith2020") == ["x"]

    def test_json_report_goes_to_stderr(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "add", "x", str(writeBib(tmp_path)), "-k", "Smith2020", "--json"]
        )
        assert json.loads(result.stderr) == {"Smith2020": ["x"]}
        assert len(parseString(result.stdout)) == 2

    def test_output_stays_canonical(self, tmp_path: Path) -> None:
        tagged = runner.invoke(app, ["tag", "add", "x", str(writeBib(tmp_path)), "--all"]).stdout
        assert runner.invoke(app, ["fmt", "--check", "-"], input=tagged).exit_code == 0


class TestTagRm:
    def tagged(self, tmpPath: Path, labels: str = "alpha,beta") -> str:
        """A library with `labels` on every entry."""
        return runner.invoke(app, ["tag", "add", labels, str(writeBib(tmpPath)), "--all"]).stdout

    def test_removes_one_label_and_leaves_the_rest(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "rm", "alpha", "-", "--all"], input=self.tagged(tmp_path))
        assert result.exit_code == 0
        assert tagsOf(result.stdout, "Smith2020") == ["beta"]
        assert "Smith2020: -alpha" in result.stderr

    def test_removing_the_last_label_drops_the_field(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "rm", "solo", "-", "--all"], input=self.tagged(tmp_path, "solo")
        )
        assert TAGS_FIELD not in result.stdout
        assert parseString(result.stdout).require("Smith2020").get(TAGS_FIELD) is None

    def test_removing_an_absent_label_is_a_no_op(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "rm", "nope", "-", "--all"], input=self.tagged(tmp_path))
        assert result.exit_code == 0
        assert "no entries changed" in result.stderr
        assert tagsOf(result.stdout, "Smith2020") == ["alpha", "beta"]

    def test_rm_only_touches_selected_entries(self, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["tag", "rm", "alpha", "-", "-k", "Smith2020"], input=self.tagged(tmp_path)
        )
        assert tagsOf(result.stdout, "Smith2020") == ["beta"]
        assert tagsOf(result.stdout, "Adams2019") == ["alpha", "beta"]


class TestTagList:
    def test_counts_each_label(self, tmp_path: Path) -> None:
        tagged = runner.invoke(
            app, ["tag", "add", "shared", str(writeBib(tmp_path)), "--all"]
        ).stdout
        result = runner.invoke(app, ["tag", "list", "-"], input=tagged)
        assert result.exit_code == 0
        assert result.stdout.strip() == "shared  2"

    def test_entries_flag_lists_keys(self, tmp_path: Path) -> None:
        tagged = runner.invoke(
            app, ["tag", "add", "shared", str(writeBib(tmp_path)), "--all"]
        ).stdout
        result = runner.invoke(app, ["tag", "list", "--entries", "-"], input=tagged)
        assert "  Adams2019" in result.stdout
        assert "  Smith2020" in result.stdout

    def test_labels_are_sorted(self, tmp_path: Path) -> None:
        tagged = runner.invoke(
            app, ["tag", "add", "zeta,alpha", str(writeBib(tmp_path)), "--all"]
        ).stdout
        result = runner.invoke(app, ["tag", "list", "-"], input=tagged)
        assert result.stdout.index("alpha") < result.stdout.index("zeta")

    def test_json_maps_labels_to_keys(self, tmp_path: Path) -> None:
        tagged = runner.invoke(
            app, ["tag", "add", "shared", str(writeBib(tmp_path)), "-k", "Smith2020"]
        ).stdout
        result = runner.invoke(app, ["tag", "list", "--json", "-"], input=tagged)
        assert json.loads(result.stdout) == {"shared": ["Smith2020"]}

    def test_library_with_no_labels_exits_one(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "list", str(writeBib(tmp_path))])
        assert result.exit_code == 1
        assert result.stdout == ""


class TestCollection:
    def test_writes_the_collections_field(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["collection", "add", "thesis", str(writeBib(tmp_path)), "--all"])
        assert result.exit_code == 0
        assert COLLECTIONS_FIELD in result.stdout
        assert tagsOf(result.stdout, "Smith2020", COLLECTIONS_FIELD) == ["thesis"]

    def test_does_not_touch_tags(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["collection", "add", "thesis", str(writeBib(tmp_path)), "--all"])
        assert TAGS_FIELD not in result.stdout

    def test_tag_does_not_touch_collections(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["tag", "add", "reading", str(writeBib(tmp_path)), "--all"])
        assert COLLECTIONS_FIELD not in result.stdout

    def test_list_and_rm_are_wired_to_the_same_field(self, tmp_path: Path) -> None:
        added = runner.invoke(
            app, ["collection", "add", "thesis", str(writeBib(tmp_path)), "--all"]
        ).stdout
        listed = runner.invoke(app, ["collection", "list", "-"], input=added)
        assert listed.stdout.strip() == "thesis  2"

        removed = runner.invoke(app, ["collection", "rm", "thesis", "-", "--all"], input=added)
        assert COLLECTIONS_FIELD not in removed.stdout

    def test_search_group_alias_still_finds_collections(self, tmp_path: Path) -> None:
        added = runner.invoke(
            app, ["collection", "add", "thesis", str(writeBib(tmp_path)), "--all"]
        ).stdout
        result = runner.invoke(app, ["search", "group:thesis", "-"], input=added)
        assert result.exit_code == 0
        assert "Smith2020" in result.stdout
