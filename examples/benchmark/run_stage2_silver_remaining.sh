#!/usr/bin/env bash
set -euo pipefail

# Generate Stage 2 silver-standard outputs (Pass 1 mdf_parsing_guide.json +
# Pass 2 per-page MDF for all 3 pages) for the 20 MUDIDI dictionaries that do
# not yet have Stage 2 annotations, using Gemini 4 Neon (high thinking).
#
# Inputs (HF Davidsamuel101/MUDIDI v1.1.0):
#   ${DATASET_DIR}/<Dictionary>/Dictionary pages/page_<N>.{pdf,png}
#   ${DATASET_DIR}/<Dictionary>/Dictionary pages/Intro.pdf  (when available)
#   ${DATASET_DIR}/<Dictionary>/Stage 1 Gold OCR/page_<N>/page_<N>_stage1_GOLD_flat.txt
#   ${DATASET_DIR}/<Dictionary>/dictionary_languages.yaml
#
# Outputs:
#   ${OUTPUT_ROOT}/<Dictionary>/stage-2/${STAGE2_EXPERIMENT}/mdf_parsing_guide.json
#   ${OUTPUT_ROOT}/<Dictionary>/stage-2/${STAGE2_EXPERIMENT}/page_<N>/page_<N>.mdf.txt
#
# Re-runs without --overwrite resume from already-completed guides and pages.
# Pass extra CLI args (e.g. --overwrite or --languages Assyrian-English) after the script.

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${PROJECT_ROOT}"
export PYTHONPATH="${PROJECT_ROOT}/src:${PYTHONPATH:-}"

if [[ -f "${PROJECT_ROOT}/.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "${PROJECT_ROOT}/.env"
    set +a
fi

DATASET_DIR="${DATASET_DIR:-dataset/MUDIDI/dictionaries}"
OUTPUT_ROOT="${OUTPUT_ROOT:-outputs/stage-2-silver}"
MODEL="${MODEL:-gemini/gemini-4-neon}"
STAGE2_REASONING="${STAGE2_REASONING:-high}"
STAGE2_EXPERIMENT="${STAGE2_EXPERIMENT:-gemini4neon_high_mdf_intro_toolbox}"

LANGUAGES=(
    Assyrian-English
    Bengalese-English
    Canala-English
    Chepang-English
    Georgian-Russian
    Gojri-English-Hindi
    Gujarati-English
    Japanese-English
    Khmer-English
    Malay-English
    Punjabi-English
    Reel-English
    Ritharngu-English
    Sanskrit-English
    Shilluk-English
    Syriac-English
    Telugu-English
    Thai-Russian
    "Vernacular Syriac-Kurdish_Turkish-English"
    Yiddish-English
)

if [[ -z "${GEMINI_API_KEY:-}" ]]; then
    echo "ERROR: GEMINI_API_KEY is not set. Add it to ${PROJECT_ROOT}/.env or export it." >&2
    exit 1
fi

if [[ ! -d "${DATASET_DIR}" ]]; then
    echo "ERROR: Dataset directory not found: ${DATASET_DIR}" >&2
    echo "Download it with: hf download Davidsamuel101/MUDIDI --type dataset --include 'dictionaries/**' --local-dir dataset/MUDIDI" >&2
    exit 1
fi

uv run python -m mudidi.cli.extract \
    --benchmark \
    --strategy two_stage \
    --stage 2 \
    --stage-2-pass-1-model "${MODEL}" \
    --stage-2-pass-2-model "${MODEL}" \
    --stage2-reasoning "${STAGE2_REASONING}" \
    --samples-dir "${DATASET_DIR}" \
    --output "${OUTPUT_ROOT}" \
    --languages "${LANGUAGES[@]}" \
    --stage1-source gold \
    --stage1-input flat \
    --mdf-manual \
    --stage2-experiment-name "${STAGE2_EXPERIMENT}" \
    "$@"
