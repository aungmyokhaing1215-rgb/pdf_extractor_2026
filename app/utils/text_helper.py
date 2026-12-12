"""Text cleanup helpers that keep Myanmar combining sequences intact."""

from __future__ import annotations

import html
import re
import unicodedata
from typing import Iterable

_INLINE_SPACE = re.compile(r"[ \t\u00a0]+")
_ZERO_WIDTH = ("\u200b", "\ufeff")


def normalize_myanmar(text: str) -> str:
    """Apply NFC and remove invisible markers without decomposing Myanmar signs."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    for char in _ZERO_WIDTH:
        text = text.replace(char, "")
    return text


def clean_whitespace(text: str) -> str:
    """Normalize newlines, collapse inline whitespace, and trim blank runs."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_INLINE_SPACE.sub(" ", line).strip() for line in text.split("\n")]
    cleaned: list[str] = []
    blank = False
    for line in lines:
        if not line:
            if cleaned and not blank:
                cleaned.append("")
            blank = True
        else:
            cleaned.append(line)
            blank = False
    return "\n".join(cleaned).strip()


def clean_text(text: str) -> str:
    """Combine Unicode safety with whitespace cleanup for extracted text."""
    return clean_whitespace(normalize_myanmar(text))


def join_lines(lines: Iterable[str]) -> str:
    """Join wrapped lines into a single space-separated paragraph."""
    return " ".join(line.strip() for line in lines if line and line.strip())


def compose_blocks_text(blocks: Iterable, separator: str = "\n\n") -> str:
    """Join the text of all blocks into a document fragment."""
    return separator.join(
        block.text for block in blocks if getattr(block, "text", "") and block.text.strip()
    )


def word_count(text: str) -> int:
    """Count non-empty whitespace-separated tokens."""
    if not text:
        return 0
    return sum(1 for token in text.split() if token.strip())


def escape_html(text: str) -> str:
    """Escape text for HTML output while preserving Myanmar characters."""
    return html.escape(text or "", quote=False)


def text_to_html(text: str) -> str:
    """Escape text and convert newlines to HTML line breaks."""
    return escape_html(text).replace("\n", "<br/>")
