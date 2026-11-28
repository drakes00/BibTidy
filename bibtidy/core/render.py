"""Renders a raw BibTeX field value for display.

LaTeX accent macros (``{\\'e}``, ``\\c{c}``, ...) become the real Unicode
character, escaped special characters (``\\&``, ``\\%``, ``\\$``, ``\\#``,
``\\_``) lose their backslash, case-protection braces are dropped, and runs of
whitespace (such as the line breaks inside a multi-line value) become one space.

This is a separate, explicit, opt-in step — not part of parsing or writing.
Core still keeps ``Entry.fields`` and everything the writer produces exactly
as read; nothing here is called automatically, and nothing it returns is
stored or written back. Callers (the GUI's table, and potentially the CLI)
use it only to decide what to show on screen.
"""
from __future__ import annotations

import re
import unicodedata

#: LaTeX accent command -> Unicode combining mark. Composed with the base
#: letter and NFC-normalised, so e.g. "e" + COMBINING ACUTE ACCENT becomes the
#: single precomposed character "é" — covers the common Latin letter/diacritic
#: combinations without listing each pair by hand.
_ACCENT_MARKS = {
    "'": "́",  # acute
    "`": "̀",  # grave
    "^": "̂",  # circumflex
    '"': "̈",  # diaeresis / umlaut
    "~": "̃",  # tilde
    "=": "̄",  # macron
    ".": "̇",  # dot above
    "c": "̧",  # cedilla
    "v": "̌",  # caron
    "H": "̋",  # double acute
    "k": "̨",  # ogonek
    "r": "̊",  # ring above
    "u": "̆",  # breve
}

_ACCENT_CHARS = "".join(_ACCENT_MARKS)
# Base letter may be braced or bare (`\'{e}`, `{\'e}`, `\'e`), and `\i`/`\j`
# (the dotless forms LaTeX uses under an accent) are treated as plain i/j,
# since the accented precomposed characters (í, ï, ...) are built on the
# dotted letter — the font, not the input, is what drops the dot.
_ACCENT_PATTERN = re.compile(r"\\([" + re.escape(_ACCENT_CHARS) + r"])\{?(\\[ij]|[A-Za-z])\}?")

#: LaTeX symbol macros with a fixed Unicode result (no argument).
_SYMBOLS = {
    r"\ss": "ß",
    r"\SS": "SS",
    r"\ae": "æ",
    r"\AE": "Æ",
    r"\oe": "œ",
    r"\OE": "Œ",
    r"\o": "ø",
    r"\O": "Ø",
    r"\l": "ł",
    r"\L": "Ł",
    r"\aa": "å",
    r"\AA": "Å",
}
#: A single trailing space is consumed too: in LaTeX, the space after a
#: multi-letter control word (`\oe uvre`) is syntax, not content — it is what
#: separates the command from the next word, and real LaTeX swallows it.
_SYMBOL_PATTERN = re.compile(
    r"(?:" + "|".join(re.escape(name) for name in sorted(_SYMBOLS, key=len, reverse=True)) + r")(?![a-zA-Z]) ?"
)

#: Characters LaTeX reserves, written with a backslash to print them as text.
_ESCAPED_SPECIAL = re.compile(r"\\([&%$#_])")

_BRACES = re.compile(r"[{}]")
_WHITESPACE = re.compile(r"\s+")


def _accent(match: re.Match[str]) -> str:
    """Compose one accent command and its base letter into one character."""
    command, base = match.group(1), match.group(2)
    letter = base[1] if base.startswith("\\") else base
    return unicodedata.normalize("NFC", letter + _ACCENT_MARKS[command])


def renderText(value: str) -> str:
    """Render a raw BibTeX field value for display.

    Converts LaTeX accent macros and the common no-argument symbol macros to
    their Unicode character, removes the backslash from escaped special
    characters (``\\&`` becomes ``&``), drops any remaining case-protection
    braces, and collapses each run of whitespace to one space, with none at
    either end. Values that are already plain, single-line Unicode text pass
    through unchanged.
    """
    text = _ACCENT_PATTERN.sub(_accent, value)
    text = _SYMBOL_PATTERN.sub(lambda match: _SYMBOLS[match.group(0).rstrip()], text)
    text = _ESCAPED_SPECIAL.sub(r"\1", text)
    text = _BRACES.sub("", text)
    return _WHITESPACE.sub(" ", text).strip()
