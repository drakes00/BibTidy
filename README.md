# bibtidy

A single, open-source, offline-first BibTeX manager: parser, canonical writer,
validation, and library operations in one Python package, built to replace JabRef.

> **The `.bib` file is the only source of truth.** No sidecar database, no external
> config — bibtidy-specific metadata lives as custom fields directly inside entries,
> so the file stays fully portable and diffable in git.

See [`FEATURES.md`](FEATURES.md) for the full specification and roadmap.

## Status

**M1 — Library operations.** On top of the M0 core (parse, data model, canonical
idempotent write, BibLaTeX-style required-field validation), the library now offers
citation-key generation, sorting, metadata search, tags & collections, and merge.

The CLI (M2), dedup (M3), and GUI (M4) are not implemented yet — bibtidy is currently
a Python library only.

```python
import bibtidy

library = bibtidy.parseFile("refs.bib")
for issue in bibtidy.validate(library):
    print(issue)
bibtidy.writeFile(library, "refs.bib")   # canonical, deterministic, idempotent
```

### Library operations

```python
bibtidy.assignKeys(library)                  # Smith2020, Smith2020a, ...
bibtidy.sortLibrary(library, sortBy=("year",))   # standalone sort
bibtidy.search(library, 'author:smith year:2020 tag:reading-list')

bibtidy.addTag(entry, "reading-list")        # stored in the `bibtidytags` field
bibtidy.addGroup(entry, "thesis")            # stored in the `bibtidygroups` field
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
