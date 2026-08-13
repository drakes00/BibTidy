# bibtidy

A single, open-source, offline-first BibTeX manager: parser, canonical writer,
validation, and library operations in one Python package, built to replace JabRef.

> **The `.bib` file is the only source of truth.** No sidecar database, no external
> config — bibtidy-specific metadata lives as custom fields directly inside entries,
> so the file stays fully portable and diffable in git.

See [`FEATURES.md`](FEATURES.md) for the full specification and roadmap.

## Status

**M3 — Dedup.** On top of the M0 core (parse, data model, canonical idempotent write,
BibLaTeX-style required-field validation), the M1 library operations (key generation,
sorting, metadata search, tags & collections, merge) and the M2 CLI, bibtidy now finds
and merges duplicate entries.

The GUI (M4) is not implemented yet.

## Command line

```sh
bibtidy validate refs.bib          # exits 1 if any entry is missing required fields
bibtidy fmt -i refs.bib            # rewrite in canonical form
bibtidy fmt --check refs.bib       # exits 1 if it is not already canonical
bibtidy sort --by year refs.bib    # write in an explicit order
bibtidy search 'author:smith year:2020 tag:reading-list' refs.bib
bibtidy merge a.bib b.bib -o all.bib
bibtidy keygen -i refs.bib         # assign [auth][year] keys
bibtidy dedup refs.bib             # exits 1 if any duplicates are found
bibtidy dedup --apply -i refs.bib  # collapse them, asking about each clash
```

## Deduplication

```sh
$ bibtidy dedup refs.bib
duplicate (doi):                    Vaswani2017, Vaswani2017a
duplicate (arxiv):                  Goodfellow2014, Goodfellow2014a
variant (preprint 1.00):            Devlin2018, Devlin2019
review (title+author+year 0.86):    Knuth1968, Knuth1969
review (title 1.00):                Smith2019, Jones2021
```

Each line carries three things: the **verdict** says how sure bibtidy is, the
**reason** names the rule that fired, and the **score** says how exact the titles
were. Only `duplicate` is ever merged.

| Verdict | Meaning | `--apply` |
|---|---|---|
| `duplicate` | The same work, twice. | merged |
| `variant` | A preprint and the paper it became. Related, but two records you may want to keep. | left alone |
| `review` | Alike enough to show you, not alike enough to act on. | left alone |

### Step 1 — normalise the fields

Entries describing the same work rarely spell their fields the same way, so every
field is reduced to a comparable form before anything is compared:

| Field | Written as | Compared as |
|---|---|---|
| `doi` | `https://doi.org/10.1145/3292500`, `doi:10.1145/3292500`, `10.1145/3292500` | `10.1145/3292500` |
| `eprint` | `arXiv:1810.04805v2`, `1810.04805` | `1810.04805` |
| `isbn` | `978-0-262-03384-8`, `9780262033848` | `9780262033848` |
| `author` | `Doe, Jane`, `Jane Doe` | surname `Doe`, forename `jane` |
| `year` | `2020`, `date = {2020-05-04}` | `2020` |
| `title` | `Ma{\v{r}}{\'\i}k and Deep Learning.` | tokens `{mark, and, deep, learning}` |

DOIs are lowercased because the specification says they are case-insensitive, and the
arXiv version suffix is dropped because a paper's `v1` and `v2` are the same work.

### Step 2 — apply the rules, first match wins

```
1  same DOI                                        -> duplicate  (doi)
2  same arXiv id                                   -> duplicate  (arxiv)
3  same ISBN, or same PMID                         -> duplicate  (isbn / pmid)
   ...otherwise, only if the titles are alike:
4  one side a preprint, the other published        -> variant    (preprint)
5  same first author, years within one, and
     titles word for word the same                 -> duplicate  (title+author+year)
     titles merely alike                           -> review     (title+author+year)
6  same first author, distant years                -> review     (title+author)
7  nothing else agrees                             -> review     (title)
-  none of the above                               -> not reported
```

Rules 1–3 stand on their own: a shared identifier is evidence whatever the titles say.
Rule 4 sits above rule 5 deliberately — a preprint and its published version usually
share a title and an author and sit a year apart, so without it rule 5 would merge one
into the other.

Two authors count as the same when the surnames match and the forenames do not
contradict: `Smith, J.` matches `Smith, John`, a bare `Smith` matches either, but
`Smith, John` and `Smith, Jane` are different people.

### Step 3 — how titles are compared

A title becomes a set of lowercase words, with LaTeX commands and punctuation stripped.
Two sets are scored as the larger of their overlap and their containment:

```
jaccard      = shared / total distinct
containment  = shared / smaller title      only when the smaller title has >= 5
                                           tokens and is at least half the larger

score = max(jaccard, containment)          alike enough to report at >= 0.80
```

Containment exists so a copy that drops its subtitle still matches the one that keeps
it. Its two guards exist so that a short title sitting inside a long one does not:

| Titles | jaccard | containment | score | Outcome |
|---|---|---|---|---|
| *Attention Is All You Need* / *Attention is all you need.* | 1.00 | 1.00 | **1.00** | identical |
| *A Survey of Deep Learning* / *…: Methods and Applications* | 0.62 | 1.00 | **1.00** | alike |
| *…Programming, Volume 1* / *…Programming, Volume 2* | 0.75 | 0.86 | **0.86** | alike |
| *Arm Cortex-R52 Processor…* / *Arm Cortex-A76ae Core…* | 0.67 | 0.80 | **0.80** | alike |
| *Deep Learning* / *Deep Learning for Autonomous Driving…* | 0.25 | — | **0.25** | unrelated |

**A high score is not enough to merge.** Rule 5 grants `duplicate` only when the two
token sets are *equal* — case, punctuation and word order are already normalised away,
so *Deep learning.* and *Deep Learning* qualify, but a dropped subtitle, an abbreviated
venue or a differing volume number do not. The last three rows above all score well
above the threshold and are all different works:

```
Arm Cortex-R52 Processor Technical Reference Manual (version 1.0)
Arm Cortex-A76ae Core Technical Reference Manual (version 0.1)
  -> review, score 0.80.  Two different manuals; reported, never merged.
```

`--title-threshold` moves the 0.80 reporting bar. It does not affect what gets merged:
that still needs identical titles or a shared identifier.

### Step 4 — group the pairs

Matching pairs are joined into clusters, but only with pairs carrying the same verdict.
If `a` and `b` share a DOI while `b` and `c` merely share a title, you get a
`duplicate` cluster `{a, b}` and a separate `review` cluster `{b, c}` — the weak link
never drags `c` into the merge. One entry can appear in both.

### Merging

`--apply` collapses the `duplicate` clusters. A `variant` is a preprint and the paper
it became, and a `review` is a guess, so neither is ever merged for you:

```sh
$ bibtidy dedup --apply -i refs.bib

cluster 1/1  duplicate (doi): Alpha2020, Alpha2020a
  base: Alpha2020   also: Alpha2020a

  title:
    1) {A Study of Widget Reliability}  Alpha2020   [default]
    2) {A study of widget reliability.}  Alpha2020a
  > 1
```

The entry appearing first in the file is the base: its citation key survives, so a
`\cite{}` elsewhere keeps working. Fields only the other entries carry are merged in,
tags and collections are unioned, and each field the entries disagree about is asked
about separately — so you can take the year from one and the pages from another.

Prompting needs a terminal and a file argument. In a pipe, in CI, or under
`--no-interactive`, the base entry's value wins and every discarded value is reported:

```sh
$ cat refs.bib | bibtidy dedup --apply -
merged Alpha2020a -> Alpha2020
  title: kept {A Study of Widget Reliability}, discarded {A study of widget reliability.}
  gained url
```

Tags and collections are labels stored on the entries themselves, in the
`bibtidytags` and `bibtidycollections` fields. Both nouns take the same three
subcommands:

```sh
bibtidy tag add reading-list --key Smith2020 refs.bib
bibtidy tag add to-read --query 'author:smith year:2020' refs.bib
bibtidy tag rm to-read --all refs.bib
bibtidy tag list --entries refs.bib          # each label, with counts and keys

bibtidy collection add thesis --key Smith2020 refs.bib
```

Mutations require a selector — `--key` (repeatable), `--query`, or `--all`. Running
without one is a usage error rather than a silent library-wide rewrite, and a `--key`
that matches nothing fails loudly instead of doing nothing.

Every command reads a file, or stdin when the path is omitted or `-`. Commands that
produce a library write BibTeX to stdout unless given `-i`/`--in-place` or
`-o`/`--output`, so nothing is ever overwritten by accident and everything pipes:

```sh
cat refs.bib | bibtidy sort --by year - | bibtidy keygen - > sorted.bib
```

Reports go to stdout for `validate`, `search` and `tag`/`collection list`, and to
stderr for `merge`, `keygen` and the `tag`/`collection` mutations so that stdout stays
pure BibTeX. `--json` gives machine-readable output.

Exit codes: `0` success, `1` findings (validation issues, no search matches,
`--check` would reformat), `2` usage error, `3` runtime error.

## Python API

```python
import bibtidy

library = bibtidy.parseFile("refs.bib")
for issue in bibtidy.validate(library):
    print(issue)
bibtidy.writeFile(library, "refs.bib")   # canonical, deterministic, idempotent
```

#### Library operations

```python
bibtidy.assignKeys(library)                  # Smith2020, Smith2020a, ...
bibtidy.sortLibrary(library, sortBy=("year",))   # standalone sort
bibtidy.search(library, 'author:smith year:2020 tag:reading-list')

bibtidy.addTag(entry, "reading-list")        # stored in the `bibtidytags` field
bibtidy.addCollection(entry, "thesis")       # stored in the `bibtidycollections` field
bibtidy.groupByTag(library)                  # {tag: [entry, ...]}

result = bibtidy.merge([libraryA, libraryB])
result.library, result.keyCollisions, result.likelyDuplicates
```

#### Deduplication

Detection, planning and application are three separate calls, so a front end can
resolve conflicts however suits it — the CLI prompts, the GUI will use its own
widgets, and neither reimplements the matching rules:

```python
for cluster in bibtidy.findDuplicates(library):
    cluster.verdict, cluster.reason, cluster.keys   # "duplicate", "doi", (...)

    if cluster.verdict == bibtidy.DUPLICATE:
        plan = bibtidy.planMerge(library, cluster)
        choices = {c.field: c.values[0][1] for c in plan.conflicts}   # keep the base's
        bibtidy.applyMerge(library, plan, choices)
```

`planMerge` reads the library without changing it: `plan.gained` is what the surviving
entry picks up, and `plan.conflicts` lists each disputed field with every distinct
value and the key it came from, the base entry's first.

Persisting a non-default order (the default write is always canonical key order):

```python
bibtidy.sortLibrary(library, sortBy=("year",))
bibtidy.writeFile(library, "refs.bib", order=library.entries)
```

## Development

```sh
poetry install
poetry run pytest        # tests + coverage
poetry run pylint bibtidy
poetry run ty check
```
