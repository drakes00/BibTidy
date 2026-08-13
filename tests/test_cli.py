"""Tests for the Typer CLI: output routing, exit codes, and core wiring.

The CLI's contract is narrow but strict: stdout carries data, stderr carries
commentary, and exit codes are 0 (ok) / 1 (findings) / 2 (usage) / 3 (runtime).
Every test asserts on at least one of those three, and the library-producing
commands are checked by re-parsing their stdout.

``mix_stderr=False`` is required on Click 8.1 to keep the two streams apart.
"""
from __future__ import annotations

import json
import sys

from importlib.metadata import PackageNotFoundError
from pathlib import Path

import pytest

from typer.testing import CliRunner

from bibtidy import parseString
from bibtidy.cli import app, main
from bibtidy.cli import commands

runner = CliRunner(mix_stderr=False)

VALID = """\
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

INVALID = """\
@article{Nothing2021,
  title = {No Author Here},
}
"""


def writeBib(tmpPath: Path, text: str, name: str = "refs.bib") -> Path:
    """Drop a .bib file into a temp dir and return its path."""
    path = tmpPath / name
    path.write_text(text, encoding="utf-8")
    return path


class TestValidate:
    def test_clean_library_is_silent_and_exits_zero(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["validate", str(writeBib(tmp_path, VALID))])
        assert result.exit_code == 0
        assert result.stdout == ""

    def test_missing_fields_are_reported_and_exit_one(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["validate", str(writeBib(tmp_path, INVALID))])
        assert result.exit_code == 1
        assert "Nothing2021" in result.stdout
        assert "author" in result.stdout

    def test_json_lists_missing_groups(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["validate", str(writeBib(tmp_path, INVALID)), "--json"])
        assert result.exit_code == 1
        payload = json.loads(result.stdout)
        assert payload[0]["key"] == "Nothing2021"
        assert payload[0]["kind"] == "missing-required"
        assert ["author"] in payload[0]["missing"]
        assert ["year", "date"] in payload[0]["missing"]

    def test_quiet_keeps_the_exit_code_but_drops_the_output(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["validate", str(writeBib(tmp_path, INVALID)), "--quiet"])
        assert result.exit_code == 1
        assert result.stdout == ""


class TestFmt:
    def test_writes_canonical_bibtex_to_stdout(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, "@article{b, title={B}}\n@article{a, title={A}}\n")
        result = runner.invoke(app, ["fmt", str(path)])
        assert result.exit_code == 0
        assert result.stdout.index("@article{a") < result.stdout.index("@article{b")

    def test_output_is_idempotent(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        once = runner.invoke(app, ["fmt", str(path)]).stdout
        twice = runner.invoke(app, ["fmt", "-"], input=once).stdout
        assert once == twice

    def test_source_file_is_untouched_without_in_place(self, tmp_path: Path) -> None:
        raw = "@article{b, title={B}}\n@article{a, title={A}}\n"
        path = writeBib(tmp_path, raw)
        runner.invoke(app, ["fmt", str(path)])
        assert path.read_text(encoding="utf-8") == raw

    def test_in_place_rewrites_the_file(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, "@article{b, title={B}}\n@article{a, title={A}}\n")
        result = runner.invoke(app, ["fmt", "-i", str(path)])
        assert result.exit_code == 0
        assert result.stdout == ""
        assert path.read_text(encoding="utf-8").index("@article{a") == 0

    def test_output_flag_writes_elsewhere(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        target = tmp_path / "out.bib"
        result = runner.invoke(app, ["fmt", str(path), "-o", str(target)])
        assert result.exit_code == 0
        assert len(parseString(target.read_text(encoding="utf-8"))) == 2

    def test_check_flags_a_non_canonical_file(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, "@article{a,title={A}}")
        result = runner.invoke(app, ["fmt", "--check", str(path)])
        assert result.exit_code == 1
        assert "would reformat" in result.stderr
        assert result.stdout == ""

    def test_check_passes_on_canonical_input(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        canonical = runner.invoke(app, ["fmt", str(path)]).stdout
        result = runner.invoke(app, ["fmt", "--check", "-"], input=canonical)
        assert result.exit_code == 0
        assert result.stdout == ""

    def test_in_place_and_output_together_is_a_usage_error(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["fmt", "-i", str(path), "-o", str(tmp_path / "x.bib")])
        assert result.exit_code == 2


class TestSort:
    def test_defaults_to_key_order(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["sort", str(path)])
        assert result.stdout.index("Adams2019") < result.stdout.index("Smith2020")

    def test_sorts_by_a_field(self, tmp_path: Path) -> None:
        # "Alpha Study" (Smith2020) before "Beta Book" (Adams2019): the opposite
        # of key order, so this fails if the writer silently re-sorts by key.
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["sort", "--by", "title", str(path)])
        assert result.exit_code == 0
        assert result.stdout.index("Smith2020") < result.stdout.index("Adams2019")

    def test_reverse_flips_the_order(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["sort", "--by", "year", "--reverse", str(path)])
        assert result.stdout.index("Smith2020") < result.stdout.index("Adams2019")

    def test_in_place_persists_the_non_canonical_order(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["sort", "--by", "title", "-i", str(path)])
        assert result.exit_code == 0
        written = path.read_text(encoding="utf-8")
        assert written.index("Smith2020") < written.index("Adams2019")

    def test_repeated_by_breaks_ties(self, tmp_path: Path) -> None:
        text = "@misc{x, year={2020}, title={Zed}}\n@misc{y, year={2020}, title={Abe}}\n"
        result = runner.invoke(
            app, ["sort", "--by", "year", "--by", "title", str(writeBib(tmp_path, text))]
        )
        assert result.stdout.index("Abe") < result.stdout.index("Zed")


class TestSearch:
    def test_match_is_printed_and_exits_zero(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["search", "author:smith", str(path)])
        assert result.exit_code == 0
        assert "Smith2020" in result.stdout
        assert "Adams2019" not in result.stdout

    def test_piped_output_is_tab_separated(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["search", "author:smith", str(path)])
        row = result.stdout.strip().split("\t")
        assert row[0] == "Smith2020"
        assert row[1] == "article"
        assert row[3] == "2020"

    def test_terms_are_combined_with_and(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["search", "author:smith year:2019", str(path)])
        assert result.exit_code == 1

    def test_no_match_exits_one_with_empty_stdout(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["search", "author:nobody", str(path)])
        assert result.exit_code == 1
        assert result.stdout == ""

    def test_json_carries_the_full_entry(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["search", "author:smith", str(path), "--json"])
        payload = json.loads(result.stdout)
        assert len(payload) == 1
        assert payload[0]["key"] == "Smith2020"
        assert payload[0]["type"] == "article"
        assert payload[0]["fields"]["journal"] == "Journal of Things"

    def test_unbalanced_quote_is_a_runtime_error(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["search", 'author:"smith', str(path)])
        assert result.exit_code == 3
        assert "invalid query" in result.stderr

    def test_terminal_output_is_a_table_with_headers(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(commands, "stdoutIsTty", lambda: True)
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["search", "author:smith", str(path)])
        assert result.exit_code == 0
        assert "Key" in result.stdout
        assert "Author" in result.stdout
        assert "Smith2020" in result.stdout
        assert "\t" not in result.stdout


class TestMerge:
    def test_combines_libraries_on_stdout(self, tmp_path: Path) -> None:
        one = writeBib(tmp_path, VALID, "one.bib")
        two = writeBib(tmp_path, "@misc{Zed2022, title={Zed}}\n", "two.bib")
        result = runner.invoke(app, ["merge", str(one), str(two)])
        assert result.exit_code == 0
        assert len(parseString(result.stdout)) == 3

    def test_key_collisions_are_reported_on_stderr(self, tmp_path: Path) -> None:
        one = writeBib(tmp_path, VALID, "one.bib")
        two = writeBib(tmp_path, "@misc{Smith2020, title={Clash}}\n", "two.bib")
        result = runner.invoke(app, ["merge", str(one), str(two)])
        assert result.exit_code == 0
        assert "Smith2020" in result.stderr
        assert "key collision" in result.stderr

    def test_strict_exits_one_on_collision(self, tmp_path: Path) -> None:
        one = writeBib(tmp_path, VALID, "one.bib")
        two = writeBib(tmp_path, "@misc{Smith2020, title={Clash}}\n", "two.bib")
        result = runner.invoke(app, ["merge", "--strict", str(one), str(two)])
        assert result.exit_code == 1
        assert len(parseString(result.stdout)) == 3

    def test_json_report_goes_to_stderr_not_stdout(self, tmp_path: Path) -> None:
        one = writeBib(tmp_path, VALID, "one.bib")
        two = writeBib(tmp_path, "@misc{Smith2020, title={Clash}}\n", "two.bib")
        result = runner.invoke(app, ["merge", str(one), str(two), "--json"])
        report = json.loads(result.stderr)
        assert report["keyCollisions"] == ["Smith2020"]
        assert len(parseString(result.stdout)) == 3

    def test_duplicate_report_carries_the_verdict_and_points_at_dedup(
        self, tmp_path: Path
    ) -> None:
        one = writeBib(tmp_path, "@misc{a, title={Same Thing Entirely Alike}}\n", "one.bib")
        two = writeBib(tmp_path, "@misc{b, title={Same Thing Entirely Alike}}\n", "two.bib")
        result = runner.invoke(app, ["merge", str(one), str(two)])
        assert result.exit_code == 0
        assert "review (title): a, b" in result.stderr
        assert "bibtidy dedup" in result.stderr

    def test_duplicate_titles_are_flagged(self, tmp_path: Path) -> None:
        one = writeBib(tmp_path, "@misc{a, title={Same Thing}}\n", "one.bib")
        two = writeBib(tmp_path, "@misc{b, title={same thing!}}\n", "two.bib")
        result = runner.invoke(app, ["merge", str(one), str(two), "--json"])
        report = json.loads(result.stderr)
        assert report["likelyDuplicates"][0]["reason"] == "title"
        assert report["likelyDuplicates"][0]["keys"] == ["a", "b"]

    def test_output_flag_writes_the_merged_file(self, tmp_path: Path) -> None:
        one = writeBib(tmp_path, VALID, "one.bib")
        two = writeBib(tmp_path, "@misc{Zed2022, title={Zed}}\n", "two.bib")
        target = tmp_path / "all.bib"
        result = runner.invoke(app, ["merge", str(one), str(two), "-o", str(target)])
        assert result.exit_code == 0
        assert result.stdout == ""
        assert len(parseString(target.read_text(encoding="utf-8"))) == 3


class TestKeygen:
    def test_assigns_keys_and_reports_the_mapping(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, "@article{old, author={Smith, Jane}, year={2020}}\n")
        result = runner.invoke(app, ["keygen", str(path)])
        assert result.exit_code == 0
        assert "old -> Smith2020" in result.stderr
        assert "@article{Smith2020" in result.stdout

    def test_disambiguates_collisions(self, tmp_path: Path) -> None:
        text = (
            "@article{one, author={Smith, Jane}, year={2020}}\n"
            "@article{two, author={Smith, Jane}, year={2020}}\n"
        )
        result = runner.invoke(app, ["keygen", str(writeBib(tmp_path, text))])
        assert sorted(parseString(result.stdout).keys()) == ["Smith2020", "Smith2020a"]

    def test_no_overwrite_keeps_existing_keys(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, "@article{Keep2020, author={Smith, Jane}, year={2020}}\n")
        result = runner.invoke(app, ["keygen", "--no-overwrite", str(path)])
        assert result.exit_code == 0
        assert "@article{Keep2020" in result.stdout
        assert result.stderr == ""

    def test_json_mapping_goes_to_stderr(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, "@article{old, author={Smith, Jane}, year={2020}}\n")
        result = runner.invoke(app, ["keygen", str(path), "--json"])
        assert json.loads(result.stderr) == {"old": "Smith2020"}
        assert len(parseString(result.stdout)) == 1

    def test_in_place_rewrites_the_file(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, "@article{old, author={Smith, Jane}, year={2020}}\n")
        result = runner.invoke(app, ["keygen", "-i", str(path)])
        assert result.exit_code == 0
        assert "Smith2020" in path.read_text(encoding="utf-8")


class TestIo:
    def test_dash_reads_stdin(self) -> None:
        result = runner.invoke(app, ["validate", "-"], input=INVALID)
        assert result.exit_code == 1
        assert "Nothing2021" in result.stdout

    def test_omitted_path_reads_stdin(self) -> None:
        result = runner.invoke(app, ["fmt"], input="@misc{a, title={A}}")
        assert result.exit_code == 0
        assert "@misc{a," in result.stdout

    def test_in_place_on_stdin_is_a_runtime_error(self) -> None:
        result = runner.invoke(app, ["fmt", "-i", "-"], input="@misc{a}")
        assert result.exit_code == 3
        assert "--in-place" in result.stderr

    def test_missing_file_is_a_runtime_error(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["validate", str(tmp_path / "nope.bib")])
        assert result.exit_code == 3
        assert "cannot read" in result.stderr

    def test_unwritable_output_is_a_runtime_error(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, VALID)
        result = runner.invoke(app, ["fmt", str(path), "-o", str(tmp_path / "no" / "x.bib")])
        assert result.exit_code == 3
        assert "cannot write" in result.stderr

    def test_non_utf8_input_is_a_runtime_error(self, tmp_path: Path) -> None:
        path = tmp_path / "latin.bib"
        path.write_bytes(b"@misc{a, title={caf\xe9}}")
        result = runner.invoke(app, ["validate", str(path)])
        assert result.exit_code == 3
        assert "UTF-8" in result.stderr

    def test_version_flag(self) -> None:
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert "bibtidy" in result.stdout

    def test_version_survives_an_uninstalled_source_tree(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def notInstalled(_name: str) -> str:
            raise PackageNotFoundError(_name)

        monkeypatch.setattr(commands, "packageVersion", notInstalled)
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert "unknown version" in result.stdout

    def test_no_args_shows_help(self) -> None:
        result = runner.invoke(app, [])
        assert "Usage" in result.stdout

    def test_entry_point_runs_the_app(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "argv", ["bibtidy", "--version"])
        with pytest.raises(SystemExit) as exit_info:
            main()
        assert exit_info.value.code == 0


class TestFixtures:
    def test_every_fixture_round_trips_through_fmt(self, fixture_bib: Path) -> None:
        once = runner.invoke(app, ["fmt", str(fixture_bib)])
        assert once.exit_code == 0
        twice = runner.invoke(app, ["fmt", "--check", "-"], input=once.stdout)
        assert twice.exit_code == 0
