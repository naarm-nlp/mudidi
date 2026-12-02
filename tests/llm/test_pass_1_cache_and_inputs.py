"""Pass 1 attachment descriptions and advisory cache provenance."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from mudidi.llm import pass_1
from mudidi.llm.prompt_store import PromptStore, default_prompts_path
from mudidi.schemas.field_cheatsheet import DictionaryMarkerCheatsheet


@pytest.mark.parametrize("kind", ["single", "multi"])
@pytest.mark.parametrize("has_intro", [False, True])
def test_discovery_describes_only_attached_pages(tmp_path: Path, kind: str, has_intro: bool) -> None:
    page = tmp_path / "page.png"
    page.write_bytes(b"page")
    intro = [page] if has_intro else []
    store = PromptStore(default_prompts_path())
    with (
        patch.object(pass_1, "get_prompt_store", return_value=store),
        patch.object(pass_1, "_page_content_part", return_value={"type": "image_url"}),
        patch.object(pass_1, "complete_with_usage", return_value=('{"markers": [], "rules": []}', {})) as complete,
    ):
        if kind == "single":
            pass_1.discover_field_cheatsheet(
                transcription="sample text", sample_image=page, intro_images=intro, model="test"
            )
        else:
            pass_1.discover_field_cheatsheet_multi(
                samples=[("a", "first", page), ("b", "second", page)], intro_images=intro, model="test"
            )
    content = complete.call_args.kwargs["messages"][1]["content"]
    text = content[0]["text"]
    sample_description = "One sample dictionary page" if kind == "single" else "Several sample dictionary pages"
    if has_intro:
        assert "1. Introduction pages (attached below as images or PDF documents)." in text
        assert f"2. {sample_description}" in text
        assert "Reference attachments (introduction and sample dictionary images) follow" in text
    else:
        assert "Introduction pages" not in text
        assert "introduction and sample" not in text
        assert f"1. {sample_description}" in text
        assert "Reference attachments (sample dictionary images) follow" in text
    assert len(content) == 1 + (1 if kind == "single" else 2) + int(has_intro)


@pytest.mark.parametrize(
    ("kind", "expected_digest"),
    [
        ("single", "2f47d8ee0d1676fb7b64e871b1d92e193e84a8b40375c438ac08359b110c8b86"),
        ("multi", "9d2f7cfe10fff7042b12a2b47b3f17e2f2d5134e130e4674768393f43f85757f"),
    ],
)
def test_intro_prompt_matches_original_benchmark_bytes(kind: str, expected_digest: str) -> None:
    # Captured from the pre-change templates, with empty optional context.
    text = PromptStore(default_prompts_path()).format(
        f"stage_2_pass_1_user_{kind}", has_intro=True, config_hint="", guides="", guides_source="",
        transcription="sample text", sample_pages_block="sample pages",
    )
    assert hashlib.sha256(text.encode()).hexdigest() == expected_digest


@pytest.mark.parametrize("multi", [False, True])
def test_discovery_records_model_sorted_stems_and_prompt_digest(tmp_path: Path, multi: bool) -> None:
    cache = tmp_path / "mdf_parsing_guide.json"
    sheet = DictionaryMarkerCheatsheet(markers=[], rules=[])
    store = PromptStore(default_prompts_path())
    with (
        patch.object(pass_1, "get_prompt_store", return_value=store),
        patch.object(pass_1, "discover_field_cheatsheet", return_value=(sheet, {})),
        patch.object(pass_1, "discover_field_cheatsheet_multi", return_value=(sheet, {})),
    ):
        pass_1.load_or_discover_parse_rules(
            cache, transcription="text", sample_image=tmp_path / "one.png", intro_images=[], model="model-a",
            multi_samples=[("z", "z text", tmp_path / "z.png"), ("a", "a text", tmp_path / "a.png")] if multi else None,
        )
        system_text = pass_1.pass_1_system_prompt()
    metadata = json.loads(cache.with_name(cache.name + ".meta.json").read_text())
    assert metadata["model"] == "model-a"
    assert metadata["sample_page_stems"] == (["a", "z"] if multi else ["one"])
    template = store.get(f"stage_2_pass_1_user_{'multi' if multi else 'single'}")
    expected = hashlib.sha256((system_text + template).encode()).hexdigest()
    assert metadata["prompt_sha256"] == expected


@pytest.mark.parametrize("field", ["model", "sample_page_stems", "prompt_sha256"])
def test_cache_provenance_changes_warn_but_keep_reviewed_guide(tmp_path: Path, caplog, field: str) -> None:
    cache = tmp_path / "mdf_parsing_guide.json"
    sheet = DictionaryMarkerCheatsheet(markers=[], rules=["Human reviewed rule"])
    cache.write_text(sheet.model_dump_json())
    provenance = {"model": "model-a", "sample_page_stems": ["a"], "prompt_sha256": "old"}
    pass_1._write_parse_rules_cache_metadata(
        cache, instruction_context=None, instruction_scope="both", **provenance
    )
    provenance[field] = {"model": "model-b", "sample_page_stems": ["b"], "prompt_sha256": "new"}[field]
    with caplog.at_level(logging.WARNING):
        pass_1._ensure_parse_rules_cache_compatible(
            cache, instruction_context=None, instruction_scope="both", force_refresh=False, **provenance
        )
        loaded, usage = pass_1.load_or_discover_parse_rules(cache)
    assert loaded.rules == ["Human reviewed rule"]
    assert usage is None
    assert len(caplog.records) == 1
    assert field in caplog.text
    assert "--overwrite" in caplog.text


def test_legacy_metadata_and_unknown_request_fields_load_silently(tmp_path: Path, caplog) -> None:
    cache = tmp_path / "mdf_parsing_guide.json"
    cache.write_text('{"markers": [], "rules": []}')
    pass_1._write_parse_rules_cache_metadata(cache, instruction_context=None, instruction_scope="both")
    with caplog.at_level(logging.WARNING):
        pass_1._ensure_parse_rules_cache_compatible(
            cache, instruction_context=None, instruction_scope="both", force_refresh=False,
            model="new", sample_page_stems=["a"], prompt_sha256="new",
        )
        pass_1.load_or_discover_parse_rules(cache)
    assert not caplog.records


def test_cache_hit_compares_current_discovery_request(tmp_path: Path, caplog) -> None:
    cache = tmp_path / "mdf_parsing_guide.json"
    cache.write_text('{"markers": [], "rules": ["Reviewed"]}')
    pass_1._write_parse_rules_cache_metadata(
        cache, instruction_context=None, instruction_scope="both", model="old", sample_page_stems=["old"],
        prompt_sha256="old",
    )
    with caplog.at_level(logging.WARNING):
        loaded, usage = pass_1.load_or_discover_parse_rules(
            cache, model="new", sample_image=tmp_path / "new.png"
        )
    assert loaded.rules == ["Reviewed"]
    assert usage is None
    for field in ("model", "sample_page_stems", "prompt_sha256"):
        assert field in caplog.text


@pytest.mark.parametrize("changed_template", ["system.j2", "user.j2"])
def test_prompt_edits_warn_without_regenerating_reviewed_guide(
    tmp_path: Path, caplog, changed_template: str
) -> None:
    (tmp_path / "system.j2").write_text("System {{ mdf_marker_reference }}")
    (tmp_path / "user.j2").write_text("Sample {{ transcription }}")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "stage_2_pass_1_system": {"file": "system.j2"},
        "stage_2_pass_1_user_single": {"file": "user.j2"},
        "mdf_marker_reference": {"prompt": "markers"},
    }))
    store = PromptStore(manifest)
    cache = tmp_path / "mdf_parsing_guide.json"
    sheet = DictionaryMarkerCheatsheet(markers=[], rules=["Reviewed"])
    request = dict(
        transcription="text", sample_image=tmp_path / "sample.png", intro_images=[], model="test"
    )
    with (
        patch.object(pass_1, "get_prompt_store", return_value=store),
        patch.object(pass_1, "discover_field_cheatsheet", return_value=(sheet, {})) as discover,
    ):
        pass_1.load_or_discover_parse_rules(cache, **request)
        with (tmp_path / changed_template).open("a") as template:
            template.write("\nNew prompt instructions")
        with caplog.at_level(logging.WARNING):
            loaded, usage = pass_1.load_or_discover_parse_rules(cache, **request)
    assert loaded.rules == ["Reviewed"]
    assert usage is None
    assert discover.call_count == 1
    assert "prompt_sha256" in caplog.text
    assert "--overwrite" in caplog.text
