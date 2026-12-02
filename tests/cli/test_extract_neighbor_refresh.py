from pathlib import Path

import pytest

from mudidi.cli import extract
from mudidi.schemas.extraction_result import ExtractionResult


@pytest.mark.parametrize("batch_size", [1, 3])
def test_overwrite_all_uses_new_neighbor_transcripts(tmp_path, monkeypatch, batch_size):
    pages = tmp_path / "pages"
    pages.mkdir()
    output = tmp_path / "output"
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c6360f8cfc000000301010018dd8db40000000049454e44ae426082"
    )
    for number in range(1, 4):
        stem = f"page_{number}"
        (pages / f"{stem}.png").write_bytes(png)
        stage1 = output / "stage-1" / stem
        stage1.mkdir(parents=True)
        (stage1 / f"{stem}_stage1_flat.txt").write_text(f"OLD {stem}")
    stale = output / "stage-2" / "page_99"
    stale.mkdir(parents=True)
    (stale / "page_99.mdf.txt").write_text("\\lx stale\n")
    received = {}

    class FakeStrategy:
        def extract(self, ocr, image_path, *, page_number, **kwargs):
            stem = Path(image_path).stem
            if kwargs["run_stage"] == "1":
                assert "page_context" not in kwargs
                Path(kwargs["stage1_output_path"]).write_text(f"NEW {stem}")
            else:
                context = kwargs["page_context"]
                received[stem] = context
            return ExtractionResult(
                page_number=page_number, source_file=image_path, mdf_text=f"\\lx {stem}"
            )

    monkeypatch.setattr(extract, "_build_strategy", lambda *args, **kwargs: FakeStrategy())
    monkeypatch.setattr("sys.argv", [
        "mudidi-extract", "--input-image", str(pages), "--output", str(output),
        "--strategy", "two_stage", "--stage", "all", "--overwrite",
        "--stage1-mode", "flat", "--no-alphabet",
        "--batch-size", str(batch_size), "--model", "gemini/gemini-2.5-flash",
    ])

    assert extract.main() == 0

    assert set(received) == {"page_1", "page_2", "page_3"}
    assert received["page_2"].previous.transcript == "NEW page_1"
    assert received["page_2"].next.transcript == "NEW page_3"
    for context in received.values():
        for neighbor in (context.previous, context.next):
            if neighbor is not None:
                assert neighbor.transcript == f"NEW {neighbor.stem}"
    assert "stale" not in (output / "dictionary.mdf.txt").read_text()
