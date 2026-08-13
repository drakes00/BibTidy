"""The `bibtidy dedup` command.

Two streams matter here. Without ``--apply`` the report is the data and belongs on
stdout; with ``--apply`` the merged library is the data, so every prompt and note
must be on stderr and stdout must re-parse as BibTeX.

Prompting is gated on ``stdinIsTty``, which is False under CliRunner, so the tests
that exercise the prompt loop patch it and feed answers through ``input=``.
"""

from __future__ import annotations

import json

from pathlib import Path

import pytest

from typer.testing import CliRunner

from bibtidy import parseString
from bibtidy.cli import app
from bibtidy.cli import dedup as dedupModule

runner = CliRunner(mix_stderr=False)

# a and b are the same paper under two DOI spellings and two entry types; c is
# unrelated. Merging a and b must ask about `title`, `doi` and the entry type.
PAIR = """\
@article{Alpha2020,
  author = {Smith, John},
  title = {A Study of Widget Reliability},
  journal = {Widget Journal},
  year = {2020},
  doi = {10.1234/widget},
}

@inproceedings{Alpha2020a,
  author = {Smith, John},
  title = {A study of widget reliability.},
  year = {2020},
  doi = {https://doi.org/10.1234/WIDGET},
  url = {https://example.invalid/widget},
}

@book{Unrelated2001,
  author = {Jones, Alice},
  title = {Something Else Entirely},
  publisher = {A Press},
  year = {2001},
}
"""

CLEAN = """\
@article{Only2020,
  author = {Smith, John},
  title = {A Lone Entry},
  journal = {Journal},
  year = {2020},
}
"""


def writeBib(tmpPath: Path, text: str, name: str = "refs.bib") -> Path:
    """Drop a .bib file into a temp dir and return its path."""
    path = tmpPath / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def interactive(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend stdin is a terminal, so --apply prompts."""
    monkeypatch.setattr(dedupModule, "stdinIsTty", lambda: True)


class TestReport:

    def test_findings_go_to_stdout_and_exit_one(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", str(writeBib(tmp_path, PAIR))])
        assert result.exit_code == 1
        assert "duplicate (doi): Alpha2020, Alpha2020a" in result.stdout

    def test_a_clean_library_is_silent_and_exits_zero(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", str(writeBib(tmp_path, CLEAN))])
        assert result.exit_code == 0
        assert result.stdout == ""

    def test_unrelated_entries_are_not_mentioned(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", str(writeBib(tmp_path, PAIR))])
        assert "Unrelated2001" not in result.stdout

    def test_reading_from_stdin(self) -> None:
        result = runner.invoke(app, ["dedup", "-"], input=PAIR)
        assert result.exit_code == 1
        assert "Alpha2020a" in result.stdout

    def test_json_report(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--json", str(writeBib(tmp_path, PAIR))])
        payload = json.loads(result.stdout)
        assert payload == [
            {
                "verdict": "duplicate",
                "reason": "doi",
                "keys": ["Alpha2020", "Alpha2020a"],
                "similarity": None,
            }
        ]

    def test_similarity_is_shown_for_title_rules(self, tmp_path: Path) -> None:
        text = """\
@article{A2020, author = {Smith, John}, title = {Alpha Beta Gamma Delta Epsilon}, year = {2020}}
@article{B1990, author = {Jones, Alice}, title = {Alpha Beta Gamma Delta Epsilon}, year = {1990}}
"""
        result = runner.invoke(app, ["dedup", str(writeBib(tmp_path, text))])
        assert "review (title 1.00): A2020, B1990" in result.stdout

    def test_threshold_can_be_loosened(self, tmp_path: Path) -> None:
        text = """\
@article{A2020, author = {Smith, John}, title = {Alpha Beta Gamma Delta}, year = {2020}}
@article{B2020, author = {Smith, John}, title = {Alpha Beta Gamma Epsilon}, year = {2020}}
"""
        path = writeBib(tmp_path, text)
        assert runner.invoke(app, ["dedup", str(path)]).exit_code == 0
        loose = runner.invoke(app, ["dedup", "--title-threshold", "0.5", str(path)])
        assert loose.exit_code == 1

    def test_out_of_range_threshold_is_a_usage_error(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--title-threshold", "2", str(writeBib(tmp_path, PAIR))])
        assert result.exit_code == 2

    def test_writing_flags_without_apply_are_a_usage_error(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "-i", str(writeBib(tmp_path, PAIR))])
        assert result.exit_code == 2

    def test_unreadable_file_is_a_runtime_error(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", str(tmp_path / "missing.bib")])
        assert result.exit_code == 3


class TestApplyNonInteractive:

    def test_stdout_is_the_merged_library(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))])
        library = parseString(result.stdout)
        assert library.keys() == ["Alpha2020", "Unrelated2001"]

    def test_the_base_entry_keeps_its_key_and_values(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))])
        entry = parseString(result.stdout).require("Alpha2020")
        assert entry.entryType == "article"
        assert entry.get("title") == "A Study of Widget Reliability"
        assert entry.get("doi") == "10.1234/widget"

    def test_fields_only_the_absorbed_entry_had_are_kept(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))])
        entry = parseString(result.stdout).require("Alpha2020")
        assert entry.get("url") == "https://example.invalid/widget"

    def test_discarded_values_are_reported_on_stderr(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))])
        assert "merged Alpha2020a -> Alpha2020" in result.stderr
        assert "discarded {A study of widget reliability.}" in result.stderr
        assert "gained url" in result.stderr

    def test_stdout_carries_no_commentary(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))])
        assert "merged" not in result.stdout

    def test_a_pipe_never_prompts(self) -> None:
        result = runner.invoke(app, ["dedup", "--apply", "-"], input=PAIR)
        assert result.exit_code == 0
        assert parseString(result.stdout).keys() == ["Alpha2020", "Unrelated2001"]

    def test_no_interactive_forces_the_fallback(self, tmp_path: Path, interactive: None) -> None:
        result = runner.invoke(app, ["dedup", "--apply", "--no-interactive", str(writeBib(tmp_path, PAIR))])
        assert result.exit_code == 0
        assert parseString(result.stdout).require("Alpha2020").get("doi") == "10.1234/widget"

    def test_in_place_rewrites_the_source(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, PAIR)
        result = runner.invoke(app, ["dedup", "--apply", "-i", str(path)])
        assert result.exit_code == 0
        assert parseString(path.read_text(encoding="utf-8")).keys() == [
            "Alpha2020",
            "Unrelated2001",
        ]

    def test_output_writes_elsewhere(self, tmp_path: Path) -> None:
        path = writeBib(tmp_path, PAIR)
        target = tmp_path / "merged.bib"
        runner.invoke(app, ["dedup", "--apply", "-o", str(target), str(path)])
        assert len(parseString(target.read_text(encoding="utf-8"))) == 2
        assert len(parseString(path.read_text(encoding="utf-8"))) == 3

    def test_json_reports_the_key_mapping_on_stderr(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", "--json", str(writeBib(tmp_path, PAIR))])
        assert json.loads(result.stderr) == {
            "Alpha2020a": "Alpha2020"
        }

    def test_a_merge_that_gains_nothing_reports_no_gains(self, tmp_path: Path) -> None:
        # The absorbed entry carries no field the base lacks, so there is nothing
        # to report as gained — only the conflicting title.
        text = """\
@article{A2020, author = {Smith, John}, title = {Widget Reliability Studies Here}, doi = {10.1/w}, year = {2020}}
@article{B2020, author = {Smith, John}, title = {Widget reliability studies here.}, doi = {10.1/w}, year = {2020}}
"""
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, text))])
        assert "merged B2020 -> A2020" in result.stderr
        assert "gained" not in result.stderr

    def test_nothing_to_merge_leaves_the_library_alone(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, CLEAN))])
        assert result.exit_code == 0
        assert parseString(result.stdout).keys() == ["Only2020"]


class TestApplyLeavesWorkBehind:
    # A preprint and its published paper: reported, never merged.
    VARIANT = """\
@misc{Pre2018,
  author = {Devlin, Jacob},
  title = {BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding},
  year = {2018},
  eprint = {1810.04805},
}

@inproceedings{Pub2019,
  author = {Devlin, Jacob},
  title = {BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding},
  booktitle = {NAACL},
  year = {2019},
  doi = {10.18653/v1/N19-1423},
}
"""

    def test_variants_survive_apply(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, self.VARIANT))])
        assert parseString(result.stdout).keys() == ["Pre2018", "Pub2019"]

    def test_remaining_clusters_are_reported_and_exit_one(self, tmp_path: Path) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, self.VARIANT))])
        assert result.exit_code == 1
        assert "not merged:" in result.stderr
        assert "variant (preprint" in result.stderr


class TestApplyInteractive:

    def test_prompt_defaults_to_the_base_entry(self, tmp_path: Path, interactive: None) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))], input="\n\n\n")
        entry = parseString(result.stdout).require("Alpha2020")
        assert entry.get("title") == "A Study of Widget Reliability"

    def test_choosing_the_other_value(self, tmp_path: Path, interactive: None) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))], input="2\n2\n2\n")
        entry = parseString(result.stdout).require("Alpha2020")
        assert entry.entryType == "inproceedings"
        assert entry.get("title") == "A study of widget reliability."
        assert entry.get("doi") == "https://doi.org/10.1234/WIDGET"

    def test_the_surviving_key_is_the_base_whatever_is_chosen(self, tmp_path: Path, interactive: None) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))], input="2\n2\n2\n")
        assert parseString(result.stdout).keys() == ["Alpha2020", "Unrelated2001"]

    def test_the_menu_is_written_to_stderr(self, tmp_path: Path, interactive: None) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))], input="\n\n\n")
        assert "cluster 1/1" in result.stderr
        assert "base: Alpha2020   also: Alpha2020a" in result.stderr
        assert "[default]" in result.stderr
        assert "cluster 1/1" not in result.stdout

    def test_a_nonsense_answer_keeps_the_default(self, tmp_path: Path, interactive: None) -> None:
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))], input="banana\n9\n0\n")
        entry = parseString(result.stdout).require("Alpha2020")
        assert entry.get("title") == "A Study of Widget Reliability"
        assert entry.get("doi") == "10.1234/widget"

    def test_a_cluster_without_conflicts_is_not_prompted(self, tmp_path: Path, interactive: None) -> None:
        text = """\
@article{A2020, author = {Smith, John}, title = {Widget Reliability}, doi = {10.1/w}, year = {2020}}
@article{B2020, author = {Smith, John}, title = {Widget Reliability}, doi = {10.1/w}, year = {2020}, url = {https://x.invalid}}
"""
        result = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, text))])
        assert "cluster 1/1" not in result.stderr
        assert parseString(result.stdout).require("A2020").get("url") == "https://x.invalid"


class TestIdempotence:

    def test_a_merged_library_merges_to_itself(self, tmp_path: Path) -> None:
        first = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))])
        second = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, first.stdout, "again.bib"))])
        assert second.stdout == first.stdout

    def test_the_merged_library_reports_clean(self, tmp_path: Path) -> None:
        merged = runner.invoke(app, ["dedup", "--apply", str(writeBib(tmp_path, PAIR))])
        result = runner.invoke(app, ["dedup", str(writeBib(tmp_path, merged.stdout, "merged.bib"))])
        assert result.exit_code == 0
