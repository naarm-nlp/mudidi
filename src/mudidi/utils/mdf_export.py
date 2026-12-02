"""Normalization helpers for direct Toolbox MDF output."""

from __future__ import annotations

import re

_MDF_MARKER_LINE = re.compile(r"^\\(\w+)\s+(.*)$", re.UNICODE)
_END_SENTENCE_PUNCT = frozenset(".!?")
_MARKUP_TAG_RE = re.compile(r"</?[bi]>", re.IGNORECASE)


def strip_end_of_sentence_punctuation(text: str) -> str:
    """Remove trailing sentence punctuation from an MDF field value."""
    trimmed = text.rstrip()
    while trimmed and trimmed[-1] in _END_SENTENCE_PUNCT:
        trimmed = trimmed[:-1].rstrip()
    return trimmed


def strip_mdf_markup(value: str) -> str:
    """Remove leaked ``<b>``/``<i>`` tags from an MDF field value."""
    return _MARKUP_TAG_RE.sub("", value)


def normalize_mdf_field_value(value: str) -> str:
    """Strip markup and trailing sentence punctuation from one field value."""
    return strip_end_of_sentence_punctuation(strip_mdf_markup(value))


def strip_final_field_punctuation(mdf_text: str) -> str:
    """Strip trailing sentence punctuation from the last line of ``mdf_text``.

    Inference pages keep it on their final line because the next page may
    continue that field; call this once that line is known to end its field.
    """
    lines = mdf_text.rstrip().splitlines()
    if not lines:
        return mdf_text
    last = lines[-1].strip()
    match = _MDF_MARKER_LINE.match(last)
    if match:
        marker, value = match.groups()
        lines[-1] = f"\\{marker} {strip_end_of_sentence_punctuation(value)}"
    elif not last.startswith("\\"):
        value = strip_end_of_sentence_punctuation(last)
        if value:
            lines[-1] = value
        else:
            # A continuation that was only punctuation adds nothing.
            del lines[-1]
    return "\n".join(lines)


def normalize_mdf_text(
    mdf_text: str, *, preserve_final_field_punctuation: bool = False
) -> str:
    """Normalize field values in direct MDF output.

    A non-blank line without a leading ``\\marker`` continues the field above
    it (Toolbox standard format); a page's first line may continue a field the
    previous page opened. Markup is stripped from every line of a field, and
    trailing sentence punctuation only from the field's last line.
    Set ``preserve_final_field_punctuation`` for an inference page whose final
    field may continue on the next page; normalize again after joining pages.
    """
    lines = [line.strip() for line in mdf_text.splitlines()]
    final_content_index = next(
        (index for index in range(len(lines) - 1, -1, -1) if lines[index]), -1
    )

    def continues(index: int) -> bool:
        return (
            index < len(lines)
            and bool(lines[index])
            and not lines[index].startswith("\\")
        )

    out_lines: list[str] = []
    for index, stripped in enumerate(lines):
        if not stripped:
            out_lines.append("")
            continue
        ends_field = not continues(index + 1) and not (
            preserve_final_field_punctuation and index == final_content_index
        )
        match = _MDF_MARKER_LINE.match(stripped)
        if match:
            marker, value = match.groups()
            value = strip_mdf_markup(value)
            if ends_field:
                value = strip_end_of_sentence_punctuation(value)
            out_lines.append(f"\\{marker} {value}")
        elif stripped.startswith("\\"):
            out_lines.append(stripped)
        else:
            value = strip_mdf_markup(stripped)
            if ends_field:
                value = strip_end_of_sentence_punctuation(value)
            if value:
                # A continuation that was only punctuation adds nothing;
                # keeping it as a blank line would end the record.
                out_lines.append(value)
    return "\n".join(out_lines)
