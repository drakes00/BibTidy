"""Citation-key generation: JabRef-style [auth][year] with a/b/c disambiguation."""
from __future__ import annotations

from .model import Entry, Library
from .normalize import entryYear, firstAuthorSurname


def baseKey(entry: Entry) -> str:
    """The un-disambiguated [auth][year] key for a single entry."""
    auth = firstAuthorSurname(entry)
    auth = auth[:1].upper() + auth[1:] if auth else ""
    return f"{auth}{entryYear(entry)}" or "unknown"


def _suffix(index: int) -> str:
    out, index = "", index + 1
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(97 + rem) + out
    return out


def assignKeys(
    library: Library, *, overwrite: bool = True, reserved: set[str] | None = None
) -> dict[str, str]:
    """Assign unique keys in place; return {old_key: new_key} for changed entries.

    With overwrite=False, entries that already have a key keep it (only reserved),
    so keygen can fill blanks without disturbing existing keys.
    """
    used: set[str] = set(reserved or ())
    mapping: dict[str, str] = {}
    for entry in library:
        if not overwrite and entry.key:
            used.add(entry.key)
            continue
        base, candidate, i = baseKey(entry), baseKey(entry), 0
        while candidate in used:
            candidate = base + _suffix(i)
            i += 1
        used.add(candidate)
        if candidate != entry.key:
            mapping[entry.key] = candidate
        entry.key = candidate
    return mapping
