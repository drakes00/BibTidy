"""Library merging: concatenation, key collisions, and the duplicates it surfaces.

Merging deliberately resolves nothing. It reports what combining the files created
and leaves the deciding to `bibtidy dedup`; the detection rules themselves are
tested in `tests/test_dedup.py`.
"""

from __future__ import annotations

from bibtidy import Entry, Library, MergeResult, merge


class TestMerge:

    def test_concatenation(self) -> None:
        lib1 = Library([Entry("article", "a", {}), Entry("article", "b", {})])
        lib2 = Library([Entry("book", "c", {})])
        result = merge([lib1, lib2])
        assert len(result.library) == 3

    def test_entries_keep_their_input_order(self) -> None:
        lib1 = Library([Entry("article", "z", {})])
        lib2 = Library([Entry("article", "a", {})])
        assert merge([lib1, lib2]).library.keys() == ["z", "a"]

    def test_key_collisions_detected(self) -> None:
        lib1 = Library([Entry("article", "dup", {})])
        lib2 = Library([Entry("article", "dup", {})])
        result = merge([lib1, lib2])
        assert result.keyCollisions == ["dup"]

    def test_no_collisions(self) -> None:
        lib1 = Library([Entry("article", "a", {})])
        lib2 = Library([Entry("article", "b", {})])
        result = merge([lib1, lib2])
        assert result.keyCollisions == []

    def test_merging_nothing_is_empty(self) -> None:
        result = merge([])
        assert len(result.library) == 0
        assert result.likelyDuplicates == []


class TestLikelyDuplicates:

    def test_the_same_paper_in_two_files_is_flagged(self) -> None:
        lib1 = Library([Entry("article", "a", {
            "doi": "10.1234/test"
        })])
        lib2 = Library([Entry("article", "b", {
            "doi": "10.1234/test"
        })])
        clusters = merge([lib1, lib2]).likelyDuplicates
        assert len(clusters) == 1
        assert (clusters[0].verdict, clusters[0].reason) == ("duplicate", "doi")
        assert clusters[0].keys == ("a", "b")

    def test_one_pair_is_reported_once(self) -> None:
        # Same DOI *and* same title. The old two-pass overlap check reported this
        # pair twice, once under each signal.
        fields = {
            "doi": "10.1234/test",
            "title": "Alpha Beta Gamma Delta Epsilon"
        }
        lib1 = Library([Entry("article", "a", dict(fields))])
        lib2 = Library([Entry("article", "b", dict(fields))])
        assert len(merge([lib1, lib2]).likelyDuplicates) == 1

    def test_distinct_entries_are_not_flagged(self) -> None:
        lib1 = Library([Entry("article", "a", {
            "title": "Title A",
            "doi": "10.000/A"
        })])
        lib2 = Library([Entry("article", "b", {
            "title": "Title B",
            "doi": "10.000/B"
        })])
        assert merge([lib1, lib2]).likelyDuplicates == []

    def test_merging_one_library_still_reports_its_own_duplicates(self) -> None:
        lib = Library(
            [
                Entry("article", "a", {
                    "doi": "10.1234/test"
                }),
                Entry("article", "b", {
                    "doi": "10.1234/TEST"
                }),
            ]
        )
        assert len(merge([lib]).likelyDuplicates) == 1


class TestMergeResult:

    def test_result_type(self) -> None:
        result = merge([Library()])
        assert isinstance(result, MergeResult)
        assert isinstance(result.keyCollisions, list)
        assert isinstance(result.likelyDuplicates, list)
