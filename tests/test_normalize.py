"""Field normalisation and title similarity.

The title tests are the important ones. `titlesMatch` decides only whether a pair
is worth reporting; `titlesIdentical` is the stricter bar that duplicate detection
requires before merging two entries on the strength of their titles alone. The
containment fallback and the length guards each exist because of a specific pair of
real titles, and each of those pairs is checked here.
"""

from __future__ import annotations

import pytest

from bibtidy import Entry
from bibtidy.core.normalize import (
    MIN_CONTAINMENT_TOKENS,
    cleanText,
    entryYear,
    firstAuthorForename,
    firstAuthorSurname,
    forenamesAgree,
    normalizedArxiv,
    normalizedDoi,
    normalizedIsbn,
    normalizedPmid,
    titleSimilarity,
    titleTokens,
    titlesIdentical,
    titlesMatch,
)


def titled(text: str) -> frozenset[str]:
    """The token set of a bare title."""
    return titleTokens(Entry("article", "k", {
        "title": text
    }))


class TestCleanText:

    def test_strips_latex_commands(self) -> None:
        assert cleanText(r"Ma{\v{r}}{\'\i}k") == "Mark"

    def test_strips_punctuation_and_spaces(self) -> None:
        assert cleanText("van der Berg-Smith") == "vanderBergSmith"

    def test_empty_stays_empty(self) -> None:
        assert cleanText("") == ""


class TestAuthor:

    @pytest.mark.parametrize(
        "author, expected",
        [
            ("Doe, Jane", "Doe"),
            ("Jane Doe", "Doe"),
            ("Smith, John and Jones, Alice", "Smith"),
            ("Ludwig van Beethoven", "Beethoven"),
            ("", ""),
        ],
    )
    def test_surname(self, author: str, expected: str) -> None:
        assert firstAuthorSurname(Entry("article", "k", {
            "author": author
        })) == expected

    def test_surname_falls_back_to_editor(self) -> None:
        entry = Entry("book", "k", {
            "editor": "Knuth, Donald"
        })
        assert firstAuthorSurname(entry) == "Knuth"

    @pytest.mark.parametrize(
        "author, expected",
        [
            ("Smith, John", "john"),
            ("Smith, Jane", "jane"),
            ("Smith, J.", "j"),
            ("Smith, John Ronald", "john"),
            ("John Smith", "john"),
            ("Smith", ""),
            ("", ""),
        ],
    )
    def test_forename(self, author: str, expected: str) -> None:
        assert firstAuthorForename(Entry("article", "k", {
            "author": author
        })) == expected


class TestForenamesAgree:

    @pytest.mark.parametrize(
        "left, right",
        [
            ("john", "john"),
            ("j", "john"),  # an initial against the spelled-out name
            ("john", "j"),
            ("", "john"),  # an entry that names no forename says nothing
            ("john", ""),
            ("", ""),
        ],
    )
    def test_compatible(self, left: str, right: str) -> None:
        assert forenamesAgree(left, right)

    @pytest.mark.parametrize(
        "left, right",
        [
            ("john", "jane"),  # a shared initial is not a shared person
            ("j", "alice"),
            ("john", "alice"),
        ],
    )
    def test_incompatible(self, left: str, right: str) -> None:
        assert not forenamesAgree(left, right)


class TestYear:

    @pytest.mark.parametrize(
        "fields, expected",
        [
            ({
                "year": "2020"
            }, "2020"),
            ({
                "date": "2020-05-04"
            }, "2020"),
            ({
                "year": "in press"
            }, ""),
            ({
                "year": "",
                "date": "1999-01"
            }, "1999"),
            ({}, ""),
        ],
    )
    def test_year(self, fields: dict[str, str], expected: str) -> None:
        assert entryYear(Entry("article", "k", fields)) == expected


class TestIdentifiers:

    @pytest.mark.parametrize(
        "raw",
        [
            "10.1145/3292500",
            "https://doi.org/10.1145/3292500",
            "http://dx.doi.org/10.1145/3292500",
            "doi:10.1145/3292500",
            "10.1145/3292500 ",
        ],
    )
    def test_doi_forms_all_normalise_alike(self, raw: str) -> None:
        assert normalizedDoi(Entry("article", "k", {
            "doi": raw
        })) == "10.1145/3292500"

    def test_doi_is_lowercased(self) -> None:
        assert normalizedDoi(Entry("article", "k", {
            "doi": "10.18653/V1/N19-1423"
        })) == ("10.18653/v1/n19-1423")

    def test_missing_doi_is_empty(self) -> None:
        assert normalizedDoi(Entry("article", "k", {})) == ""

    @pytest.mark.parametrize(
        "fields",
        [
            {
                "eprint": "1810.04805"
            },
            {
                "eprint": "arXiv:1810.04805"
            },
            {
                "eprint": "1810.04805v2"
            },
            {
                "eprint": "arXiv:1810.04805v11"
            },
            {
                "url": "https://arxiv.org/abs/1810.04805v3"
            },
            {
                "note": "Preprint on arXiv:1810.04805"
            },
        ],
    )
    def test_arxiv_version_and_prefix_are_stripped(self, fields: dict[str, str]) -> None:
        assert normalizedArxiv(Entry("misc", "k", fields)) == "1810.04805"

    def test_arxiv_old_style_identifier(self) -> None:
        entry = Entry("misc", "k", {
            "eprint": "hep-th/9901001v2"
        })
        assert normalizedArxiv(entry) == "hep-th/9901001"

    def test_eprint_from_another_archive_is_ignored(self) -> None:
        entry = Entry("misc", "k", {
            "eprint": "12345",
            "archiveprefix": "HAL"
        })
        assert normalizedArxiv(entry) == ""

    def test_url_without_arxiv_is_ignored(self) -> None:
        entry = Entry("misc", "k", {
            "url": "https://example.invalid/1810.04805"
        })
        assert normalizedArxiv(entry) == ""

    def test_the_word_arxiv_without_an_id_yields_nothing(self) -> None:
        entry = Entry("misc", "k", {
            "url": "https://arxiv.org/",
            "note": "seen on arXiv"
        })
        assert normalizedArxiv(entry) == ""

    def test_an_unparseable_eprint_yields_nothing(self) -> None:
        assert normalizedArxiv(Entry("misc", "k", {
            "eprint": "not-an-id"
        })) == ""

    def test_isbn_hyphens_removed(self) -> None:
        left = Entry("book", "a", {
            "isbn": "978-0-262-03384-8"
        })
        right = Entry("book", "b", {
            "isbn": "9780262033848"
        })
        assert normalizedIsbn(left) == normalizedIsbn(right) == "9780262033848"

    def test_pmid_digits_only(self) -> None:
        assert normalizedPmid(Entry("article", "k", {
            "pmid": "PMID: 12345678"
        })) == "12345678"


class TestTitleTokens:

    def test_case_and_punctuation_are_dropped(self) -> None:
        assert titled("Deep Learning.") == titled("deep learning")

    def test_latex_commands_are_stripped(self) -> None:
        assert titled(r"{\'E}tude") == frozenset({"etude"})

    def test_accented_name_stays_one_token(self) -> None:
        # Brace-preserving tokenisation would leave "ma" and "k" as separate
        # tokens here, and the title would then match almost nothing.
        assert titled(r"Ma{\v{r}}{\'\i}k and Colleagues") == frozenset({"mark", "and", "colleagues"})

    def test_missing_title_is_empty(self) -> None:
        assert titleTokens(Entry("article", "k", {})) == frozenset()


class TestTitleSimilarity:

    def test_identical_titles_score_one(self) -> None:
        assert titleSimilarity(titled("Deep Residual Learning"), titled("deep residual learning")) == 1.0

    def test_empty_side_scores_zero(self) -> None:
        assert titleSimilarity(frozenset(), titled("Anything At All")) == 0.0

    def test_disjoint_titles_score_zero(self) -> None:
        assert titleSimilarity(titled("Alpha Beta"), titled("Gamma Delta")) == 0.0

    def test_containment_lifts_a_dropped_subtitle(self) -> None:
        short = titled("A Survey of Deep Learning")
        long = titled("A Survey of Deep Learning: Methods and Applications")
        # Jaccard alone would score 5/8; containment reports the whole short title.
        assert titleSimilarity(short, long) == 1.0

    def test_containment_needs_enough_tokens(self) -> None:
        short = titled("Deep Learning")
        long = titled("Deep Learning for Autonomous Driving in Urban Environments")
        assert len(short) < MIN_CONTAINMENT_TOKENS
        assert titleSimilarity(short, long) < 0.8

    def test_containment_needs_comparable_lengths(self) -> None:
        short = titled("Robust Optimisation Under Bounded Uncertainty")
        long = titled(
            "Robust Optimisation Under Bounded Uncertainty With Applications "
            "To Power Grids And Water Networks Considered Jointly"
        )
        assert len(short) >= MIN_CONTAINMENT_TOKENS
        assert titleSimilarity(short, long) < 0.8


class TestTitlesMatch:

    @pytest.mark.parametrize(
        "left, right",
        [
            ("Attention Is All You Need", "Attention is all you need."),
            ("Deep Residual Learning for Image Recognition", "Deep residual learning for image recognition"),
            ("A Survey of Deep Learning", "A Survey of Deep Learning: Methods and Applications"),
            # Alike enough to report. Whether they are the same work is decided by
            # titlesIdentical, not here — these two are different books.
            ("The Art of Computer Programming, Volume 1", "The Art of Computer Programming, Volume 2"),
        ],
    )
    def test_matching_pairs(self, left: str, right: str) -> None:
        assert titlesMatch(titled(left), titled(right))

    @pytest.mark.parametrize(
        "left, right",
        [
            # The token guard: the short title is inside the long one.
            ("Deep Learning", "Deep Learning for Autonomous Driving in Urban Environments"),
            ("Alpha Beta Gamma", "Delta Epsilon Zeta"),
        ],
    )
    def test_non_matching_pairs(self, left: str, right: str) -> None:
        assert not titlesMatch(titled(left), titled(right))

    def test_threshold_is_adjustable(self) -> None:
        left, right = titled("Alpha Beta Gamma Delta"), titled("Alpha Beta Gamma Epsilon")
        assert not titlesMatch(left, right)
        assert titlesMatch(left, right, threshold=0.5)

    def test_empty_titles_never_match(self) -> None:
        assert not titlesMatch(frozenset(), frozenset())


class TestTitlesIdentical:

    @pytest.mark.parametrize(
        "left, right",
        [
            ("Deep Residual Learning for Image Recognition", "Deep residual learning for image recognition."),
            ("Attention Is All You Need", "attention is all you need"),
            # Word order is already normalised away by the token set.
            ("Alpha Beta Gamma", "Gamma Alpha Beta"),
        ],
    )
    def test_identical(self, left: str, right: str) -> None:
        assert titlesIdentical(titled(left), titled(right))

    @pytest.mark.parametrize(
        "left, right",
        [
            # A dropped subtitle scores 1.00 through containment, but the two
            # titles are not word for word the same.
            ("A Survey of Deep Learning", "A Survey of Deep Learning: Methods and Applications"),
            ("The Art of Computer Programming, Volume 1", "The Art of Computer Programming, Volume 2"),
            (
                "Arm Cortex-R52 Processor Technical Reference Manual (version 1.0)",
                "Arm Cortex-A76ae Core Technical Reference Manual (version 0.1)",
            ),
        ],
    )
    def test_not_identical(self, left: str, right: str) -> None:
        assert not titlesIdentical(titled(left), titled(right))

    def test_a_dropped_subtitle_scores_one_but_is_not_identical(self) -> None:
        left = titled("A Survey of Deep Learning")
        right = titled("A Survey of Deep Learning: Methods and Applications")
        assert titleSimilarity(left, right) == 1.0
        assert not titlesIdentical(left, right)

    def test_absent_titles_are_not_identical(self) -> None:
        # Two entries that name no title are unknown, not the same work.
        assert not titlesIdentical(frozenset(), frozenset())
