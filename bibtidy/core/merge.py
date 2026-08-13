"""Merge libraries; report key collisions and the duplicates the merge created."""
from __future__ import annotations

from dataclasses import dataclass, field

from .dedup import Cluster, findDuplicates
from .model import Library


@dataclass
class MergeResult:
    """The outcome of merging one or more libraries.

    Attributes:
        library: The concatenated library (entries kept as-is from each input).
        keyCollisions: Citation keys that appeared in more than one input library,
            in first-seen order.
        likelyDuplicates: Groups of entries describing the same work, as found by
            :func:`bibtidy.core.dedup.findDuplicates` over the merged library.
            Merging is what usually creates them, since the same paper often sits
            in two of the files being combined.
    """

    library: Library
    keyCollisions: list[str] = field(default_factory=list)
    likelyDuplicates: list[Cluster] = field(default_factory=list)


def merge(libraries: list[Library]) -> MergeResult:
    """Concatenate ``libraries`` into a single :class:`MergeResult`.

    Entries are added to the result library in input order, with all fields
    preserved. Nothing is de-duplicated here: citation key collisions and
    duplicate clusters are reported so the caller can decide, which for the CLI
    means `bibtidy dedup` on the merged file.

    Args:
        libraries: The libraries to merge.

    Returns:
        A :class:`MergeResult` with the concatenated library and both reports.
    """
    merged = Library()
    for lib in libraries:
        for entry in lib:
            merged.add(entry)
    return MergeResult(merged, merged.duplicateKeys(), findDuplicates(merged))
