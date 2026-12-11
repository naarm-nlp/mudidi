#!/usr/bin/env bash
set -euo pipefail

# Generate Stage 2 silver-standard outputs for all 80 unannotated pages across
# the 30 MUDIDI dictionaries using Gemini 4 Neon (high thinking):
#
#   Phase 1 (unannotated, 20 dictionaries / 60 pages):
#     - Pass 1 discovers mdf_parsing_guide.json using all 3 pages + Intro.pdf +
#       SIL Toolbox MDF manual (--mdf-manual) + dictionary_languages.yaml.
#     - Pass 2 generates MDF for all 3 pages.
#
#   Phase 2 (partial, 10 dictionaries / 20 remaining pages):
#     - Reuses each dictionary's human-validated Stage 2 Gold Cheat Sheet
#       (--parse-rules-gold).
#     - Skips the 1 already-gold Stage 2 page (--skip-gold-stage2).
#     - Generates MDF for the remaining 2 pages.
#
# Outputs land under:
#   ${OUTPUT_ROOT}/<Dictionary>/stage-2/${STAGE2_EXPERIMENT}/mdf_parsing_guide.json
#   ${OUTPUT_ROOT}/<Dictionary>/stage-2/${STAGE2_EXPERIMENT}/page_<N>/page_<N>.mdf.txt
#
# Re-runs without --overwrite resume from already-completed guides and pages.
# Set PHASE=unannotated or PHASE=partial to run one phase only.
# Pass extra CLI args (e.g. --overwrite or --batch-size 3) after the script.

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
PHASE="${PHASE:-all}"

UNANNOTATED_LANGUAGES=(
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

PARTIAL_GOLD_LANGUAGES=(
    Chukchi-Russian
    Circassian-English-Turkish
    Efik-English
    Evenki-Russian
    Greek-English
    "Iñupiatun Eskimo-English"
    Kashmiri-English
    Na-English-Chinese-French
    Nahuatl-French
    Tiri-English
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

run_phase_unannotated() {
    echo "=== Phase 1: 20 unannotated dictionaries (60 pages; discover guide + MDF) ==="
    uv run python -m mudidi.cli.extract \
        --benchmark \
        --strategy two_stage \
        --stage 2 \
        --stage-2-pass-1-model "${MODEL}" \
        --stage-2-pass-2-model "${MODEL}" \
        --stage2-reasoning "${STAGE2_REASONING}" \
        --samples-dir "${DATASET_DIR}" \
        --output "${OUTPUT_ROOT}" \
        --languages "${UNANNOTATED_LANGUAGES[@]}" \
        --stage1-source gold \
        --stage1-input flat \
        --mdf-manual \
        --stage2-experiment-name "${STAGE2_EXPERIMENT}" \
        "$@"
}

run_phase_partial() {
    echo "=== Phase 2: 10 partially-annotated dictionaries (20 remaining pages; gold guide + skip gold MDF) ==="
    uv run python -m mudidi.cli.extract \
        --benchmark \
        --strategy two_stage \
        --stage 2 \
        --stage-2-pass-1-model "${MODEL}" \
        --stage-2-pass-2-model "${MODEL}" \
        --stage2-reasoning "${STAGE2_REASONING}" \
        --samples-dir "${DATASET_DIR}" \
        --output "${OUTPUT_ROOT}" \
        --languages "${PARTIAL_GOLD_LANGUAGES[@]}" \
        --stage1-source gold \
        --stage1-input flat \
        --mdf-manual \
        --parse-rules-gold \
        --skip-gold-stage2 \
        --stage2-experiment-name "${STAGE2_EXPERIMENT}" \
        "$@"
}

case "${PHASE}" in
    all)
        run_phase_unannotated "$@"
        run_phase_partial "$@"
        ;;
    unannotated)
        run_phase_unannotated "$@"
        ;;
    partial)
        run_phase_partial "$@"
        ;;
    *)
        echo "ERROR: Unknown PHASE='${PHASE}' (expected: all, unannotated, partial)" >&2
        exit 1
        ;;
esac
