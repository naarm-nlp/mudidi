from types import SimpleNamespace

import pytest

from mudidi.llm.pass_2 import extract_direct_mdf
from mudidi.utils.page_context import NeighborPage, PageContext

_MIDDLE_PAGE = PageContext(
    previous=None, current_stem="page_1", next=NeighborPage("page_2", "next text")
)
_LAST_PAGE = PageContext(previous=NeighborPage("page_0", "previous text"), current_stem="page_1")


@pytest.mark.parametrize(
    ("mode", "page_context", "expected"),
    [
        ("inference", _MIDDLE_PAGE, "\\lx plant\n\\ge a Fl."),
        ("inference", _LAST_PAGE, "\\lx plant\n\\ge a Fl"),
        ("inference", None, "\\lx plant\n\\ge a Fl"),
        ("benchmark", _MIDDLE_PAGE, "\\lx plant\n\\ge a Fl"),
        ("benchmark", None, "\\lx plant\n\\ge a Fl"),
    ],
)
def test_pass2_keeps_page_final_punctuation_only_when_a_next_page_may_continue_it(
    tmp_path, monkeypatch, mode, page_context, expected
):
    page = tmp_path / "page_1.png"
    page.write_bytes(bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c6360f8cfc000000301010018dd8db40000000049454e44ae426082"
    ))
    raw = "```mdf\n\\lx plant.\n\\ge a <i>Fl.</i>\n```"
    monkeypatch.setattr("mudidi.llm.pass_2.llm.complete_with_usage", lambda **kwargs: (raw, {}))

    text, returned_raw, _, _ = extract_direct_mdf(
        transcription="plant a Fl.", image_path=str(page),
        field_map=SimpleNamespace(format_prompt_block=lambda: "\\lx headword\n\\ge gloss"),
        model="test-model", reasoning_effort="low", prompt_cache="off", mode=mode,
        page_context=page_context,
    )

    assert text == expected
    assert returned_raw == raw
