import logging

import pytest

from mudidi.extraction.llm_two_stage import TwoStageLLMExtraction, _private_use_codepoints
from mudidi.schemas.ocr_result import OCRPageResult


def test_private_use_detection_covers_all_planes_without_duplicates():
    assert _private_use_codepoints("a\ue000\uf8ff\U000f0000\U0010fffd\ue000😀") == [
        "U+E000", "U+F8FF", "U+F0000", "U+10FFFD",
    ]
    assert _private_use_codepoints("plain text\U000ffffe") == []


@pytest.mark.parametrize("agentic", [False, True])
def test_saved_flat_transcription_warns_without_changing_private_use_text(
    tmp_path, monkeypatch, caplog, agentic
):
    strategy = TwoStageLLMExtraction(stage1_mode="flat", stage1_agentic=agentic)
    initial = "original \ue000"
    final = "rewritten \U00100000" if agentic else initial
    monkeypatch.setattr(strategy, "_stage1_transcribe", lambda *args: (initial, "{}", {}, []))
    if agentic:
        monkeypatch.setattr(strategy, "_run_stage1_agentic_loop", lambda **kwargs: (final, {}))
    image = tmp_path / "page_7.png"
    target = tmp_path / "page_7_stage1_flat.txt"
    ocr = OCRPageResult(source_image=str(image), backend="test", raw_text="")

    with caplog.at_level(logging.WARNING, logger="mudidi.extraction.llm_two_stage"):
        strategy.extract(ocr, str(image), run_stage="1", stage1_output_path=str(target))

    assert target.read_text() == final
    assert "page_7" in caplog.text
    assert ("U+100000" if agentic else "U+E000") in caplog.text
