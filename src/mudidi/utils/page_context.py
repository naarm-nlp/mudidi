"""Neighbor-page context for inference-mode extraction."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from mudidi.utils.stage2_page_selection import sort_snippet_pages

logger = logging.getLogger(__name__)

# Characters kept from each neighbor's Stage 1 transcript: the end of the
# previous page, so lines at the top of the current page that continue an
# earlier entry get the right MDF markers, and the start of the next page, so
# the lines at the bottom of the current page do too.
NEIGHBOR_EXCERPT_CHARS = 500


@dataclass(frozen=True)
class NeighborPage:
    """One adjacent dictionary page used as cross-page entry context."""

    stem: str
    image_path: Path
    transcript: str = ""


@dataclass(frozen=True)
class PageContext:
    """Previous- and next-page context for the current snippet."""

    previous: Optional[NeighborPage]
    current_stem: str
    next: Optional[NeighborPage] = None

    @property
    def has_previous(self) -> bool:
        return self.previous is not None

    @property
    def has_next(self) -> bool:
        return self.next is not None


TranscriptLoader = Callable[[str], str]


def _empty_loader(_stem: str) -> str:
    return ""


def build_page_context(
    pages: list[Path],
    index: int,
    *,
    transcript_loader: TranscriptLoader | None = None,
) -> PageContext:
    """
    Build previous- and next-page context for ``pages[index]``.

    Args:
        pages: Snippet page paths in the caller's processing order.
        index: Index of the current page in ``pages`` (same list passed to the loop).
        transcript_loader: Optional callback ``stem -> transcript text``. The
            next page's transcript exists only once Stage 1 has finished for it,
            which the Stage 2 phase guarantees; otherwise it loads as empty.
    """
    loader = transcript_loader or _empty_loader
    ordered = sort_snippet_pages(pages)
    current = pages[index]
    try:
        pos = next(i for i, p in enumerate(ordered) if p == current)
    except StopIteration as exc:
        raise ValueError(
            f"Page {current} at index {index} not found in sorted snippet list."
        ) from exc
    stem = current.stem

    previous: Optional[NeighborPage] = None
    next_page: Optional[NeighborPage] = None

    if pos > 0:
        prev_path = ordered[pos - 1]
        previous = NeighborPage(
            stem=prev_path.stem,
            image_path=prev_path,
            transcript=loader(prev_path.stem),
        )
    if pos + 1 < len(ordered):
        next_path = ordered[pos + 1]
        next_page = NeighborPage(
            stem=next_path.stem,
            image_path=next_path,
            transcript=loader(next_path.stem),
        )

    return PageContext(previous=previous, current_stem=stem, next=next_page)


def previous_page_excerpt(
    transcript: str,
    *,
    limit: int = NEIGHBOR_EXCERPT_CHARS,
) -> tuple[str, bool]:
    """Keep whole lines from the end of ``transcript`` up to ``limit`` characters.

    Returns the excerpt and whether any lines were left out. At least one line
    is always kept, even when it is longer than ``limit``.
    """
    lines = transcript.strip().splitlines()
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        cost = len(line) + 1
        if kept and used + cost > limit:
            break
        kept.append(line)
        used += cost
    kept.reverse()
    return "\n".join(kept), len(kept) < len(lines)


def next_page_excerpt(
    transcript: str,
    *,
    limit: int = NEIGHBOR_EXCERPT_CHARS,
) -> tuple[str, bool]:
    """Keep whole lines from the start of ``transcript`` up to ``limit`` characters.

    Returns the excerpt and whether any lines were left out. At least one line
    is always kept, even when it is longer than ``limit``.
    """
    lines = transcript.strip().splitlines()
    kept: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + 1
        if kept and used + cost > limit:
            break
        kept.append(line)
        used += cost
    return "\n".join(kept), len(kept) < len(lines)
