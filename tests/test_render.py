"""Display rendering of raw BibTeX field values: LaTeX accents and braces.

This is a pure, opt-in rendering step, not part of parsing or writing — every
test here checks what `renderText` returns, never that it mutates anything.
"""

from __future__ import annotations

from bibtidy import renderText


class TestAccents:

    def test_braced_acute(self) -> None:
        assert renderText(r"{\'e}cole") == "école"

    def test_bare_acute(self) -> None:
        assert renderText(r"\'ecole") == "école"

    def test_diaeresis(self) -> None:
        assert renderText(r'Sch\"odinger') == "Schödinger"

    def test_cedilla_command(self) -> None:
        assert renderText(r"fran\c{c}ais") == "français"

    def test_caron(self) -> None:
        assert renderText(r"\v{c}apek") == "čapek"

    def test_tilde(self) -> None:
        assert renderText(r"{\~n}") == "ñ"

    def test_dotless_i_base(self) -> None:
        assert renderText(r"Ma{\v{r}}{\'\i}k") == "Mařík"

    def test_already_unicode_passes_through(self) -> None:
        assert renderText("école") == "école"


class TestSymbols:

    def test_ss(self) -> None:
        assert renderText(r"stra\ss e") == "straße"

    def test_oe(self) -> None:
        assert renderText(r"\oe uvre") == "œuvre"

    def test_ae_uppercase(self) -> None:
        assert renderText(r"\AE sir") == "Æsir"

    def test_o_stroke(self) -> None:
        assert renderText(r"S\o ren") == "Søren"

    def test_symbol_not_matched_inside_longer_word(self) -> None:
        # `\o` must not fire inside `\oe` — order/boundary matters.
        assert renderText(r"\oe uvre") != renderText(r"\o euvre")


class TestBraces:

    def test_case_protection_braces_dropped(self) -> None:
        assert renderText("Example Title: {A} Symbolic Approach for {Testing}"
                         ) == ("Example Title: A Symbolic Approach for Testing")

    def test_nested_braces_dropped(self) -> None:
        assert renderText("{Deep Learning for {NLP}}") == "Deep Learning for NLP"

    def test_brace_protected_hyphen(self) -> None:
        assert renderText("Jane{-}Anne") == "Jane-Anne"

    def test_plain_text_unaffected(self) -> None:
        assert renderText("Deep Learning") == "Deep Learning"


class TestEscapedSpecials:

    def test_ampersand(self) -> None:
        assert renderText(r"Foo \& Bar") == "Foo & Bar"

    def test_braced_ampersand(self) -> None:
        assert renderText(r"Foo {\&} Bar") == "Foo & Bar"

    def test_other_specials(self) -> None:
        assert renderText(r"50\% of \$10, item \#3, foo\_bar") == "50% of $10, item #3, foo_bar"


class TestWhitespace:

    def test_multiline_value_joined(self) -> None:
        assert renderText("Example Title Spanning\n               Two Lines") == "Example Title Spanning Two Lines"

    def test_ends_stripped(self) -> None:
        assert renderText("  Example Title  ") == "Example Title"
