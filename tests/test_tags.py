"""Tags & collections: get/set/add/remove and group-by helpers."""

from __future__ import annotations

from bibtidy import (
    Entry,
    Library,
    TAGS_FIELD,
    COLLECTIONS_FIELD,
    addCollection,
    addTag,
    getCollections,
    getTags,
    groupByCollection,
    groupByTag,
    removeCollection,
    removeTag,
    setCollections,
    setTags,
)


class TestTagOperations:

    def test_get_tags_empty(self) -> None:
        e = Entry("article", "x", {})
        assert getTags(e) == []

    def test_get_tags_parses_values(self) -> None:
        e = Entry("article", "x", {
            TAGS_FIELD: "  tag1 , tag2 ,  tag3  "
        })
        assert getTags(e) == ["tag1", "tag2", "tag3"]

    def test_set_tags_canonicalizes(self) -> None:
        e = Entry("article", "x", {})
        setTags(e, ["zebra", "alpha", "beta"])
        assert e.fields[TAGS_FIELD] == "alpha, beta, zebra"

    def test_set_tags_deduplicates(self) -> None:
        e = Entry("article", "x", {})
        setTags(e, ["a", "b", "a"])
        assert e.fields[TAGS_FIELD] == "a, b"

    def test_set_tags_empty_clears_field(self) -> None:
        e = Entry("article", "x", {
            TAGS_FIELD: "old"
        })
        setTags(e, [])
        assert TAGS_FIELD not in e.fields

    def test_add_tag(self) -> None:
        e = Entry("article", "x", {})
        addTag(e, "alpha")
        addTag(e, "beta")
        addTag(e, "alpha")
        assert getTags(e) == ["alpha", "beta"]

    def test_remove_tag(self) -> None:
        e = Entry("article", "x", {
            TAGS_FIELD: "alpha, beta, gamma"
        })
        removeTag(e, "beta")
        assert getTags(e) == ["alpha", "gamma"]


class TestCollectionOperations:

    def test_get_collections_parses_values(self) -> None:
        e = Entry("article", "x", {
            COLLECTIONS_FIELD: "collection-a, collection-b"
        })
        assert getCollections(e) == ["collection-a", "collection-b"]

    def test_set_collections_canonicalizes(self) -> None:
        e = Entry("article", "x", {})
        setCollections(e, ["z", "a"])
        assert e.fields[COLLECTIONS_FIELD] == "a, z"

    def test_set_collections_empty_clears(self) -> None:
        e = Entry("article", "x", {
            COLLECTIONS_FIELD: "x"
        })
        setCollections(e, [])
        assert COLLECTIONS_FIELD not in e.fields

    def test_add_collection(self) -> None:
        e = Entry("article", "x", {})
        addCollection(e, "col1")
        addCollection(e, "col2")
        assert getCollections(e) == ["col1", "col2"]

    def test_remove_collection(self) -> None:
        e = Entry("article", "x", {
            COLLECTIONS_FIELD: "c1, c2"
        })
        removeCollection(e, "c1")
        assert getCollections(e) == ["c2"]

    def test_tags_and_collections_are_independent(self) -> None:
        e = Entry("article", "x", {})
        addTag(e, "shared-name")
        assert getCollections(e) == []
        assert COLLECTIONS_FIELD not in e.fields


class TestGroupBy:

    def test_group_by_tag(self) -> None:
        lib = Library(
            [
                Entry("article", "a", {
                    TAGS_FIELD: "foo, bar"
                }),
                Entry("article", "b", {
                    TAGS_FIELD: "bar"
                }),
                Entry("article", "c", {
                    TAGS_FIELD: "baz"
                }),
            ]
        )
        groups = groupByTag(lib)
        assert set(groups.keys()) == {"foo", "bar", "baz"}
        assert groups["bar"] == [lib.entries[0], lib.entries[1]]

    def test_group_by_collection(self) -> None:
        lib = Library(
            [
                Entry("article", "a", {
                    COLLECTIONS_FIELD: "thesis"
                }),
                Entry("article", "b", {
                    COLLECTIONS_FIELD: "thesis"
                }),
                Entry("article", "c", {}),
            ]
        )
        collections = groupByCollection(lib)
        assert collections == {
            "thesis": [lib.entries[0], lib.entries[1]]
        }

    def test_entry_with_no_tags_absent_from_groups(self) -> None:
        lib = Library([Entry("article", "a", {}), Entry("article", "b", {
            TAGS_FIELD: "x"
        })])
        groups = groupByTag(lib)
        assert "x" in groups
        assert len(groups.get("", [])) == 0
