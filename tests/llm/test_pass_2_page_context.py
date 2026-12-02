"""Tests for the Stage 2 Pass 2 inference current- and neighbor-page blocks."""

from __future__ import annotations

from mudidi.llm.pass_2 import page_context_blocks
from mudidi.utils.page_context import NeighborPage, PageContext

COPY_BAN = "do not copy its text"
HYPHEN_EXCEPTION = "except to finish a word hyphenated across the page break"


def _page(stem: str, transcript: str = "text") -> NeighborPage:
    return NeighborPage(stem, transcript)


def _long_transcript() -> str:
    return "\n".join(f"entry {i:03d} " + "x" * 40 for i in range(100))


def test_current_page_block_names_only_the_current_page() -> None:
    blocks = page_context_blocks(
        PageContext(previous=_page("page_53"), current_stem="page_54")
    )

    current = blocks["current_page_context"]
    assert current.startswith("<current_page>\npage: page_54\n")
    assert current.endswith("</current_page>")
    assert "every dictionary line printed on this page and only those lines" in current
    assert "prior knowledge" in current

    order = blocks["page_image_order"]
    assert "CURRENT page (file page_54)" in order
    assert "The previous page is provided as a transcript excerpt only" in order
    assert "page_53" not in order


def test_image_order_note_names_only_neighbors_with_transcripts() -> None:
    first = page_context_blocks(PageContext(previous=None, current_stem="page_1"))
    last = page_context_blocks(
        PageContext(previous=None, current_stem="page_1", next=_page("page_2"))
    )
    both = page_context_blocks(
        PageContext(previous=_page("page_1"), current_stem="page_2", next=_page("page_3"))
    )
    blank_previous = page_context_blocks(
        PageContext(
            previous=_page("page_1", "  \n"), current_stem="page_2", next=_page("page_3")
        )
    )

    assert "previous" not in first["page_image_order"]
    assert "next" not in first["page_image_order"]
    assert "The next page is provided as a transcript excerpt only" in last["page_image_order"]
    assert "previous and next pages are provided as transcript excerpts" in (
        both["page_image_order"]
    )
    assert "The next page is provided as a transcript excerpt only" in (
        blank_previous["page_image_order"]
    )
    assert "previous" not in blank_previous["page_image_order"]


def test_previous_page_block_holds_the_end_of_a_long_page_as_context_only() -> None:
    block = page_context_blocks(
        PageContext(previous=_page("page_53", _long_transcript()), current_stem="page_54")
    )["previous_page_context"]

    assert block.startswith("<previous_page>\npage: page_53\n")
    assert block.endswith("</previous_page>")
    assert "only the END of the previous page" in block
    assert COPY_BAN in block
    assert HYPHEN_EXCEPTION not in block
    assert "entry 099" in block and "entry 000" not in block
    assert block.index("[... earlier lines of page_53 omitted ...]") < block.index("entry 099")


def test_previous_page_block_reports_a_whole_short_page() -> None:
    block = page_context_blocks(
        PageContext(previous=_page("page_53", "ala n. fish"), current_stem="page_54")
    )["previous_page_context"]

    assert "whole previous page" in block
    assert "omitted" not in block
    assert "<transcript>\nala n. fish\n</transcript>\n</previous_page>" in block


def test_next_page_block_holds_the_start_of_a_long_page_as_context_only() -> None:
    block = page_context_blocks(
        PageContext(previous=None, current_stem="page_54", next=_page("page_55", _long_transcript()))
    )["next_page_context"]

    assert block.startswith("<next_page>\npage: page_55\n")
    assert "only the START of the next page" in block
    assert COPY_BAN in block
    assert HYPHEN_EXCEPTION in block
    assert "entry 000" in block and "entry 099" not in block
    assert block.index("entry 000") < block.index("[... later lines of page_55 omitted ...]")


def test_missing_neighbors_render_as_none() -> None:
    blocks = page_context_blocks(PageContext(previous=None, current_stem="page_1"))

    assert blocks["previous_page_context"] == "<previous_page>\n(none)\n</previous_page>"
    assert blocks["next_page_context"] == "<next_page>\n(none)\n</next_page>"


def test_neighbor_without_transcript_is_reported_unavailable() -> None:
    for transcript in ("", " \n\t\n"):
        blocks = page_context_blocks(
            PageContext(
                previous=_page("page_1", transcript),
                current_stem="page_2",
                next=_page("page_3", transcript),
            )
        )

        for key, stem in (("previous_page_context", "page_1"), ("next_page_context", "page_3")):
            block = blocks[key]
            assert f"page: {stem}\nNo transcript is available for this page" in block
            assert "<transcript>" not in block
            assert "whole" not in block
            assert "Cross-page entry context" not in block
        assert "excerpt" not in blocks["page_image_order"]


def test_neighbor_transcripts_are_inserted_literally() -> None:
    transcript = "{{ stem }} {% if x %}\\lx a{b}"
    blocks = page_context_blocks(
        PageContext(
            previous=_page("page_1", transcript),
            current_stem="page_2",
            next=_page("page_3", transcript),
        )
    )

    assert f"<transcript>\n{transcript}\n</transcript>" in blocks["previous_page_context"]
    assert f"<transcript>\n{transcript}\n</transcript>" in blocks["next_page_context"]
