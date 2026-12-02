"""Prompt compilation is reused until its on-disk inputs change."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

from mudidi.llm import prompt_store
from mudidi.llm.prompt_store import PromptStore


def test_compilation_and_manifest_parsing_are_cached_until_template_changes(tmp_path: Path) -> None:
    template = tmp_path / "user.j2"
    template.write_text("Hello {{ name }}!\n")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"user": {"file": "user.j2"}}))
    store = PromptStore(manifest)
    with (
        patch.object(prompt_store._jinja_environment, "from_string", wraps=prompt_store._jinja_environment.from_string) as compile_template,
        patch.object(prompt_store, "_parse_prompt_sources", wraps=prompt_store._parse_prompt_sources) as parse_manifest,
    ):
        assert store.format("user", name="first") == "Hello first!"
        assert store.format("user", name="second") == "Hello second!"
        assert store.get("user") == "Hello {{ name }}!"
        assert compile_template.call_count == 1
        assert parse_manifest.call_count == 1
        old_stat = template.stat()
        template.write_text("Goodbye {{ name }}!\n")
        os.utime(template, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns + 1_000_000_000))
        assert store.format("user", name="third") == "Goodbye third!"
        assert store.format("user", name="fourth") == "Goodbye fourth!"
        assert compile_template.call_count == 2
        assert parse_manifest.call_count == 1


def test_manifest_reload_and_set_path_invalidate_compiled_templates(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"user": {"file": "first.j2"}}))
    (tmp_path / "first.j2").write_text("First {{ name }}")
    (tmp_path / "second.j2").write_text("Second {{ name }}")
    store = PromptStore(manifest)
    assert store.format("user", name="one") == "First one"
    manifest.write_text(json.dumps({"user": {"file": "second.j2"}}))
    assert store.format("user", name="two") == "Second two"
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"user": {"file": "first.j2"}}))
    store.set_path(other)
    assert store.format("user", name="three") == "First three"


def test_compile_stored_by_a_racing_reader_does_not_outlive_a_reload(tmp_path: Path) -> None:
    template = tmp_path / "user.j2"
    template.write_text("New {{ name }}")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"user": {"file": "user.j2"}}))
    store = PromptStore(manifest)
    assert store.format("user", name="a") == "New a"
    # A worker that read the previous definition finishes compiling after
    # another worker's reload cleared the cache, and stores the old template.
    stale_text = "Old {{ name }}"
    store._compiled_templates["user"] = (
        stale_text,
        prompt_store._jinja_environment.from_string(stale_text),
    )

    assert store.format("user", name="b") == "New b"
