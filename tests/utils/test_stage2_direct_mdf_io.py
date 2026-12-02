"""Tests for saving Pass 2 MDF and comparing it with gold."""

from __future__ import annotations

import json
from pathlib import Path

from mudidi.utils.stage2_direct_mdf_io import save_direct_mdf_outputs


def test_gold_compare_ignores_punctuation_kept_for_the_page_join(tmp_path: Path) -> None:
    gold = tmp_path / "gold.mdf.txt"
    gold.write_text("\\lx plant\n\\ge a flower\n", encoding="utf-8")
    page_mdf = "\\lx plant\n\\ge a flower."
    output_base = tmp_path / "page_1" / "page_1.tsv"
    output_base.parent.mkdir()

    result = save_direct_mdf_outputs(mdf_text=page_mdf, output_base=output_base, gold_path=gold)

    assert (tmp_path / "page_1" / "page_1.mdf.txt").read_text(encoding="utf-8") == page_mdf
    report = json.loads(Path(result["gold_compare"]).read_text(encoding="utf-8"))
    assert report["exact_block_matches"] == report["gold_records"] == 1
