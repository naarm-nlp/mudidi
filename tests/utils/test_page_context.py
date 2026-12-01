"""Tests for neighbor-page context and transcript excerpts."""

from __future__ import annotations

from pathlib import Path

from mudidi.utils.page_context import (
    build_page_context,
    next_page_excerpt,
    previous_page_excerpt,
)


def test_build_previous_page_for_sparse_page_list(tmp_path: Path) -> None:
    pages = [
        tmp_path / "page_53.pdf",
        tmp_path / "page_54.pdf",
        tmp_path / "page_77.pdf",
    ]
    for p in pages:
        p.touch()

    ctx_53 = build_page_context(pages, 0)
    assert ctx_53.current_stem == "page_53"
    assert ctx_53.previous is None
    assert not ctx_53.has_previous

    ctx_54 = build_page_context(pages, 1, transcript_loader=lambda stem: f"text {stem}")
    assert ctx_54.previous is not None
    assert ctx_54.previous.stem == "page_53"
    assert ctx_54.previous.transcript == "text page_53"


def test_build_page_context_loads_both_neighbor_transcripts(tmp_path: Path) -> None:
    pages = [tmp_path / f"page_{n}.pdf" for n in (1, 2, 3)]
    loaded: list[str] = []

    def loader(stem: str) -> str:
        loaded.append(stem)
        return f"text {stem}"

    middle = build_page_context(pages, 1, transcript_loader=loader)
    last = build_page_context(pages, 2, transcript_loader=loader)

    assert loaded == ["page_1", "page_3", "page_2"]
    assert middle.next is not None and middle.next.transcript == "text page_3"
    assert last.next is None and not last.has_next


def test_previous_page_excerpt_keeps_whole_lines_from_the_end() -> None:
    transcript = "\n".join(f"line {i:02d}" for i in range(10))

    tail, truncated = previous_page_excerpt(transcript, limit=24)

    assert tail == "line 07\nline 08\nline 09"
    assert truncated


def test_previous_page_excerpt_keeps_short_pages_and_one_overlong_line() -> None:
    assert previous_page_excerpt("a\nb") == ("a\nb", False)
    assert previous_page_excerpt("x" * 50, limit=10) == ("x" * 50, False)


def test_next_page_excerpt_keeps_whole_lines_from_the_start() -> None:
    transcript = "\n".join(f"line {i:02d}" for i in range(10))

    assert next_page_excerpt(transcript, limit=24) == ("line 00\nline 01\nline 02", True)
    assert next_page_excerpt("x" * 50, limit=10) == ("x" * 50, False)
