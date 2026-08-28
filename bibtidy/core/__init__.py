"""bibtidy core: data model, parser, canonical writer and validation.

This subpackage has no CLI or GUI dependencies; it is the reusable library that
the (future) CLI and GUI layers wrap.
"""

from __future__ import annotations

from .dedup import (
    DUPLICATE,
    REVIEW,
    VARIANT,
    Cluster,
    FieldConflict,
    MergePlan,
    applyMerge,
    findDuplicates,
    planMerge,
)
from .editing import (
    INTERNAL_FIELDS,
    SUGGESTED_FIELDS,
    addEntry,
    editableFields,
    isInternalField,
    keyProblem,
    removeEntry,
    removeField,
    setField,
    uniqueKey,
)
from .entry_types import REQUIRED_FIELDS, isKnownType
from .keygen import assignKeys, baseKey
from .merge import MergeResult, merge
from .model import Entry, Library
from .parser import parseFile, parseString, unsupportedBlocks
from .render import renderText
from .search import matches, parseQuery, search
from .sorting import sortLibrary, sortedEntries
from .tags import (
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
from .validation import ValidationIssue, validate, validateEntry
from .writer import FIELD_PRIORITY, toString, writeFile

__all__ = [
    "Entry",
    "Library",
    "parseString",
    "parseFile",
    "toString",
    "writeFile",
    "renderText",
    "validate",
    "validateEntry",
    "ValidationIssue",
    "baseKey",
    "assignKeys",
    "sortedEntries",
    "sortLibrary",
    "parseQuery",
    "matches",
    "search",
    "TAGS_FIELD",
    "COLLECTIONS_FIELD",
    "getTags",
    "setTags",
    "addTag",
    "removeTag",
    "getCollections",
    "setCollections",
    "addCollection",
    "removeCollection",
    "groupByTag",
    "groupByCollection",
    "merge",
    "MergeResult",
    "findDuplicates",
    "planMerge",
    "applyMerge",
    "Cluster",
    "FieldConflict",
    "MergePlan",
    "INTERNAL_FIELDS",
    "SUGGESTED_FIELDS",
    "isInternalField",
    "editableFields",
    "setField",
    "removeField",
    "addEntry",
    "removeEntry",
    "uniqueKey",
    "keyProblem",
    "REQUIRED_FIELDS",
    "isKnownType",
    "FIELD_PRIORITY",
    "unsupportedBlocks",
    "DUPLICATE",
    "VARIANT",
    "REVIEW",
]
