"""Hand-rolled BibTeX parser.

A single sequential scan over the source text, rather than a global regular
expression, so that ``key = {value}`` patterns appearing *inside* a field value
(URLs, notes, abstracts) can never be mistaken for real fields. This is what
makes the parse/write round-trip trustworthy.

Scope (v1): standard ``@type{key, field = value, ...}`` entries with brace- or
quote-delimited values, nested braces, backslash escapes and bare (numeric or
macro-token) values. A ``%`` outside a delimited value starts a comment running
to the end of the line (as biber, JabRef and hayagriva treat it); inside a value
it is ordinary text. ``@string`` / ``@preamble`` / ``@comment`` blocks are
skipped, not expanded; ``crossref`` / ``xdata`` inheritance is not resolved.
Input is assumed UTF-8; values are kept as-is apart from whitespace being
collapsed to single spaces (a stable fixed point for idempotent rewriting).
"""

from __future__ import annotations

import re
from pathlib import Path

from .model import Entry, Library

# Block types that are valid BibTeX but explicitly out of scope for v1. They are
# recognised only so their body can be skipped cleanly instead of derailing the
# scan.
_SKIPPED_BLOCKS = frozenset({"string", "preamble", "comment"})

_WHITESPACE_RUN = re.compile(r"\s+")

# A `%` comment runs to the end of its line. Used to clean the odd comment that
# sits between a field name and its `=`.
_COMMENT_RUN = re.compile(r"%[^\n]*")


def _normaliseValue(raw: str) -> str:
    """Collapse whitespace runs to single spaces and strip the ends."""
    return _WHITESPACE_RUN.sub(" ", raw).strip()


class _Scanner:
    """Cursor over the source text with the small primitives the parser needs."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0
        self.n = len(text)

    def skipWhitespace(self) -> None:
        """Advance the cursor past any run of whitespace."""
        while self.i < self.n and self.text[self.i].isspace():
            self.i += 1

    def skipToLineEnd(self) -> None:
        """Advance the cursor past the rest of the current line."""
        newline = self.text.find("\n", self.i)
        self.i = self.n if newline == -1 else newline + 1

    def skipWhitespaceAndComments(self) -> None:
        """Advance past any mix of whitespace and ``%`` comment lines.

        Used everywhere the parser stands *between* tokens; inside a delimited
        value a ``%`` is ordinary text and is never treated as a comment.
        """
        while True:
            self.skipWhitespace()
            if self.i < self.n and self.text[self.i] == "%":
                self.skipToLineEnd()
                continue
            return

    def readDelimited(self, close: str) -> str:
        """Read a ``{...}`` or ``"..."`` value; ``self.i`` sits just past the open.

        Brace depth is tracked (so a ``"`` inside braces does not close a quoted
        value); a backslash escapes the next character so LaTeX literals like
        ``\\{`` do not unbalance the count. Returns the raw inner text.
        """
        start = self.i
        depth = 1 if close == "}" else 0
        escaped = False
        while self.i < self.n:
            char = self.text[self.i]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "{":
                depth += 1
            elif char == "}":
                if close == "}":
                    depth -= 1
                    if depth == 0:
                        value = self.text[start:self.i]
                        self.i += 1
                        return value
                else:
                    depth -= 1
            elif char == '"' and close == '"' and depth == 0:
                value = self.text[start:self.i]
                self.i += 1
                return value
            self.i += 1
        # Unterminated value: return whatever we captured.
        return self.text[start:self.i]

    def readBare(self) -> str:
        """Read an unquoted value (number or macro token) up to ``,``, ``}`` or ``%``.

        A bare value is a number or a macro token, so a ``%`` after it can only
        start a trailing comment.
        """
        start = self.i
        while self.i < self.n and self.text[self.i] not in ",}%":
            self.i += 1
        return self.text[start:self.i]

    def findNextEntry(self) -> int:
        """Return the position of the next ``@`` outside a comment, or ``-1``."""
        while self.i < self.n:
            char = self.text[self.i]
            if char == "%":
                self.skipToLineEnd()
                continue
            if char == "@":
                return self.i
            self.i += 1
        return -1


def _parseEntryBody(scanner: _Scanner, entry: Entry) -> None:
    """Parse ``field = value`` pairs until the entry's closing brace."""
    text = scanner.text
    while scanner.i < scanner.n:
        scanner.skipWhitespaceAndComments()
        if scanner.i >= scanner.n:
            break
        char = text[scanner.i]
        if char == "}":
            scanner.i += 1  # consume the closing brace; entry complete
            return
        if char == ",":
            scanner.i += 1  # separator between fields
            continue

        # Read the field name up to '='. If there is no '=' before the entry
        # ends, the entry is malformed from here on — stop.
        eqPos = text.find("=", scanner.i)
        end = text.find("}", scanner.i)
        if eqPos == -1 or (end != -1 and end < eqPos):
            scanner.i = end + 1 if end != -1 else scanner.n
            return
        name = _COMMENT_RUN.sub("", text[scanner.i:eqPos]).strip()
        scanner.i = eqPos + 1
        scanner.skipWhitespaceAndComments()

        if scanner.i >= scanner.n:
            break
        delim = text[scanner.i]
        if delim == "{":
            scanner.i += 1
            raw = scanner.readDelimited("}")
        elif delim == '"':
            scanner.i += 1
            raw = scanner.readDelimited('"')
        else:
            raw = scanner.readBare()

        if name:
            entry.set(name, _normaliseValue(raw))


def parseString(text: str) -> Library:
    """Parse BibTeX ``text`` into a :class:`Library`."""
    scanner = _Scanner(text)
    library = Library()

    while True:
        atPos = scanner.findNextEntry()
        if atPos == -1:
            break
        scanner.i = atPos + 1

        # Entry / block type: a run of letters immediately after '@'.
        start = scanner.i
        while scanner.i < scanner.n and text[scanner.i].isalpha():
            scanner.i += 1
        entryType = text[start:scanner.i].lower()
        if not entryType:
            continue

        scanner.skipWhitespace()
        if scanner.i >= scanner.n or text[scanner.i] != "{":
            continue  # a stray '@' — resume scanning
        scanner.i += 1  # consume the opening brace

        if entryType in _SKIPPED_BLOCKS:
            scanner.readDelimited("}")
            continue

        # Citation key: everything up to the first ',' (or the brace for a
        # field-less entry).
        scanner.skipWhitespaceAndComments()
        keyStart = scanner.i
        while scanner.i < scanner.n and text[scanner.i] not in ",} \t\r\n":
            scanner.i += 1
        key = text[keyStart:scanner.i].strip()
        if not key:
            continue

        entry = Entry(entryType, key)

        scanner.skipWhitespaceAndComments()
        if scanner.i < scanner.n and text[scanner.i] == ",":
            scanner.i += 1
            _parseEntryBody(scanner, entry)
        elif scanner.i < scanner.n and text[scanner.i] == "}":
            scanner.i += 1  # field-less entry, e.g. @misc{key}

        library.add(entry)

    return library


def parseFile(path: str | Path) -> Library:
    """Read a UTF-8 ``.bib`` file and parse it into a :class:`Library`."""
    text = Path(path).read_text(encoding="utf-8")
    return parseString(text)


def unsupportedBlocks(text: str) -> tuple[str, ...]:
    """Name the parts of ``text`` that :func:`parseString` discards.

    The parser keeps only ``@type{key, ...}`` entries: ``@string``, ``@preamble``
    and ``@comment`` blocks are skipped (see ``_SKIPPED_BLOCKS``), and anything
    sitting before the first entry is never read at all. None of it survives a
    parse/write cycle, so a front end that saves on the user's behalf needs to be
    able to say what a save would drop.

    Returns human-readable labels in the order they first appear, e.g.
    ``("text before the first entry", "@string", "@comment")``, or an empty tuple
    when the whole file round-trips.
    """
    scanner = _Scanner(text)
    found: list[str] = []

    firstEntry = scanner.findNextEntry()
    leading = text if firstEntry == -1 else text[:firstEntry]
    if _COMMENT_RUN.sub("", leading).strip():
        found.append("text before the first entry")

    scanner.i = 0
    while True:
        atPos = scanner.findNextEntry()
        if atPos == -1:
            break
        scanner.i = atPos + 1

        start = scanner.i
        while scanner.i < scanner.n and text[scanner.i].isalpha():
            scanner.i += 1
        blockType = text[start:scanner.i].lower()

        scanner.skipWhitespace()
        if scanner.i >= scanner.n or text[scanner.i] != "{":
            continue  # a stray '@' — resume scanning
        scanner.i += 1

        # Consume the body whatever the type, so that an '@' inside a field value
        # cannot be mistaken for the start of another block.
        scanner.readDelimited("}")
        label = f"@{blockType}"
        if blockType in _SKIPPED_BLOCKS and label not in found:
            found.append(label)

    return tuple(found)
