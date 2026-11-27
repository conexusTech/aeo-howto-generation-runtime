"""Plain text in and out of a model: the two halves the CRM tasks share.

- **In:** `escaped_json`, the facts as the JSON a nonce-tagged data block
  carries, with `<` and `>` escaped so that no string in the data can write a
  tag, and so cannot close the block it sits in.
- **Out:** the SHAPE of a plain-text answer: no invisible format character
  and `\\n` line endings (`answer_text`, `paragraphs`), no HTML tag
  (`HTML_TAG`) and no control character (`has_control`); and an email's
  subject and body checked whole (`shaped_subject`, `shaped_body`), failing
  as `ShapeFailure`.

`campaign_email`, `talk_track`, `customer_message` and `review_reply` use these, so the tasks
cannot disagree about what a tag, a control character or a valid subject is.
Content rules are not here: they are the gateway's.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

#: Escaped inside the JSON so that no string in the data can write a tag. Both
#: are legal JSON escapes, so the block still decodes to exactly what was sent.
_TAG_ESCAPES = (("<", "\\u003c"), (">", "\\u003e"))

#: An HTML tag, comment, doctype or processing instruction: `<p>`, `</p>`,
#: `<br/>`, `<a href=...>`, `<!-- -->`, `<!DOCTYPE>`, `<?xml`. A `<` followed by
#: a space or a digit is not a tag ("< 2 hours", "<5"), and neither is a bare
#: `>`, so plain-text arithmetic passes.
HTML_TAG = re.compile(
    r"</?[A-Za-z][A-Za-z0-9-]*(?:[\s/][^<>]*)?>"
    r"|<![A-Za-z-]"
    r"|<\?[A-Za-z]"
)
#: Characters that are allowed though their category says control.
_ALLOWED_CONTROLS = frozenset("\n\t")
#: Line and paragraph separators: a line break by another name, so never in a
#: plain-text answer, whose only line break is `\n`.
_SEPARATOR_CATEGORIES = frozenset({"Zl", "Zp"})


def escaped_json(data: Any) -> str:
    """`data` as indented JSON, non-ASCII kept, with `<` and `>` escaped."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    for character, escape in _TAG_ESCAPES:
        text = text.replace(character, escape)
    return text


def line_endings(text: str) -> str:
    """`\\r\\n` and `\\r` made `\\n`."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def without_format_characters(text: str) -> str:
    """`text` with every Unicode format character (category Cf) removed:
    zero-width spaces and joiners, bidi overrides and isolates, the byte-order
    mark, word joiners, soft hyphens.

    Removed rather than refused: they are invisible, so a reader cannot see
    them, and that is the trouble. A bidi override makes text read differently
    from what it holds, and a zero-width character splits a word so that the
    gateway's checker no longer sees the word it looks for. A plain-text
    answer has no use for any of them. The cost is an emoji's joiner, and the
    prompt asks for no emoji."""
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def answer_text(text: str) -> str:
    """A model's answer with its format characters removed and its line
    endings made `\\n`: what every shape check runs on."""
    return line_endings(without_format_characters(text))


def paragraphs(text: str) -> str:
    """`answer_text`, then no trailing spaces on a line, paragraphs separated
    by exactly one blank line, no whitespace around the whole."""
    lines = [line.rstrip() for line in answer_text(text).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def has_control(text: str) -> bool:
    """True when `text` holds a control character other than `\\n` and `\\t`,
    or a line or paragraph separator."""
    return any(
        (unicodedata.category(ch) == "Cc" and ch not in _ALLOWED_CONTROLS)
        or unicodedata.category(ch) in _SEPARATOR_CATEGORIES
        for ch in text
    )


class ShapeFailure(Exception):
    """A shape check the model's answer failed. `check` is a fixed name and
    the message fixed text: neither ever carries the model's words."""

    def __init__(self, check: str, message: str) -> None:
        super().__init__(check)
        self.check = check
        self.message = message


def shaped_subject(raw: str | None) -> str:
    """An email subject as returned: one line, no tag, no control character."""
    if raw is None:
        raise ShapeFailure("missing_subject", "the model's answer has no subject")
    subject = answer_text(raw).strip()
    if not subject:
        raise ShapeFailure("empty_subject", "the model's subject is empty")
    if "\n" in subject:
        raise ShapeFailure("multi_line_subject", "the model's subject spans more than one line")
    if has_control(subject):
        raise ShapeFailure("subject_control", "the model's subject contains a control character")
    if HTML_TAG.search(subject):
        raise ShapeFailure("subject_html", "the model's subject contains an HTML tag")
    return subject


def shaped_body(raw: str | None) -> str:
    """A body as returned (`paragraphs`): no tag, no control character."""
    if raw is None:
        raise ShapeFailure("missing_body", "the model's answer has no body")
    body = paragraphs(raw)
    if not body:
        raise ShapeFailure("empty_body", "the model's body is empty")
    if has_control(body):
        raise ShapeFailure("body_control", "the model's body contains a control character")
    if HTML_TAG.search(body):
        raise ShapeFailure("body_html", "the model's body contains an HTML tag")
    return body
