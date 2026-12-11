"""
Pass 1: discover which MDF markers this dictionary uses.

Output is a compact marker list plus structure rules. Cached per Stage 2
experiment as ``outputs/stage-2/<experiment>/mdf_parsing_guide.json``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from mudidi.config.prompt_cache import MediaReferenceMode
from mudidi.llm.client import complete_with_usage
from mudidi.llm.prompt_store import get_prompt_store
from mudidi.paths import MDF_PARSING_GUIDE_FILENAME
from mudidi.schemas.dictionary_languages import DictionaryLanguagesConfig
from mudidi.schemas.dictionary_profile import DictionaryProfile
from mudidi.schemas.field_cheatsheet import DictionaryMarkerCheatsheet
from mudidi.llm.subscriptions import SubscriptionBackend, SubscriptionRuntime
from mudidi.utils.image import file_content_part, image_data_url, mime_type_for_path
from mudidi.utils.parse_rules_pages import format_sample_pages_block
from mudidi.instructions import (
    PreparedInstructionContext,
    instruction_identity_projection,
)

logger = logging.getLogger(__name__)


def find_parse_rules_path(directory: Path) -> Path:
    """Return the canonical MDF parsing-guide path."""

    return directory / MDF_PARSING_GUIDE_FILENAME


def pass_1_system_prompt(*, mdf_manual: bool = False) -> str:
    """Pass 1 field-discovery system prompt, optionally with the bundled MDF manual."""
    store = get_prompt_store()
    return store.format(
        "stage_2_pass_1_system",
        mdf_marker_reference=store.get("mdf_marker_reference"),
        mdf_reference_manual=store.get("mdf_reference_manual") if mdf_manual else "",
    )


_INVALID_JSON_ESCAPE = re.compile(r'(?<!\\)\\(?!["\\/bfnrtu])')


def _extract_json_object(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in field discovery response.")
    payload = text[start : end + 1]
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        # MDF markers such as \lx are often written into JSON strings with a
        # single backslash, which is not a valid JSON escape. Double those
        # backslashes and parse again.
        return json.loads(_INVALID_JSON_ESCAPE.sub(r"\\\\", payload))


def _config_hint(
    languages_config: Optional[DictionaryLanguagesConfig],
    dictionary_profile: Optional[DictionaryProfile] = None,
) -> str:
    if dictionary_profile is not None:
        return dictionary_profile.pass1_config_hint()
    if languages_config is None:
        return ""
    return languages_config.pass1_config_hint()


def _page_content_part(
    path: Path,
    *,
    media_reference: MediaReferenceMode = "auto",
) -> dict:
    """Build a valid multimodal content part for an image or PDF page."""
    mime_type = mime_type_for_path(str(path))
    if mime_type == "application/pdf":
        return file_content_part(
            str(path),
            mime_type=mime_type,
            media_reference=media_reference,
        )
    return {
        "type": "image_url",
        "image_url": {"url": image_data_url(str(path), mime_type)},
    }


def _instruction_prompt_values(
    instruction_context: PreparedInstructionContext | None,
    guides: str,
) -> tuple[str, str]:
    if instruction_context is None:
        return guides, ""
    return instruction_context.text, instruction_context.metadata.original_filename or ""




def discover_field_cheatsheet(
    *,
    transcription: str,
    sample_image: Path,
    intro_images: List[Path],
    model: str,
    reasoning_effort: str = "high",
    languages_config: Optional[DictionaryLanguagesConfig] = None,
    dictionary_profile: Optional[DictionaryProfile] = None,
    media_reference: MediaReferenceMode = "auto",
    guides: str = "",
    instruction_context: PreparedInstructionContext | None = None,
    mdf_manual: bool = False,
    backend: SubscriptionBackend | SubscriptionRuntime | None = None,
) -> Tuple[DictionaryMarkerCheatsheet, Dict[str, Any]]:
    """Pass 1: discover markers + rules for this dictionary."""
    guide_text, guide_source = _instruction_prompt_values(instruction_context, guides)
    user_text = get_prompt_store().format(
        "stage_2_pass_1_user_single",
        has_intro=bool(intro_images),
        transcription=transcription.strip(),
        config_hint=_config_hint(languages_config, dictionary_profile),
        guides=guide_text,
        guides_source=guide_source,
    )
    content: list[dict] = [{"type": "text", "text": user_text}]
    if instruction_context is not None:
        content.extend(
            instruction_context.content_parts(model, stage_label="Stage 2 Pass 1")
        )
    for intro_img in intro_images:
        content.append(_page_content_part(intro_img, media_reference=media_reference))
    content.append(_page_content_part(sample_image, media_reference=media_reference))
    messages = [
        {"role": "system", "content": pass_1_system_prompt(mdf_manual=mdf_manual)},
        {"role": "user", "content": content},
    ]
    completion_kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "reasoning_effort": reasoning_effort,  # type: ignore[arg-type]
    }
    if backend is not None:
        completion_kwargs["backend"] = backend
    raw, usage = complete_with_usage(**completion_kwargs)
    data = _extract_json_object(raw)
    sheet = DictionaryMarkerCheatsheet.model_validate(data)
    return sheet, usage

def discover_field_cheatsheet_multi(
    *,
    samples: Sequence[tuple[str, str, Path]],
    intro_images: List[Path],
    model: str,
    reasoning_effort: str = "high",
    languages_config: Optional[DictionaryLanguagesConfig] = None,
    dictionary_profile: Optional[DictionaryProfile] = None,
    media_reference: MediaReferenceMode = "auto",
    guides: str = "",
    instruction_context: PreparedInstructionContext | None = None,
    mdf_manual: bool = False,
    backend: SubscriptionBackend | SubscriptionRuntime | None = None,
) -> Tuple[DictionaryMarkerCheatsheet, Dict[str, Any]]:
    if len(samples) < 2:
        raise ValueError("discover_field_cheatsheet_multi requires at least two samples.")

    guide_text, guide_source = _instruction_prompt_values(instruction_context, guides)
    sample_pages_block = format_sample_pages_block(
        [(stem, transcription) for stem, transcription, _ in samples]
    )
    user_text = get_prompt_store().format(
        "stage_2_pass_1_user_multi",
        has_intro=bool(intro_images),
        config_hint=_config_hint(languages_config, dictionary_profile),
        sample_pages_block=sample_pages_block,
        guides=guide_text,
        guides_source=guide_source,
    )
    content: list[dict] = [{"type": "text", "text": user_text}]
    if instruction_context is not None:
        content.extend(
            instruction_context.content_parts(model, stage_label="Stage 2 Pass 1")
        )
    for intro_img in intro_images:
        content.append(_page_content_part(intro_img, media_reference=media_reference))
    for stem, _transcription, sample_image in samples:
        content.append(_page_content_part(sample_image, media_reference=media_reference))
    messages = [
        {"role": "system", "content": pass_1_system_prompt(mdf_manual=mdf_manual)},
        {"role": "user", "content": content},
    ]
    sample_names = ", ".join(stem for stem, _, _ in samples)
    logger.info(
        "Pass 1 multi-sample field discovery: model=%s samples=[%s]",
        model,
        sample_names,
    )
    completion_kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "reasoning_effort": reasoning_effort,  # type: ignore[arg-type]
    }
    if backend is not None:
        completion_kwargs["backend"] = backend
    raw, usage = complete_with_usage(**completion_kwargs)
    data = _extract_json_object(raw)
    sheet = DictionaryMarkerCheatsheet.model_validate(data)
    return sheet, usage


def _parse_rules_cache_metadata_path(cache_path: Path) -> Path:
    return cache_path.with_name(cache_path.name + ".meta.json")


def _empty_instruction_manifest() -> dict[str, object]:
    return {
        "source_path": None,
        "kind": "none",
        "original_filename": None,
        "byte_count": 0,
        "sha256": None,
        "pdf_page_count": None,
        "selected_pages": [],
        "selected_path": None,
        "selected_sha256": None,
    }


def _parse_rules_cache_identity(
    instruction_context: PreparedInstructionContext | None,
    instruction_scope: str,
    mdf_manual: bool = False,
    *,
    model: str | None = None,
    sample_page_stems: Sequence[str] | None = None,
    prompt_sha256: str | None = None,
) -> dict[str, object]:
    entry = (
        instruction_context.manifest_entry(scope=instruction_scope)
        if instruction_context is not None
        else _empty_instruction_manifest()
    )
    identity = {
        "scope": instruction_scope,
        "instruction": instruction_identity_projection(
            entry,
            default_scope=instruction_scope,
        ),
        "mdf_manual": mdf_manual,
    }
    # Discovery provenance is advisory: reviewed guides remain reusable.
    if model is not None:
        identity["model"] = model
    if sample_page_stems is not None:
        identity["sample_page_stems"] = sorted(sample_page_stems)
    if prompt_sha256 is not None:
        identity["prompt_sha256"] = prompt_sha256
    return identity




def _normalized_parse_rules_cache_identity(
    value: object,
    instruction_scope: str,
) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    instruction = value.get("instruction")
    if not isinstance(instruction, dict):
        return None
    return {
        "scope": value.get("scope"),
        "instruction": instruction_identity_projection(
            instruction,
            default_scope=instruction_scope,
        ),
        "mdf_manual": value.get("mdf_manual", False) is True,
    }
def _write_parse_rules_cache_metadata(
    cache_path: Path,
    *,
    instruction_context: PreparedInstructionContext | None,
    instruction_scope: str,
    mdf_manual: bool = False,
    model: str | None = None,
    sample_page_stems: Sequence[str] | None = None,
    prompt_sha256: str | None = None,
) -> None:
    metadata_path = _parse_rules_cache_metadata_path(cache_path)
    metadata_path.write_text(
        json.dumps(
            _parse_rules_cache_identity(
                instruction_context, instruction_scope, mdf_manual,
                model=model, sample_page_stems=sample_page_stems, prompt_sha256=prompt_sha256,
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _ensure_parse_rules_cache_compatible(
    cache_path: Path,
    *,
    instruction_context: PreparedInstructionContext | None,
    instruction_scope: str,
    force_refresh: bool,
    mdf_manual: bool = False,
    model: str | None = None,
    sample_page_stems: Sequence[str] | None = None,
    prompt_sha256: str | None = None,
) -> None:
    metadata_path = _parse_rules_cache_metadata_path(cache_path)
    if force_refresh or not cache_path.is_file():
        return
    expected = _parse_rules_cache_identity(
        instruction_context, instruction_scope, mdf_manual,
        model=model, sample_page_stems=sample_page_stems, prompt_sha256=prompt_sha256,
    )
    if not metadata_path.is_file():
        if (
            expected["instruction"]["kind"] == "none"
            and instruction_scope == "both"
            and not mdf_manual
        ):
            return
        raise ValueError(
            f"Instruction metadata for cached parse rules is unavailable at {cache_path}; "
            "pass --overwrite before reuse."
        )
    try:
        actual = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"Cached parse-rule metadata is unreadable at {metadata_path}; "
            "pass --overwrite before reuse."
        ) from exc
    actual_identity = _normalized_parse_rules_cache_identity(
        actual,
        instruction_scope,
    )
    if actual_identity != _normalized_parse_rules_cache_identity(expected, instruction_scope):
        raise ValueError(
            "Instruction attachment or MDF manual settings changed for cached parse "
            "rules; pass --overwrite before reuse."
        )
    changed_fields = [
        field
        for field in ("model", "sample_page_stems", "prompt_sha256")
        if field in actual and field in expected and actual[field] != expected[field]
    ]
    if changed_fields:
        logger.warning(
            "Cached Pass 1 guide provenance changed (%s) at %s; reusing the existing "
            "guide. --overwrite regenerates the guide.",
            ", ".join(changed_fields),
            cache_path,
        )


def load_parse_rules_file(path: Path) -> DictionaryMarkerCheatsheet:
    """Load user-supplied parse rules and validate schema."""
    if not path.is_file():
        raise FileNotFoundError(f"Parse rules file not found: {path}")
    logger.info("Loading parse rules file: %s", path)
    return DictionaryMarkerCheatsheet.model_validate_json(path.read_text(encoding="utf-8"))


def gold_parse_rules_path(entry_dir: Path) -> Path:
    """Resolve human-authored parse rules from HF dataset or legacy layout."""
    dataset_gold_dir = entry_dir / "Stage 2 Gold Cheat Sheet"
    if dataset_gold_dir.is_dir():
        dataset_candidate = find_parse_rules_path(dataset_gold_dir)
        if dataset_candidate.is_file():
            return dataset_candidate
    gold_dir = entry_dir / "outputs" / "stage-2-gold"
    return find_parse_rules_path(gold_dir)


def load_gold_parse_rules(entry_dir: Path) -> DictionaryMarkerCheatsheet:
    """Load gold Pass-1 parse rules for a dictionary entry."""
    path = gold_parse_rules_path(entry_dir)
    if not path.is_file():
        raise FileNotFoundError(
            f"Gold parse rules not found under {entry_dir / 'Stage 2 Gold Cheat Sheet'} "
            f"or {entry_dir / 'outputs' / 'stage-2-gold'} "
            f"(expected {MDF_PARSING_GUIDE_FILENAME})"
        )
    logger.info("Loading gold parse rules: %s", path)
    return DictionaryMarkerCheatsheet.model_validate_json(path.read_text(encoding="utf-8"))


def load_or_discover_parse_rules(
    cache_path: Path,
    *,
    force_refresh: bool = False,
    parse_rules_file: Path | None = None,
    multi_samples: Sequence[tuple[str, str, Path]] | None = None,
    instruction_context: PreparedInstructionContext | None = None,
    instruction_scope: str = "both",
    mdf_manual: bool = False,
    transcription: str | None = None,
    sample_image: Path | None = None,
    intro_images: List[Path] | None = None,
    model: str | None = None,
    reasoning_effort: str = "high",
    languages_config: Optional[DictionaryLanguagesConfig] = None,
    dictionary_profile: Optional[DictionaryProfile] = None,
    media_reference: MediaReferenceMode = "auto",
    guides: str = "",
    backend: SubscriptionBackend | SubscriptionRuntime | None = None,
) -> Tuple[DictionaryMarkerCheatsheet, Optional[Dict[str, Any]]]:
    """Load cached parse rules, a user file, or run Pass 1 discovery."""
    sample_page_stems: list[str] | None = None
    prompt_sha256: str | None = None
    if multi_samples is not None and len(multi_samples) > 1:
        sample_page_stems = sorted(stem for stem, _, _ in multi_samples)
        user_prompt_id = "stage_2_pass_1_user_multi"
    elif sample_image is not None:
        sample_page_stems = [sample_image.stem]
        user_prompt_id = "stage_2_pass_1_user_single"
    if sample_page_stems is not None:
        prompt_text = pass_1_system_prompt(mdf_manual=mdf_manual) + get_prompt_store().get(user_prompt_id)
        prompt_sha256 = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
    read_path = find_parse_rules_path(cache_path.parent)
    _ensure_parse_rules_cache_compatible(
        read_path,
        instruction_context=instruction_context,
        instruction_scope=instruction_scope,
        mdf_manual=mdf_manual,
        force_refresh=force_refresh,
        model=model,
        sample_page_stems=sample_page_stems,
        prompt_sha256=prompt_sha256,
    )
    if read_path.is_file() and not force_refresh and parse_rules_file is None:
        logger.info("Loading cached parse rules: %s", read_path)
        return (
            DictionaryMarkerCheatsheet.model_validate_json(
                read_path.read_text(encoding="utf-8")
            ),
            None,
        )

    usage: Optional[Dict[str, Any]] = None
    if parse_rules_file is not None:
        sheet = load_parse_rules_file(parse_rules_file)
    elif multi_samples is not None and len(multi_samples) > 1:
        if model is None:
            raise TypeError("Multi-sample parse-rules discovery requires model.")
        sheet, usage = discover_field_cheatsheet_multi(
            samples=multi_samples,
            intro_images=intro_images or [],
            model=model,
            reasoning_effort=reasoning_effort,
            languages_config=languages_config,
            dictionary_profile=dictionary_profile,
            media_reference=media_reference,
            guides=guides,
            instruction_context=instruction_context,
            mdf_manual=mdf_manual,
            backend=backend,
        )
    else:
        if (
            transcription is None
            or sample_image is None
            or intro_images is None
            or model is None
        ):
            missing = [
                name
                for name, value in (
                    ("transcription", transcription),
                    ("sample_image", sample_image),
                    ("intro_images", intro_images),
                    ("model", model),
                )
                if value is None
            ]
            raise TypeError(
                "Single-sample parse-rules discovery requires "
                + ", ".join(missing)
                + "."
            )
        sheet, usage = discover_field_cheatsheet(
            transcription=transcription,
            sample_image=sample_image,
            intro_images=intro_images,
            model=model,
            reasoning_effort=reasoning_effort,
            languages_config=languages_config,
            dictionary_profile=dictionary_profile,
            media_reference=media_reference,
            guides=guides,
            instruction_context=instruction_context,
            mdf_manual=mdf_manual,
            backend=backend,
        )

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(sheet.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    _write_parse_rules_cache_metadata(
        cache_path,
        instruction_context=instruction_context,
        instruction_scope=instruction_scope,
        mdf_manual=mdf_manual,
        model=model,
        sample_page_stems=sample_page_stems,
        prompt_sha256=prompt_sha256,
    )
    logger.info("Saved parse rules → %s", cache_path)
    return sheet, usage
