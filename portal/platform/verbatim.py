"""Shared source quotation syntax and typography folding."""

from __future__ import annotations

import re
from typing import cast

#: A quoted span in an answer line — straight or curly double quotes, at least
#: one non-quote character. Single quotes are deliberately NOT spans: an
#: apostrophe is ordinary prose and a single-quote span would fire on it.
QUOTED_SPAN = re.compile(r'"([^"\n]{2,}?)"|“([^“”\n]{2,}?)”')


def normalize_verbatim(text: str) -> str:
    """Fold the variations a model's quotation picks up in transit — dash
    characters, quote marks, whitespace runs, case — so a VERBATIM check judges
    the words, not the typography. The folding is symmetric: if the folded
    sentence is not a substring of the folded section text, the sentence is not
    in the section, and the determination is not written.

    Every quotation-mark glyph — straight, curly, single or double — folds to
    ONE character (CITE_AND_SCOPE_V1 §P1: a document that writes
    ``the "reason for retrieval" field`` gets quoted back with the same words
    in single quotes, and a fold that distinguishes the two judges the mark,
    not the words). Applied identically to both sides of every comparison, so
    it can never loosen one comparison and tighten another. A dash-space
    sequence folds away too: PDF capture breaks hyphenated tokens across lines
    (``CIP-⏎006`` → ``CIP- 006``) and a quote of the document's own words must
    not fail on the capture's line wrap."""
    folded = text.translate(
        str.maketrans(
            cast(
                "dict[str, str | int | None]",
                {
                    "\u2010": "-",
                    "\u2011": "-",
                    "\u2012": "-",
                    "\u2013": "-",
                    "\u2014": "-",
                    "\u2015": "-",
                    "\u2212": "-",
                    "\uff0d": "-",
                    "\u2018": '"',
                    "\u2019": '"',
                    "\u201a": '"',
                    "\u201b": '"',
                    "\u201c": '"',
                    "\u201d": '"',
                    "\u201e": '"',
                    "\u201f": '"',
                    "\u00ab": '"',
                    "\u00bb": '"',
                    "'": '"',
                    '"': '"',
                    "\u00a0": " ",
                    "\u2022": " ",
                    "\uf0b7": " ",
                },
            )
        )
    )
    folded = re.sub(r"\s+", " ", folded).strip().lower()
    # A dash opening a list item (start, or after whitespace, colon or semicolon)
    # is a bullet glyph like \u2022, not a line-wrapped hyphen: the register renders
    # PDF bullets as "- ", and a quote that drops the markers is still verbatim.
    folded = re.sub(r"(^|[\s:;])- ", r"\1", folded)
    folded = re.sub(r"\s+", " ", folded).strip()
    return re.sub(r"- ", "-", folded)
