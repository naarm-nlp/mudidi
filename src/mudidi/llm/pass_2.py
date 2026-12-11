"""
Pass 2: direct page transcription → Toolbox MDF text using a field profile.

Used by ``TwoStageLLMExtraction`` for Stage 2 MDF output.
"""

from __future__ import annotations

import re
import json
import hashlib
from dataclasses import dataclass
from typing import Callable, Optional

from mudidi.config.prompt_cache import PromptCacheMode
from mudidi.config.run_config import PromptMode
from mudidi.llm import client as llm
from mudidi.llm.prompt_mode import prompt_id_for_mode
from mudidi.llm.subscriptions import SubscriptionBackend, SubscriptionRuntime
from mudidi.llm.prompt_store import get_prompt_store
from mudidi.schemas.field_map import FieldMapPrompt
from mudidi.utils.image import image_data_url, mime_type_for_path
from mudidi.utils.mdf_export import normalize_mdf_text
from mudidi.instructions import (
    PreparedInstructionContext,
    instruction_identity_projection,
)
from mudidi.llm.prompts import page_boundary_rules_prompt
from mudidi.utils.page_context import (
    NeighborPage,
    PageContext,
    next_page_excerpt,
    previous_page_excerpt,
)

_TRANSCRIPTION_SPLIT_MARKER = "__MUDIDI_TRANSCRIPTION_PLACEHOLDER__"
_TRANSCRIPTION_OPEN_TAG = "<transcription>\n"


@dataclass(frozen=True)
class DirectMdfPrompt:
    """Built Pass 2 messages plus the static text used for cache-keying."""

    messages: list[dict]
    static_text: str


def direct_mdf_system_prompt(mode: PromptMode = "benchmark") -> str:
    """Pass 2 direct MDF system prompt."""
    store = get_prompt_store()
    prompt_id = prompt_id_for_mode("stage_2_pass_2_system", mode)
    if mode == "inference":
        return store.format(
            prompt_id,
            page_boundary_rules=page_boundary_rules_prompt(),
        )
    return store.get(prompt_id)


def strip_markdown_fences(text: str) -> str:
    """Remove optional markdown code fences from model output."""
    text = text.strip()
    fence = re.search(r"```(?:mdf|text)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


def _neighbor_excerpt(
    page: NeighborPage | None,
    excerpt: Callable[[str], tuple[str, bool]],
) -> tuple[str, bool]:
    """Excerpt of a neighbor transcript; empty when the page or its text is missing."""
    if page is None:
        return "", False
    return excerpt(page.transcript)


def page_context_blocks(page_context: PageContext) -> dict[str, str]:
    """Render the inference user message's current- and neighbor-page blocks."""
    store = get_prompt_store()
    previous, following = page_context.previous, page_context.next
    previous_text, previous_truncated = _neighbor_excerpt(previous, previous_page_excerpt)
    next_text, next_truncated = _neighbor_excerpt(following, next_page_excerpt)
    return {
        "current_page_context": store.format(
            "stage_2_pass_2_current_page",
            current_stem=page_context.current_stem,
        ),
        "previous_page_context": store.format(
            "stage_2_pass_2_previous_page",
            stem=previous.stem if previous is not None else None,
            excerpt=previous_text,
            truncated=previous_truncated,
        ),
        "next_page_context": store.format(
            "stage_2_pass_2_next_page",
            stem=following.stem if following is not None else None,
            excerpt=next_text,
            truncated=next_truncated,
        ),
        "page_image_order": store.format(
            "stage_2_pass_2_page_image_order",
            current_stem=page_context.current_stem,
            has_previous=bool(previous_text),
            has_next=bool(next_text),
        ),
    }


def _neighbor_format_kwargs(
    mode: PromptMode,
    page_context: PageContext | None,
) -> dict[str, str]:
    if mode != "inference" or page_context is None:
        return {
            "current_page_context": "",
            "previous_page_context": "",
            "next_page_context": "",
            "page_image_order": "",
        }
    return page_context_blocks(page_context)


def _render_direct_mdf_user_parts(
    *,
    transcription: str,
    field_map: FieldMapPrompt,
    guides: str,
    guides_source: str,
    mode: PromptMode,
    page_context: PageContext | None,
) -> tuple[str, str]:
    """Render the existing Pass 2 user template, split at transcription."""
    user_prompt_id = prompt_id_for_mode("stage_2_pass_2_user", mode)
    neighbor_kwargs = _neighbor_format_kwargs(mode, page_context)
    rendered = get_prompt_store().format(
        user_prompt_id,
        transcription=_TRANSCRIPTION_SPLIT_MARKER,
        field_block=field_map.format_prompt_block(),
        guides=guides,
        guides_source=guides_source,
        **neighbor_kwargs,
    )
    before, marker, after = rendered.partition(_TRANSCRIPTION_SPLIT_MARKER)
    if not marker:
        raise ValueError(
            f"Prompt {user_prompt_id!r} must include the {{transcription}} placeholder."
        )
    if not before.endswith(_TRANSCRIPTION_OPEN_TAG):
        raise ValueError(
            f"Prompt {user_prompt_id!r} must end the static prefix with "
            f"{_TRANSCRIPTION_OPEN_TAG!r} before {{transcription}}."
        )
    static_text = before[: -len(_TRANSCRIPTION_OPEN_TAG)].rstrip()
    dynamic_text = (
        _TRANSCRIPTION_OPEN_TAG
        + transcription.strip()
        + after
    ).strip()
    return static_text, dynamic_text


def _mark_static_cache_boundary(
    content: list[dict],
    prompt_cache: PromptCacheMode,
) -> list[dict]:
    """Mark the end of the static prefix as a litellm cache boundary."""
    if prompt_cache == "off" or not content:
        return [*content]
    return [*content[:-1], {**content[-1], "cache_control": {"type": "ephemeral"}}]


def _stage2_prompt_cache_key(
    *,
    model: str,
    static_text: str,
    prompt_cache_key: Optional[str],
    instruction_context: PreparedInstructionContext | None = None,
    instruction_scope: str = "both",
) -> str:
    """Build a stable key including all applicable instruction identity metadata."""
    instruction_entry = (
        instruction_context.manifest_entry(scope=instruction_scope)
        if instruction_context is not None
        else None
    )
    instruction_identity = instruction_identity_projection(
        instruction_entry,
        default_scope=instruction_scope,
    )
    digest_input = "\n".join(
        [
            model,
            static_text,
            json.dumps(instruction_identity, sort_keys=True, ensure_ascii=False),
        ]
    )
    digest = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:16]
    prefix = prompt_cache_key or "mudidi-stage2-pass2"
    return f"{prefix}-{digest}"


def build_direct_mdf_prompt(
    *,
    transcription: str,
    image_path: str,
    field_map: FieldMapPrompt,
    model: str,
    guides: str = "",
    mode: PromptMode = "benchmark",
    page_context: PageContext | None = None,
    prompt_cache: PromptCacheMode = "auto",
    instruction_context: PreparedInstructionContext | None = None,
    instruction_scope: str = "both",
) -> DirectMdfPrompt:
    """Build LLM messages and cache-key source text for Pass 2 extraction."""
    guide_text = instruction_context.text if instruction_context is not None else guides
    guide_source = (
        instruction_context.metadata.original_filename
        if instruction_context is not None
        else ""
    ) or ""
    static_text, dynamic_text = _render_direct_mdf_user_parts(
        transcription=transcription,
        field_map=field_map,
        guides=guide_text,
        guides_source=guide_source,
        mode=mode,
        page_context=page_context,
    )
    instruction_parts = (
        instruction_context.content_parts(model, stage_label="Stage 2 Pass 2")
        if instruction_context is not None
        else []
    )
    mime = mime_type_for_path(image_path)
    # Neighbor pages reach the model as transcript excerpts only; the current
    # page is the single page image, always the last content part.
    dynamic_content: list[dict] = [
        {"type": "text", "text": dynamic_text},
        {"type": "image_url", "image_url": {"url": image_data_url(image_path, mime)}},
    ]
    system_message = {"role": "system", "content": direct_mdf_system_prompt(mode=mode)}
    use_explicit_cache = (
        prompt_cache != "off" and llm.supports_explicit_cache_control(model)
    )
    if not use_explicit_cache:
        # Same order as the cached layout, in a single user turn.
        user_content = [
            {"type": "text", "text": static_text},
            *instruction_parts,
            *dynamic_content,
        ]
        messages = [system_message, {"role": "user", "content": user_content}]
    else:
        static_content = _mark_static_cache_boundary(
            [{"type": "text", "text": static_text}, *instruction_parts],
            prompt_cache,
        )
        messages = [
            system_message,
            {"role": "user", "content": static_content},
            {"role": "user", "content": dynamic_content},
        ]
    return DirectMdfPrompt(messages=messages, static_text=static_text)


def extract_direct_mdf(
    *,
    transcription: str,
    image_path: str,
    field_map: FieldMapPrompt,
    model: str,
    reasoning_effort: str,
    guides: str = "",
    mode: PromptMode = "benchmark",
    page_context: PageContext | None = None,
    prompt_cache: PromptCacheMode = "auto",
    prompt_cache_key: Optional[str] = None,
    instruction_context: PreparedInstructionContext | None = None,
    instruction_scope: str = "both",
    backend: SubscriptionBackend | SubscriptionRuntime | None = None,
) -> tuple[str, str, dict, list]:
    """
    Run Pass 2 direct MDF extraction.

    Returns:
        (mdf_text, raw_response, usage_dict, sanitized_messages)
    """
    prompt = build_direct_mdf_prompt(
        transcription=transcription,
        image_path=image_path,
        field_map=field_map,
        model=model,
        guides=guides,
        mode=mode,
        page_context=page_context,
        prompt_cache=prompt_cache,
        instruction_context=instruction_context,
        instruction_scope=instruction_scope,
    )
    messages = prompt.messages
    effective_cache_key = None
    if prompt_cache != "off" and llm.supports_prompt_cache_key(model):
        effective_cache_key = _stage2_prompt_cache_key(
            model=model,
            static_text=prompt.static_text,
            prompt_cache_key=prompt_cache_key,
            instruction_context=instruction_context,
            instruction_scope=instruction_scope,
        )
    completion_kwargs: dict[str, object] = {
        "model": model,
        "messages": messages,
        "reasoning_effort": reasoning_effort,
        "prompt_cache_key": effective_cache_key,
    }
    if backend is not None:
        completion_kwargs["backend"] = backend
    raw, usage = llm.complete_with_usage(**completion_kwargs)
    # Keep the page's final punctuation only when a next page may continue
    # that field; the combined dictionary strips it where the field ends.
    may_continue = (
        mode == "inference" and page_context is not None and page_context.next is not None
    )
    mdf_text = normalize_mdf_text(
        strip_markdown_fences(raw), preserve_final_field_punctuation=may_continue
    )
    return mdf_text, raw, usage, messages
