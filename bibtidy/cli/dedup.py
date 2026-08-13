"""The `bibtidy dedup` command: report duplicate entries, and optionally collapse them.

Reporting and applying use opposite streams, following the rule in :mod:`bibtidy.cli.io`
that stdout carries data. Without ``--apply`` the report *is* the data and goes to
stdout, like `validate` and `search`. With ``--apply`` the merged library is the data,
so every prompt and every note goes to stderr instead.
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from ..core.dedup import (
    DUPLICATE,
    TYPE_FIELD,
    Cluster,
    MergePlan,
    applyMerge,
    findDuplicates,
    planMerge,
)
from ..core.model import Library
from ..core.normalize import TITLE_THRESHOLD
from .io import (
    EXIT_FINDINGS,
    emitLibrary,
    loadLibrary,
    printJson,
    resolveSource,
    stdinIsTty,
    writeErr,
    writeOut,
)


def _describe(cluster: Cluster) -> str:
    """One report line: the verdict, the rule that fired, and the entries."""
    score = f" {cluster.similarity:.2f}" if cluster.similarity is not None else ""
    return f"{cluster.verdict} ({cluster.reason}{score}): {', '.join(cluster.keys)}"


def _clusterPayload(cluster: Cluster) -> dict[str, object]:
    """The JSON shape of a cluster."""
    return {
        "verdict": cluster.verdict,
        "reason": cluster.reason,
        "keys": list(cluster.keys),
        "similarity": cluster.similarity,
    }


def _defaultChoices(plan: MergePlan) -> dict[str, str]:
    """Resolve every conflict in favour of the base entry.

    Used whenever prompting is impossible or refused. The base entry's value is
    the first in each conflict's value list.
    """
    return {conflict.field: conflict.values[0][1] for conflict in plan.conflicts}


def _promptChoices(plan: MergePlan, position: str, cluster: Cluster) -> dict[str, str]:
    """Ask which value to keep for each conflicting field.

    Everything is written to stderr, since stdout is carrying the merged library.
    Raw writes rather than Rich, so that a value containing square brackets — a
    LaTeX optional argument, say — is not read as markup.
    """
    writeErr(f"\ncluster {position}  {_describe(cluster)}\n")
    writeErr(f"  base: {plan.baseKey}   also: {', '.join(plan.absorbed)}\n")

    choices: dict[str, str] = {}
    for conflict in plan.conflicts:
        label = "entry type" if conflict.field == TYPE_FIELD else conflict.field
        writeErr(f"\n  {label}:\n")
        for index, (key, value) in enumerate(conflict.values, start=1):
            marker = "   [default]" if index == 1 else ""
            writeErr(f"    {index}) {{{value}}}  {key}{marker}\n")

        picked = typer.prompt(
            "  >", default="1", err=True, show_default=False, prompt_suffix=" "
        )
        choices[conflict.field] = conflict.values[_pickIndex(picked, len(conflict.values))][1]

    writeErr("\n")
    return choices


def _pickIndex(answer: str, count: int) -> int:
    """Turn a typed answer into a zero-based index, falling back to the default.

    Anything that is not one of the offered numbers selects the base entry's
    value, so a stray keystroke never invents a value or aborts a long session.
    """
    try:
        number = int(answer.strip())
    except ValueError:
        return 0
    return number - 1 if 1 <= number <= count else 0


def _reportMerge(plan: MergePlan, choices: dict[str, str]) -> None:
    """Say what the merge kept and what it threw away, on stderr."""
    for key in plan.absorbed:
        writeErr(f"merged {key} -> {plan.baseKey}\n")
    for conflict in plan.conflicts:
        kept = choices[conflict.field]
        discarded = [value for _, value in conflict.values if value != kept]
        label = "entry type" if conflict.field == TYPE_FIELD else conflict.field
        dropped = ", ".join(f"{{{value}}}" for value in discarded)
        writeErr(f"  {label}: kept {{{kept}}}, discarded {dropped}\n")
    if plan.gained:
        writeErr(f"  gained {', '.join(sorted(plan.gained))}\n")


def _collapse(
    library: Library, clusters: list[Cluster], *, interactive: bool, report: bool
) -> dict[str, str]:
    """Merge every duplicate cluster, returning {absorbed key: surviving key}.

    ``variant`` and ``review`` clusters are never touched: a preprint is not its
    published paper, and a title-only match is not evidence enough to delete an
    entry.
    """
    duplicates = [cluster for cluster in clusters if cluster.verdict == DUPLICATE]
    renamed: dict[str, str] = {}

    for number, cluster in enumerate(duplicates, start=1):
        plan = planMerge(library, cluster)
        if interactive and plan.conflicts:
            choices = _promptChoices(plan, f"{number}/{len(duplicates)}", cluster)
        else:
            choices = _defaultChoices(plan)
        applyMerge(library, plan, choices)
        if report:
            _reportMerge(plan, choices)
        renamed.update({key: plan.baseKey for key in plan.absorbed})

    return renamed


def dedup(
    path: Annotated[
        Path | None, typer.Argument(help="The .bib file to read, or - for stdin.")
    ] = None,
    apply: Annotated[  # pylint: disable=redefined-builtin
        bool,
        typer.Option("--apply", help="Collapse each duplicate cluster into one entry."),
    ] = False,
    noInteractive: Annotated[
        bool,
        typer.Option(
            "--no-interactive",
            help="Never prompt; resolve every conflict in favour of the base entry.",
        ),
    ] = False,
    inPlace: Annotated[
        bool, typer.Option("--in-place", "-i", help="Rewrite the source file.")
    ] = False,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write to this file.")
    ] = None,
    asJson: Annotated[bool, typer.Option("--json", help="Emit the report as JSON.")] = False,
    titleThreshold: Annotated[
        float,
        typer.Option(
            "--title-threshold",
            min=0.0,
            max=1.0,
            help="How alike two titles must be before a title rule applies.",
        ),
    ] = TITLE_THRESHOLD,
) -> None:
    """Find entries describing the same work, and optionally merge them.

    Without ``--apply`` nothing is modified and the report goes to stdout, exiting
    1 when anything was found. With ``--apply`` the duplicates are collapsed and
    the merged library is written; conflicting fields are asked about one at a
    time when there is a terminal to ask on, and otherwise resolved in favour of
    the entry appearing first in the file. ``--json`` implies ``--no-interactive``.
    """
    source = resolveSource(path)
    if not apply and (inPlace or output is not None):
        raise typer.BadParameter("--in-place and --output only apply with --apply")

    library = loadLibrary(source)
    clusters = findDuplicates(library, threshold=titleThreshold)

    if not apply:
        if asJson:
            printJson([_clusterPayload(cluster) for cluster in clusters])
        else:
            for cluster in clusters:
                writeOut(f"{_describe(cluster)}\n")
        if clusters:
            raise typer.Exit(EXIT_FINDINGS)
        return

    # Prompting needs a terminal, and needs stdin free: `bibtidy dedup --apply -`
    # is already using it to carry the library. `--json` asks for machine output,
    # which rules out both the prompts and the running commentary, since both
    # would land on stderr next to the JSON.
    interactive = not noInteractive and not asJson and source is not None and stdinIsTty()
    renamed = _collapse(library, clusters, interactive=interactive, report=not asJson)

    remaining = findDuplicates(library, threshold=titleThreshold)
    if asJson:
        printJson(renamed, err=True)
    elif remaining:
        writeErr("\nnot merged:\n")
        for cluster in remaining:
            writeErr(f"  {_describe(cluster)}\n")

    emitLibrary(library, source=source, inPlace=inPlace, output=output)

    if remaining:
        raise typer.Exit(EXIT_FINDINGS)
