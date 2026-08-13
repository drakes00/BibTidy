"""Field normalisation shared by key generation and duplicate detection.

Two entries describing the same work rarely spell their fields the same way: one
carries a bare DOI and the other the `https://doi.org/` URL, one cites `arXiv:1810.04805v2`
and the other `1810.04805`, one title keeps a subtitle the other drops. Everything that
turns a raw field value into something comparable lives here, so `keygen` and `dedup`
agree on what "the same author" or "the same title" means.
"""
from __future__ import annotations

import re

from .model import Entry

_LATEX_COMMAND = re.compile(r"\\[a-zA-Z]+|\\.")  # \'e, \textbf, ...
_NON_ALNUM = re.compile(r"[^0-9A-Za-z]+")
_WORD = re.compile(r"[0-9a-z]+")
_BRACES = re.compile(r"[{}]+")
_DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?", re.IGNORECASE)
_ARXIV_PREFIX = re.compile(r"^arxiv:\s*", re.IGNORECASE)

# A title must keep at least this many tokens before containment is allowed to
# call it a match, and the two titles' lengths must stay within this ratio.
# Without both guards "Deep Learning" is contained in every deep-learning paper.
MIN_CONTAINMENT_TOKENS = 5
MIN_LENGTH_RATIO = 0.5

TITLE_THRESHOLD = 0.80


def cleanText(text: str) -> str:
    """Strip LaTeX commands and every non-alphanumeric character from ``text``."""
    return _NON_ALNUM.sub("", _LATEX_COMMAND.sub("", text))


def firstAuthorSurname(entry: Entry) -> str:
    """The cleaned surname of the entry's first author, falling back to ``editor``.

    Handles both BibTeX name orders: ``Doe, Jane`` and ``Jane Doe``.
    Returns ``""`` when the entry names nobody.
    """
    raw = entry.get("author") or entry.get("editor") or ""
    if not raw:
        return ""
    first = raw.split(" and ")[0].strip()
    if "," in first:
        last = first.split(",", 1)[0]
    else:
        tokens = first.split()
        last = tokens[-1] if tokens else ""
    return cleanText(last)


def firstAuthorForename(entry: Entry) -> str:
    """The entry's first author's first forename, cleaned and lowercased, or ``""``.

    Kept whole rather than reduced to an initial, because ``John`` and ``Jane``
    share an initial and are not the same person. :func:`forenamesAgree` decides
    what comparing two of these means.
    """
    raw = entry.get("author") or entry.get("editor") or ""
    if not raw:
        return ""
    first = raw.split(" and ")[0].strip()
    if "," in first:
        forenames = first.split(",", 1)[1]
    else:
        tokens = first.split()
        forenames = " ".join(tokens[:-1])
    return cleanText(forenames.split()[0] if forenames.split() else "").lower()


def forenamesAgree(left: str, right: str) -> bool:
    """Whether two forenames could belong to the same person.

    An absent forename agrees with anything, since the entry simply does not say.
    A single letter is an initial and is compared only against the other's first
    letter, so ``J.`` matches ``John``. Two spelled-out forenames are compared in
    full, so ``John`` does not match ``Jane``.
    """
    if not left or not right:
        return True
    if len(left) == 1 or len(right) == 1:
        return left[0] == right[0]
    return left == right


def entryYear(entry: Entry) -> str:
    """The four-digit year from ``year`` or ``date``, or ``""`` if neither has one."""
    for source in (entry.get("year"), entry.get("date")):
        match = re.search(r"\d{4}", source or "")
        if match:
            return match.group(0)
    return ""


def normalizedDoi(entry: Entry) -> str:
    """The entry's DOI without any resolver prefix, lowercased.

    DOIs are case-insensitive by specification, and the same DOI is written
    variously as ``10.1145/3292500``, ``doi:10.1145/3292500`` and
    ``https://doi.org/10.1145/3292500``. All three normalise to the first form.
    """
    raw = (entry.get("doi") or "").strip()
    return _DOI_PREFIX.sub("", raw).strip().lower()


def normalizedArxiv(entry: Entry) -> str:
    """The entry's arXiv identifier with the version suffix removed, or ``""``.

    Read from ``eprint`` when present, otherwise from ``url`` or ``note``, where
    preprints imported from the web often hide it. ``arXiv:1810.04805v2`` and
    ``1810.04805`` both normalise to ``1810.04805``, since a paper's v1 and v2 are
    the same work.
    """
    eprint = (entry.get("eprint") or "").strip()
    if eprint:
        # An `eprint` field belongs to whichever archive `archiveprefix` names;
        # only arXiv ids are understood here.
        prefix = (entry.get("archiveprefix") or entry.get("eprinttype") or "arxiv").lower()
        if prefix.strip() != "arxiv":
            return ""
        match = _ARXIV_ID.fullmatch(_ARXIV_PREFIX.sub("", eprint).strip())
        return match.group(1).lower() if match else ""

    for field in ("url", "note"):
        text = entry.get(field) or ""
        if "arxiv" in text.lower():
            match = _ARXIV_ID.search(text)
            if match:
                return match.group(1).lower()
    return ""


def normalizedIsbn(entry: Entry) -> str:
    """The entry's ISBN with hyphens and spaces removed, lowercased.

    ISBN-10 and ISBN-13 for the same book remain different strings; matching
    across the two is out of scope.
    """
    return _NON_ALNUM.sub("", (entry.get("isbn") or "")).lower()


def normalizedPmid(entry: Entry) -> str:
    """The entry's PubMed identifier, digits only.

    PMIDs are plain numbers, so a field written ``PMID: 12345678`` yields the same
    value as one written ``12345678``.
    """
    return "".join(char for char in (entry.get("pmid") or "") if char.isdigit())


def titleTokens(entry: Entry) -> frozenset[str]:
    """The entry's title as a set of lowercase word tokens.

    LaTeX commands are stripped first, then the braces around them, so
    ``Ma{\\v{r}}{\\'\\i}k`` contributes the single token ``mark`` rather than the
    fragments a brace-preserving split would leave behind. Punctuation is dropped,
    which is what makes ``Deep learning.`` and ``Deep Learning`` compare equal.
    """
    text = _LATEX_COMMAND.sub("", (entry.get("title") or ""))
    return frozenset(_WORD.findall(_BRACES.sub("", text).lower()))


def titleSimilarity(left: frozenset[str], right: frozenset[str]) -> float:
    """Score two token sets between 0.0 and 1.0.

    The base measure is Jaccard overlap. Where one title is wholly contained in
    the other — a copy that kept the subtitle against one that dropped it —
    containment is used instead, but only once the shorter title is long enough
    and the two lengths are close enough for the containment to mean anything.

    Returns 0.0 when either side has no tokens.
    """
    if not left or not right:
        return 0.0

    shared = len(left & right)
    jaccard = shared / len(left | right)

    shorter, longer = sorted((len(left), len(right)))
    if shorter >= MIN_CONTAINMENT_TOKENS and shorter / longer >= MIN_LENGTH_RATIO:
        return max(jaccard, shared / shorter)
    return jaccard


def titlesMatch(left: frozenset[str], right: frozenset[str], threshold: float = TITLE_THRESHOLD) -> bool:
    """Whether two titles are alike enough to be worth reporting.

    This is the reporting threshold, not a verdict. Titles can clear it and still
    describe different works — ``The Art of Computer Programming, Volume 1`` and
    ``Volume 2`` share every token but the number — which is why a title alone
    never produces a duplicate. See :func:`titlesIdentical`.
    """
    return titleSimilarity(left, right) >= threshold


def titlesIdentical(left: frozenset[str], right: frozenset[str]) -> bool:
    """Whether two titles are word for word the same.

    The bar a title has to clear before duplicate detection will merge two entries
    on the strength of it. Case, punctuation and word order are already normalised
    away by :func:`titleTokens`, so this still treats ``Deep learning.`` and
    ``Deep Learning`` as the same title — but a dropped subtitle, an abbreviated
    venue or a differing volume number all fail it.

    Two entries with no title at all are not identical; they are simply unknown.
    """
    return bool(left) and left == right
