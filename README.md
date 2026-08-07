# bibtidy

A single, open-source, offline-first BibTeX manager: parser, canonical writer,
validation, and library operations in one Python package, built to replace JabRef.

> **The `.bib` file is the only source of truth.** No sidecar database, no external
> config — bibtidy-specific metadata lives as custom fields directly inside entries,
> so the file stays fully portable and diffable in git.

See [`FEATURES.md`](FEATURES.md) for the full specification and roadmap.

## Status

**M2 — CLI.** On top of the M0 core (parse, data model, canonical idempotent write,
BibLaTeX-style required-field validation) and the M1 library operations (key
generation, sorting, metadata search, tags & collections, merge), bibtidy now ships a
`bibtidy` command.

Dedup (M3) and the GUI (M4) are not implemented yet.

## Command line

```sh
bibtidy validate refs.bib          # exits 1 if any entry is missing required fields
bibtidy fmt -i refs.bib            # rewrite in canonical form
bibtidy fmt --check refs.bib       # exits 1 if it is not already canonical
bibtidy sort --by year refs.bib    # write in an explicit order
bibtidy search 'author:smith year:2020 tag:reading-list' refs.bib
bibtidy merge a.bib b.bib -o all.bib
bibtidy keygen -i refs.bib         # assign [auth][year] keys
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
