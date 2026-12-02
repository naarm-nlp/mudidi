"""Join per-page Stage 2 MDF into one dictionary file.

Inference parses each page locally, so an entry that crosses a page break is
split between two page files: the later page opens with fields that have no
``\\lx`` above them. Appending the pages in order re-attaches those fields to
the entry they belong to.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from mudidi.utils.mdf_export import strip_final_field_punctuation
from mudidi.utils.stage2_page_selection import page_sort_key

COMBINED_MDF_FILENAME = "dictionary.mdf.txt"
COMBINED_MDF_REPORT_FILENAME = "dictionary.mdf.report.json"

_HEADWORD_LINE = re.compile(r"^\\lx(\s|$)")
_MARKER_LINE = re.compile(r"^\\[A-Za-z]", re.MULTILINE)


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _is_adjacent(previous_stem: str, stem: str) -> bool:
    """Whether ``stem`` is the page printed directly after ``previous_stem``."""
    prev_numbered, prev_page, prev_sub, _ = page_sort_key(previous_stem)
    numbered, page, sub, _ = page_sort_key(stem)
    if prev_numbered != 0 or numbered != 0:
        return False
    if page == prev_page:
        return sub == prev_sub + 1
    return page == prev_page + 1 and sub <= 1


def reported_page_stems(output_dir: Path) -> set[str] | None:
    """Pages covered by the last combined build, from its report.

    Returns ``None`` when no readable report exists, so a rebuild falls back
    to every page under ``stage-2/``.
    """
    report_path = output_dir / COMBINED_MDF_REPORT_FILENAME
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(report, dict):
        return None
    stems: set[str] = set()
    for key in ("pages", "empty_pages", "pages_without_mdf"):
        values = report.get(key)
        if not isinstance(values, list):
            return None
        stems.update(str(value) for value in values)
    return stems

def write_combined_mdf(
    stage2_root: Path,
    output_dir: Path,
    *,
    page_stems: set[str] | None = None,
) -> dict[str, Any] | None:
    """Write the combined dictionary MDF and its join report under ``output_dir``.

    ``page_stems`` limits both the dictionary and report to the current run.
    Omit it only when the run's page selection is unavailable.

    A page whose file holds no MDF marker at all (for example a model's
    refusal) is left out and listed under ``pages_without_mdf``.

    A page that opens mid-entry is appended directly to the previous page so
    its fields join that page's last entry; when its first line has no marker
    it also continues that entry's last field, as Toolbox standard format
    reads a marker-less line. Every such page is listed in the report for
    spot-checking; when the previous page is missing from the run the fields
    cannot be attached and stay a separate block. A page with no marker at all
    is left out and reported, because it cannot be told apart from a model
    refusal.

    Returns the report, or ``None`` when no page MDF exists yet.
    """
    if not stage2_root.is_dir():
        return None
    page_files = sorted(
        (
            page_dir / f"{page_dir.name}.mdf.txt"
            for page_dir in stage2_root.iterdir()
            if page_dir.is_dir()
            and (page_stems is None or page_dir.name in page_stems)
            and (page_dir / f"{page_dir.name}.mdf.txt").is_file()
        ),
        key=lambda path: page_sort_key(path.parent.name),
    )
    if not page_files:
        return None

    chunks: list[str] = []
    pages: list[str] = []
    empty_pages: list[str] = []
    pages_without_mdf: list[str] = []
    mid_entry: list[dict[str, Any]] = []
    previous_stem: str | None = None
    for page_file in page_files:
        stem = page_file.parent.name
        text = page_file.read_text(encoding="utf-8").strip()
        if not text:
            empty_pages.append(stem)
            continue
        if not _MARKER_LINE.search(text):
            pages_without_mdf.append(stem)
            continue
        pages.append(stem)
        first_line = _first_line(text)
        attached = False
        if not _HEADWORD_LINE.match(first_line):
            attached = previous_stem is not None and _is_adjacent(previous_stem, stem)
            mid_entry.append(
                {
                    "page": stem,
                    "previous_page": previous_stem,
                    "first_line": first_line,
                    "continues_field": not first_line.startswith("\\"),
                    "joined_to_previous_page": attached,
                }
            )
        if chunks:
            # The previous page kept its final line's punctuation in case this
            # page continues that field; strip it once the field is known to end.
            if not (attached and not first_line.startswith("\\")):
                chunks[-1] = strip_final_field_punctuation(chunks[-1])
            chunks.append("\n" if attached else "\n\n")
        chunks.append(text)
        previous_stem = stem

    if chunks:
        chunks[-1] = strip_final_field_punctuation(chunks[-1])
    report: dict[str, Any] = {
        "output": COMBINED_MDF_FILENAME,
        "pages": pages,
        "empty_pages": empty_pages,
        "pages_without_mdf": pages_without_mdf,
        "pages_starting_mid_entry": mid_entry,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / COMBINED_MDF_FILENAME).write_text(
        "".join(chunks) + "\n", encoding="utf-8"
    )
    (output_dir / COMBINED_MDF_REPORT_FILENAME).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
