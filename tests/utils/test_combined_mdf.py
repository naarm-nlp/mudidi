"""Tests for joining per-page Stage 2 MDF into one dictionary file."""

from __future__ import annotations

import json
from pathlib import Path

from mudidi.utils.combined_mdf import (
    COMBINED_MDF_FILENAME,
    COMBINED_MDF_REPORT_FILENAME,
    write_combined_mdf,
)
from mudidi.evaluation.stage2.mdf_parser import parse_mdf


def _write_page(stage2_root: Path, stem: str, text: str) -> None:
    page_dir = stage2_root / stem
    page_dir.mkdir(parents=True)
    (page_dir / f"{stem}.mdf.txt").write_text(text, encoding="utf-8")


def test_continuation_page_joins_the_previous_pages_last_entry(tmp_path: Path) -> None:
    stage2 = tmp_path / "stage-2"
    _write_page(stage2, "page_10", "\\lx alo\n\\ge water\n")
    _write_page(stage2, "page_9", "\\lx ala\n\\ge fish\n")
    _write_page(stage2, "page_11", "\\se alo nu\n\\ge rain\n\n\\lx amu\n\\ge dog\n")

    report = write_combined_mdf(stage2, tmp_path)

    assert (tmp_path / COMBINED_MDF_FILENAME).read_text(encoding="utf-8") == (
        "\\lx ala\n\\ge fish\n\n"
        "\\lx alo\n\\ge water\n"
        "\\se alo nu\n\\ge rain\n\n"
        "\\lx amu\n\\ge dog\n"
    )
    assert report is not None
    assert report["pages"] == ["page_9", "page_10", "page_11"]
    assert report["pages_starting_mid_entry"] == [
        {
            "page": "page_11",
            "previous_page": "page_10",
            "first_line": "\\se alo nu",
            "continues_field": False,
            "joined_to_previous_page": True,
        }
    ]
    assert json.loads(
        (tmp_path / COMBINED_MDF_REPORT_FILENAME).read_text(encoding="utf-8")
    ) == report


def test_unmarked_first_line_finishes_the_previous_pages_last_field(
    tmp_path: Path,
) -> None:
    # Page 15 opens with the rest of page 14's cut \gn, without a marker. Plain
    # concatenation must yield one field, which Toolbox reads as "von wegen uä".
    stage2 = tmp_path / "stage-2"
    _write_page(stage2, "page_14", "\\lx habayit\n\\ge das Haus\n\\gn von wegen\n")
    _write_page(stage2, "page_15", "uä\n\\se habayta\n\\ge nach Hause\n")

    report = write_combined_mdf(stage2, tmp_path)

    combined = (tmp_path / COMBINED_MDF_FILENAME).read_text(encoding="utf-8")
    assert combined == (
        "\\lx habayit\n\\ge das Haus\n\\gn von wegen\nuä\n"
        "\\se habayta\n\\ge nach Hause\n"
    )
    assert report is not None
    assert report["pages_starting_mid_entry"][0]["continues_field"] is True
    gn = [line for line in parse_mdf(combined)[0].lines if line.marker == "gn"]
    assert [line.value for line in gn] == ["von wegen uä"]


def test_continuation_after_a_missing_page_is_not_attached(tmp_path: Path) -> None:
    stage2 = tmp_path / "stage-2"
    _write_page(stage2, "page_5", "\\ge orphan gloss\n")
    _write_page(stage2, "page_9", "\\xe left over\n\n\\lx b\n")

    report = write_combined_mdf(stage2, tmp_path)

    assert (tmp_path / COMBINED_MDF_FILENAME).read_text(encoding="utf-8") == (
        "\\ge orphan gloss\n\n\\xe left over\n\n\\lx b\n"
    )
    assert report is not None
    assert [
        (item["page"], item["previous_page"], item["joined_to_previous_page"])
        for item in report["pages_starting_mid_entry"]
    ] == [("page_5", None, False), ("page_9", "page_5", False)]


def test_longer_marker_starting_with_lx_is_not_a_headword(tmp_path: Path) -> None:
    stage2 = tmp_path / "stage-2"
    _write_page(stage2, "page_1", "\\lx a\n")
    _write_page(stage2, "page_2", "\\lxx odd\n")

    report = write_combined_mdf(stage2, tmp_path)

    assert report is not None
    assert [item["page"] for item in report["pages_starting_mid_entry"]] == ["page_2"]


def test_empty_pages_are_reported_and_skipped(tmp_path: Path) -> None:
    stage2 = tmp_path / "stage-2"
    _write_page(stage2, "page_1", "\\lx a\n")
    _write_page(stage2, "page_2", "\n")

    report = write_combined_mdf(stage2, tmp_path)

    assert report is not None
    assert report["pages"] == ["page_1"]
    assert report["empty_pages"] == ["page_2"]


def test_page_without_any_mdf_marker_is_left_out(tmp_path: Path) -> None:
    stage2 = tmp_path / "stage-2"
    _write_page(stage2, "page_1", "\\lx a\n")
    _write_page(stage2, "page_2", "I can't produce MDF for this page.\n")
    _write_page(stage2, "page_3", "\\ge left over\n")

    report = write_combined_mdf(stage2, tmp_path)

    assert (tmp_path / COMBINED_MDF_FILENAME).read_text(encoding="utf-8") == (
        "\\lx a\n\n\\ge left over\n"
    )
    assert report is not None
    assert report["pages"] == ["page_1", "page_3"]
    assert report["pages_without_mdf"] == ["page_2"]
    assert report["pages_starting_mid_entry"][0]["joined_to_previous_page"] is False


def test_nothing_is_written_without_page_mdf(tmp_path: Path) -> None:
    (tmp_path / "stage-2" / "page_1").mkdir(parents=True)

    assert write_combined_mdf(tmp_path / "stage-2", tmp_path) is None
    assert write_combined_mdf(tmp_path / "missing", tmp_path) is None
    assert not (tmp_path / COMBINED_MDF_FILENAME).exists()


def test_current_run_stems_exclude_stale_pages_from_dictionary_and_report(
    tmp_path: Path,
) -> None:
    stage2 = tmp_path / "stage-2"
    _write_page(stage2, "page_1", "\\lx stale\n")
    _write_page(stage2, "page_2", "\\lx current\n")
    _write_page(stage2, "page_3", "\\ge stale continuation\n")

    report = write_combined_mdf(stage2, tmp_path, page_stems={"page_2"})

    assert (tmp_path / COMBINED_MDF_FILENAME).read_text() == "\\lx current\n"
    assert report is not None
    assert report["pages"] == ["page_2"]
    assert report["pages_starting_mid_entry"] == []
    assert "page_1" not in json.dumps(report)
    assert "page_3" not in json.dumps(report)


def test_join_normalizes_real_field_ends_but_preserves_midfield_abbreviation(
    tmp_path: Path,
) -> None:
    from mudidi.utils.mdf_export import normalize_mdf_text

    stage2 = tmp_path / "stage-2"
    for stem, raw in [
        ("page_1", "\\lx plant\n\\ge a Fl."),
        ("page_2", "with red petals.\n\\gn complete."),
        ("page_3", "\\lx next\n\\ge final."),
    ]:
        _write_page(
            stage2,
            stem,
            normalize_mdf_text(raw, preserve_final_field_punctuation=True),
        )

    write_combined_mdf(stage2, tmp_path)

    assert (tmp_path / COMBINED_MDF_FILENAME).read_text() == (
        "\\lx plant\n\\ge a Fl.\nwith red petals\n\\gn complete\n\n"
        "\\lx next\n\\ge final\n"
    )
