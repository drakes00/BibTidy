"""Duplicate detection and resolution.

`tests/fixtures/duplicates.bib` carries one entry pair per rule and per guard, so
the rule table in `bibtidy/core/dedup` and this file stay in step: a rule that
stops firing breaks a named test here.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bibtidy import Entry, Library, parseFile
from bibtidy.core.dedup import (
    DUPLICATE,
    REVIEW,
    TYPE_FIELD,
    VARIANT,
    Cluster,
    _candidatePairs,
    _classify,
    _signature,
    applyMerge,
    findDuplicates,
    planMerge,
)
from bibtidy.core.normalize import TITLE_THRESHOLD, titleTokens


@pytest.fixture
def duplicates(fixtures_dir: Path) -> Library:
    """The worked-case fixture, parsed."""
    return parseFile(fixtures_dir / "duplicates.bib")


def clusterFor(library: Library, *keys: str) -> Cluster | None:
    """The cluster whose key set is exactly ``keys``, or None."""
    wanted = frozenset(keys)
    for cluster in findDuplicates(library):
        if frozenset(cluster.keys) == wanted:
            return cluster
    return None


def pair(left: dict[str, str], right: dict[str, str], *, types: tuple[str, str] = ("article", "article")) -> Library:
    """A two-entry library keyed ``a`` and ``b``."""
    return Library([Entry(types[0], "a", left), Entry(types[1], "b", right)])


class TestIdentifierRules:

    def test_doi_matches_across_resolver_prefixes(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        assert (cluster.verdict, cluster.reason) == (DUPLICATE, "doi")

    def test_arxiv_matches_across_version_suffixes(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Goodfellow2014", "Goodfellow2014a")
        assert cluster is not None
        assert (cluster.verdict, cluster.reason) == (DUPLICATE, "arxiv")

    def test_isbn_matches_across_hyphenation(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Cormen2009", "Cormen2009a")
        assert cluster is not None
        assert (cluster.verdict, cluster.reason) == (DUPLICATE, "isbn")

    def test_pmid_match(self) -> None:
        library = pair({
            "pmid": "12345678"
        }, {
            "pmid": "PMID: 12345678"
        })
        clusters = findDuplicates(library)
        assert [(c.verdict, c.reason) for c in clusters] == [(DUPLICATE, "pmid")]

    def test_identifier_beats_a_disagreeing_title(self) -> None:
        library = pair(
            {
                "doi": "10.1/x",
                "title": "Something Entirely Different"
            },
            {
                "doi": "10.1/x",
                "title": "Nothing Alike At All"
            },
        )
        assert findDuplicates(library)[0].reason == "doi"

    def test_similarity_is_absent_when_no_title_rule_fired(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None and cluster.similarity is None


class TestPreprintRule:

    def test_preprint_and_published_paper_are_a_variant(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Devlin2018", "Devlin2019")
        assert cluster is not None
        assert (cluster.verdict, cluster.reason) == (VARIANT, "preprint")

    def test_variant_outranks_the_title_author_year_rule(self) -> None:
        # Same title, same author, one year apart: rule 5 would call these
        # duplicates if the preprint rule did not come first.
        library = pair(
            {
                "author": "Devlin, Jacob",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2018",
                "eprint": "1810.04805"
            },
            {
                "author": "Devlin, Jacob",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2019",
                "doi": "10.1/x"
            },
        )
        assert findDuplicates(library)[0].verdict == VARIANT

    def test_both_sides_holding_a_doi_is_not_a_preprint_pair(self) -> None:
        library = pair(
            {
                "author": "A, B",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2018",
                "eprint": "1810.04805",
                "doi": "10.1/x"
            },
            {
                "author": "A, B",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2019",
                "doi": "10.1/y"
            },
        )
        assert findDuplicates(library)[0].verdict == DUPLICATE


class TestTitleRules:

    def test_identical_title_same_author_close_years_is_a_duplicate(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Shannon1948", "Shannon1949")
        assert cluster is not None
        assert (cluster.verdict, cluster.reason) == (DUPLICATE, "title+author+year")
        assert cluster.similarity == 1.0

    def test_a_dropped_subtitle_is_reported_rather_than_merged(self, duplicates: Library) -> None:
        # Scores 1.00 through containment and agrees on author and year, but the
        # titles are not word for word the same, so it is never merged.
        cluster = clusterFor(duplicates, "Schmidhuber2015", "Schmidhuber2015a")
        assert cluster is not None
        assert (cluster.verdict, cluster.reason) == (REVIEW, "title+author+year")
        assert cluster.similarity == 1.0

    def test_a_high_score_alone_never_merges(self, duplicates: Library) -> None:
        # Two Arm manuals for different processors: every word but the model
        # number and the version agrees, landing exactly on the threshold.
        cluster = clusterFor(duplicates, "ArmR52", "ArmA76ae")
        assert cluster is not None
        assert cluster.verdict == REVIEW
        assert cluster.similarity == 0.8

    def test_same_author_distant_years_is_only_review(self) -> None:
        library = pair(
            {
                "author": "Schmidhuber, Jürgen",
                "title": "A Survey of Deep Learning",
                "year": "2005"
            },
            {
                "author": "Schmidhuber, Jürgen",
                "title": "A Survey of Deep Learning",
                "year": "2020"
            },
        )
        clusters = findDuplicates(library)
        assert [(c.verdict, c.reason) for c in clusters] == [(REVIEW, "title+author")]

    def test_generic_title_with_different_authors_is_only_review(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Smith2019", "Jones2021")
        assert cluster is not None
        assert (cluster.verdict, cluster.reason) == (REVIEW, "title")

    def test_same_surname_different_forename_is_not_a_duplicate(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "SmithJohn2020", "SmithJane2020")
        assert cluster is not None
        assert cluster.verdict == REVIEW
        assert cluster.reason == "title"

    def test_an_initial_stays_compatible_with_the_spelled_out_forename(self) -> None:
        library = pair(
            {
                "author": "Smith, J.",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2020"
            },
            {
                "author": "Smith, John",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2020"
            },
        )
        assert findDuplicates(library)[0].reason == "title+author+year"

    def test_a_bare_surname_stays_compatible_with_a_forename(self) -> None:
        library = pair(
            {
                "author": "Smith",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2020"
            },
            {
                "author": "Smith, John",
                "title": "Alpha Beta Gamma Delta Epsilon",
                "year": "2020"
            },
        )
        assert findDuplicates(library)[0].reason == "title+author+year"

    def test_missing_years_do_not_count_as_close(self) -> None:
        library = pair(
            {
                "author": "Smith, John",
                "title": "Alpha Beta Gamma Delta Epsilon"
            },
            {
                "author": "Smith, John",
                "title": "Alpha Beta Gamma Delta Epsilon"
            },
        )
        assert findDuplicates(library)[0].reason == "title+author"


class TestGuards:

    def test_volume_numbers_are_reported_but_never_merged(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Knuth1968", "Knuth1969")
        assert cluster is not None
        assert cluster.verdict == REVIEW

    def test_no_duplicate_rests_on_a_title_that_is_not_identical(self, duplicates: Library) -> None:
        # The property the whole rule set turns on: a `duplicate` is either backed
        # by a shared identifier or by two titles that are word for word the same.
        entries = {
            entry.key: entry
            for entry in duplicates
        }
        for cluster in findDuplicates(duplicates):
            if cluster.verdict != DUPLICATE or not cluster.reason.startswith("title"):
                continue
            titles = {titleTokens(entries[key])
                      for key in cluster.keys}
            assert len(titles) == 1, f"{cluster.reason} merged differing titles"

    def test_a_short_title_inside_a_long_one_is_not_a_match(self, duplicates: Library) -> None:
        assert clusterFor(duplicates, "Bengio2015", "Mnih2015") is None

    def test_an_unrelated_entry_is_reported_nowhere(self, duplicates: Library) -> None:
        keys = {key
                for cluster in findDuplicates(duplicates)
                for key in cluster.keys}
        assert "Lonely2023" not in keys

    def test_an_empty_library_finds_nothing(self) -> None:
        assert findDuplicates(Library()) == []

    def test_entries_without_titles_or_identifiers_match_nothing(self) -> None:
        library = Library([Entry("misc", "a", {}), Entry("misc", "b", {})])
        assert findDuplicates(library) == []

    def test_threshold_can_be_loosened(self) -> None:
        library = pair(
            {
                "author": "Smith, John",
                "title": "Alpha Beta Gamma Delta",
                "year": "2020"
            },
            {
                "author": "Smith, John",
                "title": "Alpha Beta Gamma Epsilon",
                "year": "2020"
            },
        )
        assert findDuplicates(library) == []
        # A looser threshold brings the pair into the report, but the titles still
        # differ, so it arrives as a review rather than a duplicate.
        assert findDuplicates(library, threshold=0.5)[0].verdict == REVIEW


class TestClustering:

    def test_three_copies_join_one_cluster(self) -> None:
        fields = {
            "doi": "10.1/x",
            "title": "Alpha Beta Gamma Delta Epsilon"
        }
        library = Library([Entry("article", key, dict(fields)) for key in ("a", "b", "c")])
        clusters = findDuplicates(library)
        assert len(clusters) == 1
        assert clusters[0].keys == ("a", "b", "c")

    def test_a_weak_link_does_not_join_a_strong_cluster(self) -> None:
        # a and b share a DOI; b and c only share a title with no other agreement.
        library = Library(
            [
                Entry(
                    "article", "a", {
                        "author": "X, Y",
                        "title": "Alpha Beta Gamma Delta Epsilon",
                        "doi": "10.1/x",
                        "year": "2020"
                    }
                ),
                Entry(
                    "article", "b", {
                        "author": "X, Y",
                        "title": "Alpha Beta Gamma Delta Epsilon",
                        "doi": "10.1/x",
                        "year": "2020"
                    }
                ),
                Entry("article", "c", {
                    "author": "Q, R",
                    "title": "Alpha Beta Gamma Delta Epsilon",
                    "year": "1990"
                }),
            ]
        )
        clusters = findDuplicates(library)
        assert [(c.verdict, c.keys) for c in clusters] == [
            (DUPLICATE, ("a", "b")),
            (REVIEW, ("a", "b", "c")),
        ]

    def test_keys_follow_library_order(self) -> None:
        library = Library([
            Entry("article", "zeta", {
                "doi": "10.1/x"
            }),
            Entry("article", "alpha", {
                "doi": "10.1/x"
            }),
        ])
        assert findDuplicates(library)[0].keys == ("zeta", "alpha")

    def test_duplicates_are_reported_before_variants_and_reviews(self, duplicates: Library) -> None:
        verdicts = [cluster.verdict for cluster in findDuplicates(duplicates)]
        assert verdicts == sorted(verdicts, key=[DUPLICATE, VARIANT, REVIEW].index)

    def test_detection_is_deterministic(self, duplicates: Library) -> None:
        assert findDuplicates(duplicates) == findDuplicates(duplicates)


class TestBlocking:
    """Restricting the candidate pairs must change the running time, not the result."""

    def test_a_pair_landing_exactly_on_the_threshold_is_still_found(self) -> None:
        # Ten tokens each, sharing eight: similarity is exactly 0.80. The tokens
        # they do not share are also their rarest, so this pair is only found if
        # each entry is probed with three tokens. Computing the probe count as
        # int((1 - 0.8) * 10) + 1 yields two, and the pair vanishes.
        library = pair(
            {
                "title": "Arm Cortex-R52 Processor Technical Reference Manual (version 1.0)"
            },
            {
                "title": "Arm Cortex-A76ae Core Technical Reference Manual (version 0.1)"
            },
        )
        clusters = findDuplicates(library)
        assert len(clusters) == 1
        assert clusters[0].similarity == 0.8

    def test_blocking_agrees_with_comparing_every_pair(self, duplicates: Library) -> None:
        entries = list(duplicates)
        signatures = [_signature(entry) for entry in entries]
        everyPair = {
            (left, right)
            for left in range(len(entries))
            for right in range(left + 1, len(entries))
            if _classify(signatures[left], signatures[right], TITLE_THRESHOLD)
        }
        blocked = set(_candidatePairs(signatures, TITLE_THRESHOLD))
        assert everyPair <= blocked


class TestPlanMerge:

    def test_base_is_the_first_entry_in_the_file(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        assert plan.baseKey == "Vaswani2017"
        assert plan.absorbed == ("Vaswani2017a",)

    def test_fields_only_one_entry_carries_are_gained(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        assert plan.gained["url"] == "https://papers.nips.cc/paper/7181"
        # `pages` is already on the base entry, so it is not a gain.
        assert "pages" not in plan.gained

    def test_disagreeing_fields_become_conflicts(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        assert {conflict.field
                for conflict in plan.conflicts} >= {"title", "doi", TYPE_FIELD}

    def test_the_base_value_comes_first_in_every_conflict(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        for conflict in plan.conflicts:
            assert conflict.values[0][0] == plan.baseKey

    def test_entry_type_disagreement_is_a_conflict(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        conflict = next(c for c in plan.conflicts if c.field == TYPE_FIELD)
        assert dict((key, value) for key, value in conflict.values) == {
            "Vaswani2017": "article",
            "Vaswani2017a": "inproceedings",
        }

    def test_matching_entry_types_are_no_conflict(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Goodfellow2014", "Goodfellow2014a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        assert all(conflict.field != TYPE_FIELD for conflict in plan.conflicts)

    def test_tags_are_unioned_rather_than_disputed(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Schmidhuber2015", "Schmidhuber2015a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        assert plan.gained["bibtidytags"] == "reading-list, survey"
        assert all(conflict.field != "bibtidytags" for conflict in plan.conflicts)

    def test_planning_changes_nothing(self, duplicates: Library) -> None:
        before = len(duplicates)
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        planMerge(duplicates, cluster)
        assert len(duplicates) == before
        assert duplicates.get("Vaswani2017a") is not None

    def test_unknown_key_raises(self, duplicates: Library) -> None:
        with pytest.raises(KeyError):
            planMerge(duplicates, Cluster(DUPLICATE, "doi", ("Vaswani2017", "nope")))

    def test_entries_sharing_a_key_resolve_to_distinct_entries(self) -> None:
        library = Library(
            [
                Entry("article", "same", {
                    "doi": "10.1/x",
                    "title": "First"
                }),
                Entry("article", "same", {
                    "doi": "10.1/x",
                    "note": "Second"
                }),
            ]
        )
        plan = planMerge(library, findDuplicates(library)[0])
        assert plan.gained["note"] == "Second"


class TestApplyMerge:

    def test_absorbed_entries_disappear(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        applyMerge(duplicates, plan, {
            c.field: c.values[0][1]
            for c in plan.conflicts
        })
        assert duplicates.get("Vaswani2017a") is None
        assert duplicates.get("Vaswani2017") is not None

    def test_gained_fields_land_on_the_base(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        applyMerge(duplicates, plan, {
            c.field: c.values[0][1]
            for c in plan.conflicts
        })
        assert duplicates.require("Vaswani2017").get("url") == ("https://papers.nips.cc/paper/7181")

    def test_the_chosen_value_wins(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        choices = {
            c.field: c.values[0][1]
            for c in plan.conflicts
        }
        choices["title"] = "Attention is all you need."
        applyMerge(duplicates, plan, choices)
        assert duplicates.require("Vaswani2017").get("title") == "Attention is all you need."

    def test_choosing_a_different_entry_type(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        choices = {
            c.field: c.values[0][1]
            for c in plan.conflicts
        }
        choices[TYPE_FIELD] = "inproceedings"
        applyMerge(duplicates, plan, choices)
        assert duplicates.require("Vaswani2017").entryType == "inproceedings"

    def test_unioned_tags_survive(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Schmidhuber2015", "Schmidhuber2015a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        applyMerge(duplicates, plan, {
            c.field: c.values[0][1]
            for c in plan.conflicts
        })
        assert duplicates.require("Schmidhuber2015").get("bibtidytags") == "reading-list, survey"

    def test_a_missing_choice_raises(self, duplicates: Library) -> None:
        cluster = clusterFor(duplicates, "Vaswani2017", "Vaswani2017a")
        assert cluster is not None
        plan = planMerge(duplicates, cluster)
        with pytest.raises(KeyError):
            applyMerge(duplicates, plan, {})

    def test_merging_every_duplicate_is_idempotent(self, duplicates: Library) -> None:
        for _ in range(2):
            for cluster in [c for c in findDuplicates(duplicates) if c.verdict == DUPLICATE]:
                plan = planMerge(duplicates, cluster)
                applyMerge(duplicates, plan, {
                    c.field: c.values[0][1]
                    for c in plan.conflicts
                })

        remaining = findDuplicates(duplicates)
        assert all(cluster.verdict != DUPLICATE for cluster in remaining)
        assert {cluster.keys
                for cluster in remaining} == {
                    ("Devlin2018", "Devlin2019"),  # variant: preprint and paper
                    ("Schmidhuber2015", "Schmidhuber2015a"),  # review: subtitle dropped
                    ("Knuth1968", "Knuth1969"),  # review: volume numbers differ
                    ("ArmR52", "ArmA76ae"),  # review: different processors
                    ("Smith2019", "Jones2021"),  # review: generic shared title
                    ("SmithJohn2020", "SmithJane2020"),  # review: two different Smiths
                }
