"""Duplicate detection and resolution.

Detection answers "which entries describe the same work"; resolution answers "what
does the surviving entry look like". They are separate on purpose: the CLI resolves
field conflicts by prompting, the GUI will resolve them with its own widgets, and
neither needs to reimplement the matching rules to do it.

Detection runs an ordered cascade of explicit rules over candidate pairs. The first
rule that fires decides the pair and names itself as the reason, so every finding
can be explained by pointing at one rule rather than at a score:

===  ===========================================================  =========  ===================
 #   condition                                                    verdict    reason
===  ===========================================================  =========  ===================
 1   same normalised DOI                                          duplicate  ``doi``
 2   same arXiv id, version stripped                              duplicate  ``arxiv``
 3   same ISBN, or same PMID                                      duplicate  ``isbn``/``pmid``
 4   titles match, one side is a preprint, the other published    variant    ``preprint``
 5   titles match, same first author, years within one            *see below* ``title+author+year``
 6   titles match, same first author                              review     ``title+author``
 7   titles match, nothing else agrees                            review     ``title``
 --  none of the above                                            distinct, not reported
===  ===========================================================  =========  ===================

**A title alone never merges two entries unless it is word for word the same.**
Rule 5 yields ``duplicate`` only when the two titles are identical, and ``review``
otherwise. Titles that merely score highly describe different works often enough —
two Arm reference manuals for different processors share every word but the model
number — that the near-miss is worth a look rather than a merge. Rules 1 to 3 are
unaffected: a shared identifier is evidence in its own right, whatever the titles say.

Rule 4 sits above rule 5 deliberately. A preprint and the paper it became usually
share a title and an author and sit a year apart, so without it rule 5 would call
them duplicates and merging would throw one away.
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import Entry, Library
from .normalize import (
    TITLE_THRESHOLD,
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
from .tags import COLLECTIONS_FIELD, TAGS_FIELD

DUPLICATE = "duplicate"
VARIANT = "variant"
REVIEW = "review"

#: Pseudo-field naming the entry type, so a disagreement about ``@article`` versus
#: ``@inproceedings`` is resolved through the same path as any other conflict.
TYPE_FIELD = "@type"

# Label fields hold comma-separated lists, so two entries carrying different tags
# are not in conflict — the merged entry carries both sets.
_LABEL_FIELDS = (TAGS_FIELD, COLLECTIONS_FIELD)

_VERDICT_ORDER = (DUPLICATE, VARIANT, REVIEW)
_REASON_ORDER = (
    "doi",
    "arxiv",
    "isbn",
    "pmid",
    "preprint",
    "title+author+year",
    "title+author",
    "title",
)


@dataclass(frozen=True)
class Cluster:
    """A group of entries that the rules say describe the same work.

    Attributes:
        verdict: ``DUPLICATE``, ``VARIANT`` or ``REVIEW``.
        reason: The rule that produced the verdict, e.g. ``"doi"`` or
            ``"title+author+year"``. When several rules fired inside one cluster,
            this is the earliest of them in the cascade.
        keys: The citation keys of the entries, in the order they appear in the
            library.
        similarity: The title score behind ``reason``, or ``None`` when the rule
            that fired did not look at titles.
    """

    verdict: str
    reason: str
    keys: tuple[str, ...]
    similarity: float | None = None


@dataclass(frozen=True)
class FieldConflict:
    """One field on which the entries of a cluster disagree.

    Attributes:
        field: The field name, or :data:`TYPE_FIELD` for the entry type.
        values: Each distinct value paired with the key of an entry holding it,
            the base entry's value first.
    """

    field: str
    values: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class MergePlan:
    """What collapsing a cluster would do, computed without touching the library.

    Attributes:
        baseKey: The key of the entry that survives, which is the one appearing
            first in the file. Its citation key is the one most likely already
            cited elsewhere, so it is the one kept.
        absorbed: The keys of the entries that would disappear.
        gained: Field values the base entry does not currently carry and that
            nothing in the cluster disputes, including the union of the tag and
            collection labels.
        conflicts: Fields carrying more than one distinct value across the
            cluster. Each needs an answer before :func:`applyMerge` will run.
    """

    baseKey: str
    absorbed: tuple[str, ...]
    gained: dict[str, str]
    conflicts: tuple[FieldConflict, ...]


@dataclass(frozen=True)
class _Signature:
    """Every normalised value a rule might compare, computed once per entry."""

    doi: str
    arxiv: str
    isbn: str
    pmid: str
    surname: str
    forename: str
    year: str
    title: frozenset[str]


def _signature(entry: Entry) -> _Signature:
    return _Signature(
        doi=normalizedDoi(entry),
        arxiv=normalizedArxiv(entry),
        isbn=normalizedIsbn(entry),
        pmid=normalizedPmid(entry),
        surname=firstAuthorSurname(entry).lower(),
        forename=firstAuthorForename(entry),
        year=entryYear(entry),
        title=titleTokens(entry),
    )


def _sameAuthor(left: _Signature, right: _Signature) -> bool:
    """Whether both entries name the same first author.

    Surnames must be present and equal. Forenames only ever rule the pair out:
    ``Smith, John`` and ``Smith, Jane`` are different people, while ``Smith, John``
    and a bare ``Smith`` are treated as compatible, since the second entry simply
    does not say.
    """
    if not left.surname or left.surname != right.surname:
        return False
    return forenamesAgree(left.forename, right.forename)


def _yearsClose(left: _Signature, right: _Signature) -> bool:
    """Whether both entries give a year and the two are at most one apart."""
    if not left.year or not right.year:
        return False
    return abs(int(left.year) - int(right.year)) <= 1


def _isPreprintPair(left: _Signature, right: _Signature) -> bool:
    """Whether one side is an arXiv preprint and the other the published paper."""
    return (bool(left.arxiv) and not left.doi and
            bool(right.doi)) or (bool(right.arxiv) and not right.doi and bool(left.doi))


def _classify(  # pylint: disable=too-many-return-statements
    left: _Signature, right: _Signature, threshold: float
) -> tuple[str, str, float | None] | None:
    """Run the cascade over one pair.

    One ``return`` per rule, in the order the rules are documented: folding them
    together would hide which rule wins when several could fire.

    Returns ``(verdict, reason, similarity)`` for the first rule that fires, or
    ``None`` when the pair is distinct.
    """
    if left.doi and left.doi == right.doi:
        return (DUPLICATE, "doi", None)
    if left.arxiv and left.arxiv == right.arxiv:
        return (DUPLICATE, "arxiv", None)
    if left.isbn and left.isbn == right.isbn:
        return (DUPLICATE, "isbn", None)
    if left.pmid and left.pmid == right.pmid:
        return (DUPLICATE, "pmid", None)

    if not titlesMatch(left.title, right.title, threshold):
        return None
    score = titleSimilarity(left.title, right.title)

    if _isPreprintPair(left, right):
        return (VARIANT, "preprint", score)
    if _sameAuthor(left, right):
        if _yearsClose(left, right):
            # The strongest a title can argue, and still only a duplicate when the
            # two titles are word for word the same.
            identical = titlesIdentical(left.title, right.title)
            return (DUPLICATE if identical else REVIEW, "title+author+year", score)
        return (REVIEW, "title+author", score)
    return (REVIEW, "title", score)


def _identifiers(sig: _Signature) -> list[tuple[str, str]]:
    """The identifier blocking keys an entry carries."""
    return [
        (name, value) for name, value in (
            ("doi", sig.doi),
            ("arxiv", sig.arxiv),
            ("isbn", sig.isbn),
            ("pmid", sig.pmid),
        ) if value
    ]


def _titlePrefix(sig: _Signature, frequency: dict[str, int], threshold: float) -> list[tuple[str, str]]:
    """The rarest title tokens an entry must be probed with.

    Both similarity measures divide the shared tokens by at least the size of the
    shorter title, so a matching pair shares at least ``threshold`` of the shorter
    title's tokens. At most the rest can be missing from the other title, and
    looking at one more token than that guarantees a hit. Rarest first, so common
    words rarely become a probe.

    The shared count is floored before subtracting, never the gap itself: rounding
    the gap down loses pairs. Computing it as ``int((1 - threshold) * count) + 1``
    makes ten tokens at a threshold of 0.8 probe two rather than three, because
    ``1.0 - 0.8`` is ``0.19999999999999996`` — and two ten-token titles sharing
    exactly eight tokens then go undetected whenever their rarest tokens differ.
    Erring high only costs a little time.
    """
    count = len(sig.title)
    if not count:
        return []
    size = min(count, count - int(threshold * count) + 1)
    rarest = sorted(sig.title, key=lambda token: (frequency.get(token, 0), token))
    return [("title", token) for token in rarest[:size]]


def _candidatePairs(signatures: list[_Signature], threshold: float) -> list[tuple[int, int]]:
    """Index positions of every pair worth running the cascade over.

    Restricting the comparisons keeps the cost near linear on real libraries
    instead of quadratic. It changes how long detection takes, never what it
    finds: a pair sharing no blocking key cannot satisfy any rule.
    """
    buckets: dict[tuple[str, str], list[int]] = {}
    for index, sig in enumerate(signatures):
        keys = _identifiers(sig) + [("title", token) for token in sig.title]
        for key in keys:
            buckets.setdefault(key, []).append(index)

    frequency = {
        key[1]: len(rows)
        for key, rows in buckets.items()
        if key[0] == "title"
    }

    pairs: set[tuple[int, int]] = set()
    for index, sig in enumerate(signatures):
        for key in _identifiers(sig) + _titlePrefix(sig, frequency, threshold):
            for other in buckets.get(key, ()):
                if other != index:
                    pairs.add((min(index, other), max(index, other)))
    return sorted(pairs)


def _connected(pairs: list[tuple[int, int]]) -> list[list[int]]:
    """Group pairs into connected components, each sorted by index."""
    parent: dict[int, int] = {}

    def find(node: int) -> int:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for left, right in pairs:
        rootLeft, rootRight = find(left), find(right)
        if rootLeft != rootRight:
            parent[max(rootLeft, rootRight)] = min(rootLeft, rootRight)

    groups: dict[int, list[int]] = {}
    for node in parent:
        groups.setdefault(find(node), []).append(node)
    return [sorted(members) for members in groups.values()]


def _gradePairs(
    signatures: list[_Signature], threshold: float
) -> tuple[dict[str, list[tuple[int, int]]], dict[tuple[int, int], tuple[str, float | None]]]:
    """Classify every candidate pair.

    Returns the pairs grouped by verdict, and the rule and score behind each one.
    """
    graded: dict[str, list[tuple[int, int]]] = {}
    reasons: dict[tuple[int, int], tuple[str, float | None]] = {}
    for left, right in _candidatePairs(signatures, threshold):
        outcome = _classify(signatures[left], signatures[right], threshold)
        if outcome is None:
            continue
        verdict, reason, score = outcome
        graded.setdefault(verdict, []).append((left, right))
        reasons[(left, right)] = (reason, score)
    return graded, reasons


def _buildCluster(
    verdict: str,
    members: list[int],
    pairs: list[tuple[int, int]],
    reasons: dict[tuple[int, int], tuple[str, float | None]],
    entries: list[Entry],
) -> Cluster:
    """Name a group of connected entries after the strongest rule that joined them."""
    inside = [reasons[pair] for pair in pairs if pair[0] in members and pair[1] in members]
    reason, score = min(inside, key=lambda item: (_REASON_ORDER.index(item[0]), item[1] or 0.0))
    return Cluster(verdict, reason, tuple(entries[index].key for index in members), score)


def findDuplicates(library: Library, *, threshold: float = TITLE_THRESHOLD) -> list[Cluster]:
    """Find groups of entries describing the same work.

    Pairs are classified by the rule cascade documented at the top of this module,
    then joined into clusters — but only with pairs carrying the same verdict, so a
    weak title-only match never pulls an entry into a cluster of strong matches. One
    entry can therefore appear in a ``duplicate`` cluster and a ``review`` cluster at
    once, which is the honest answer when that is what the evidence says.

    Args:
        library: The library to search.
        threshold: The title similarity a pair needs before any title-based rule
            applies. Higher demands more nearly identical titles.

    Returns:
        Clusters ordered ``duplicate``, then ``variant``, then ``review``, and by
        first citation key within each verdict.
    """
    entries = list(library)
    signatures = [_signature(entry) for entry in entries]
    graded, reasons = _gradePairs(signatures, threshold)

    clusters = [
        _buildCluster(verdict, members, graded[verdict], reasons, entries)
        for verdict in _VERDICT_ORDER
        for members in _connected(graded.get(verdict, []))
    ]
    return sorted(clusters, key=lambda c: (_VERDICT_ORDER.index(c.verdict), c.keys))


def _entriesFor(library: Library, keys: tuple[str, ...]) -> list[Entry]:
    """The entries a cluster names, in library order.

    Matches key by key rather than through :meth:`Library.get`, so a library that
    still holds two entries under one citation key resolves to two distinct
    entries rather than the same one twice.
    """
    wanted = list(keys)
    found: list[Entry] = []
    for entry in library:
        if entry.key in wanted:
            wanted.remove(entry.key)
            found.append(entry)
    if wanted:
        raise KeyError(wanted[0])
    return found


def _labelUnion(entries: list[Entry], field: str) -> str:
    """Every label on any entry of the cluster, canonicalised as one field value."""
    labels: set[str] = set()
    for entry in entries:
        labels |= {part.strip()
                   for part in (entry.get(field) or "").split(",")
                   if part.strip()}
    return ", ".join(sorted(labels))


def _conflict(field: str, holders: dict[str, str], baseKey: str) -> FieldConflict:
    """Order a field's distinct values, the base entry's first."""
    return FieldConflict(
        field,
        tuple((key, value) for value, key in sorted(holders.items(), key=lambda item: item[1] != baseKey)),
    )


def _typeHolders(entries: list[Entry]) -> dict[str, str]:
    """Each distinct entry type in the cluster, mapped to the first key using it."""
    holders: dict[str, str] = {}
    for entry in entries:
        holders.setdefault(entry.entryType, entry.key)
    return holders


def _fieldHolders(entries: list[Entry], name: str) -> dict[str, str]:
    """Each distinct value of ``name``, mapped to the first key carrying it."""
    holders: dict[str, str] = {}
    for entry in entries:
        value = entry.get(name)
        if value is not None:
            holders.setdefault(value, entry.key)
    return holders


def planMerge(library: Library, cluster: Cluster) -> MergePlan:
    """Work out what collapsing ``cluster`` would do, without changing anything.

    The entry appearing first in the file is the base: its citation key survives,
    since that is the key most likely already cited in a document. Every field only
    one entry carries is added to it. Fields carrying two different values are
    reported as conflicts for the caller to answer.

    Args:
        library: The library holding the cluster's entries.
        cluster: The cluster to collapse.

    Returns:
        A :class:`MergePlan`. Feed it to :func:`applyMerge` with one choice per
        conflict.

    Raises:
        KeyError: If the library has no entry for one of the cluster's keys.
    """
    entries = _entriesFor(library, cluster.keys)
    base = entries[0]

    gained: dict[str, str] = {}
    conflicts: list[FieldConflict] = []

    types = _typeHolders(entries)
    if len(types) > 1:
        conflicts.append(_conflict(TYPE_FIELD, types, base.key))

    for field in _LABEL_FIELDS:
        union = _labelUnion(entries, field)
        if union and union != base.get(field):
            gained[field] = union

    names = {name
             for entry in entries
             for name in entry.fields
             if name not in _LABEL_FIELDS}
    for name in sorted(names):
        holders = _fieldHolders(entries, name)
        if len(holders) > 1:
            conflicts.append(_conflict(name, holders, base.key))
        elif base.get(name) is None:
            gained[name] = next(iter(holders))

    return MergePlan(
        baseKey=base.key,
        absorbed=tuple(entry.key for entry in entries[1:]),
        gained=gained,
        conflicts=tuple(conflicts),
    )


def applyMerge(library: Library, plan: MergePlan, choices: dict[str, str]) -> None:
    """Collapse a planned cluster into its base entry, in place.

    The base entry gains everything in ``plan.gained`` plus the chosen value for
    each conflict, and the absorbed entries are removed from the library.

    Args:
        library: The library to modify.
        plan: The plan from :func:`planMerge`.
        choices: One value per conflict, keyed by field name. Supplying a value
            that no entry carried is allowed; the caller is trusted.

    Raises:
        KeyError: If ``choices`` is missing an answer for one of the plan's
            conflicts, or if the library no longer holds one of the plan's
            entries. Nothing is changed when this happens.
    """
    entries = _entriesFor(library, (plan.baseKey, *plan.absorbed))
    resolved = {
        conflict.field: choices[conflict.field]
        for conflict in plan.conflicts
    }

    base = entries[0]
    for name, value in plan.gained.items():
        base.set(name, value)
    for name, value in resolved.items():
        if name == TYPE_FIELD:
            base.entryType = value.lower()
        else:
            base.set(name, value)

    absorbed = {id(entry)
                for entry in entries[1:]}
    library.entries = [entry for entry in library.entries if id(entry) not in absorbed]
