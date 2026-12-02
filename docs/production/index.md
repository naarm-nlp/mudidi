# Production inference

## Overview

`mudidi run` digitizes a dictionary supplied as a page directory or source PDF. Production mode uses Stage 1 predictions as Stage 2's authoritative text. Each page is parsed on its own, with the end of the previous page's transcript and the start of the next page's transcript as context, and the per-page MDF is joined into one dictionary file.

Use the minimal CLI for a quick run or a `kind: inference` YAML file for model,
agentic, cache, MDF parsing guide, and runtime controls. The YAML compatibility
keys retain the internal `parse_rules` name.

If you prefer a graphical workflow, use the
[local web application](local-web-app.md). Its responsive six-step wizard
supports dictionary PDFs, typed or uploaded stage instructions, model and
agentic settings, saved presets, and explicit MDF parsing-guide review before
Stage 2 extraction.

## Quick run

Run the complete production pipeline on a directory of page images:

```bash
uv run mudidi run \
  --pages path/to/dictionary-pages \
  --output-dir outputs/my-dictionary
```

Add `--dry-run` to inspect the resolved inputs, models, stages, and output paths
without calling a model or writing inference outputs.

## Input formats

### Directory input

Place one image or PDF per page in a directory. Numeric page stems determine
ordering, then run the canonical directory configuration:

```bash
uv run mudidi run --config examples/configs/production/directory-inference.yaml
```

```yaml
--8<-- "examples/configs/production/directory-inference.yaml"
```

### PDF input

PDF mode selects 1-based dictionary and introduction pages from one source scan.
PyMuPDF extracts the selected pages automatically.

```bash
uv run mudidi run --config examples/configs/production/pdf-inference.yaml
```

```yaml
--8<-- "examples/configs/production/pdf-inference.yaml"
```

## Pipeline stages

Pipeline stage values are `1`, `2`, `all`, `2-pass-1`, and `2-pass-2`.

Stage 2 consists of MDF parsing guide inference followed by page-level MDF
extraction. Supply representative `pipeline.parse_rules_pages`, or reuse a
reviewed `pipeline.parse_rules_file`; these internal YAML names are preserved for
compatibility.

## Agentic retries

Agentic loop is opt-in and can be enabled directly from the CLI:

```bash
uv run mudidi run \
  --pages path/to/dictionary-pages \
  --output-dir outputs/my-dictionary \
  --stage1-agentic \
  --stage2-agentic \
  --agentic-max-iterations 3
```

The same settings can be stored in YAML for repeatable runs:

```yaml
agentic:
  stage1: true
  stage2: true
  max_iterations: 3
```

Every Boolean agentic option has an explicit negative form. For example,
`--no-stage1-agentic` and `--no-agentic-verifier-patches` can override values
enabled in YAML. Model, reasoning, and retry-confidence options are listed
under the agentic group in the
[CLI reference](../reference/cli.md#mudidi-run).

The loop is an evaluator-optimizer: two models check each other.

1. The **Evaluator** judges the page against its source and chooses one action.
2. For targeted edits, the **Editor** verifies every proposed edit against the
   same source and returns a verdict for each: apply (with the exact text to
   replace) or refuse (with a reason).
3. Each approved edit is carried out as an exact replacement of the named text
   on one line. An edit whose text is missing or ambiguous is not applied.
4. The Editor's verdicts and notes go back to the Evaluator, which checks the
   page again.

| Evaluator action | Meaning |
| --- | --- |
| `accept` | The page meets the acceptance criteria; the loop ends. |
| `targeted_edits` | Specific lines are wrong. Each edit names the line, the exact current text, the replacement, and a reason. |
| `full_redo` | The output cannot be repaired line by line: a Stage 1 transcript from the wrong page or largely hallucinated, or a Stage 2 output that is not MDF at all (for example a refusal). The page is produced again: re-transcribed from the image for Stage 1, parsed again from the transcript for Stage 2. |
| `reject` | Correction is unsafe; the current output is kept. |

One iteration is one Evaluator-to-Editor round. `max_iterations` (default 3)
caps the rounds, and the Evaluator gets one more look after the last one. The
loop also stops, keeping the current output, when:

| Stop reason | Cause |
| --- | --- |
| `low_confidence_retry` | The Evaluator's confidence is below `min_retry_confidence`. |
| `invalid_decision` | The Evaluator proposed no usable edit, or a full redo without a reason. |
| `repeated_issue` | The Evaluator re-proposed an edit the Editor refused, or the same edits as the round before. |
| `no_progress` | Two rounds in a row changed nothing. |

An Evaluator reply whose edits change nothing counts as `accept`.
| `oscillation` | An edit would return the page to an earlier version. |

Each page's `agentic/<stage>/` directory records every round:
`attempt_N_verifier.json` holds the Evaluator's decision, `attempt_N_editor.json`
the Editor's verdicts and what was applied, and `final_decision.json` the stop
reason.

Stage 1 is grounded in the page image. Stage 2 is grounded in the Stage 1
transcript and reviewed MDF parsing guide. In YAML and on the command line the
Editor is configured through the `rewriter_*` keys and `--agentic-rewriter-*`
flags, which keep their names for compatibility. The
`agentic.verifier_patches` and `agentic.require_concrete_retry` settings, and
their CLI flags, are deprecated and ignored.

## Output layout

```text
output/
├── resolved_config.json
├── mdf_parsing_guide.json
├── dictionary.mdf.txt
├── dictionary.mdf.report.json
├── run_usage.json
├── stage-1/page_N/
│   ├── page_N_stage1_flat.txt
│   └── page_N_usage.json
└── stage-2/page_N/
    ├── page_N.mdf.txt
    └── page_N_usage.json
```

### Entries that cross a page break

Stage 2 parses each page locally: a page's MDF holds exactly the lines printed
on that page. When an entry runs over a page break, the first page's file ends
mid-entry and the next page's file opens with the rest, with no `\lx` line
above it. The model sees the last 500 characters of the previous page's
Stage 1 transcript and the first 500 characters of the next page's, as text
only (whole lines, at least one line each), so it can give the lines on both
sides of the break the right markers.

When a field itself is cut by the page break, the first page opens the field
with its marker and the next page's file starts with the remaining words on a
line **without a marker**. In Toolbox standard format such a line continues the
field above it, so appending the pages yields one field:

```text
page_130.mdf.txt          page_131.mdf.txt
\sn 2                     try to overpower someone in a wrestling match
\ge To                    \cf bwááng
```

reads as `\ge To try to overpower someone in a wrestling match`. A word
hyphenated across the page break is written whole on the page where it starts
and its remainder is left out at the top of the next page. Tools that expect one
field per line must join a marker-less line to the field above it, as Toolbox
does; MUDIDI's own evaluator does.

`dictionary.mdf.txt` appends the page files in page order, which re-attaches
those opening lines to the entry and field they belong to, so the combined file
needs no further merging. `dictionary.mdf.report.json` lists every page that
starts mid-entry (`pages_starting_mid_entry`), with `continues_field: true` when
its first line continues a field, so the joins can be spot-checked. A page file
with no MDF marker at all, such as a model refusal, is left out and listed under
`pages_without_mdf`. If the previous page is missing from the run, the opening
lines are kept as a separate block and `joined_to_previous_page` is `false`.
Both files are rebuilt at the end of every Stage 2 run and whenever a page's
MDF is edited in the dashboard.

`dictionary.mdf.txt` covers only the pages of the run that built it: pages left
in `stage-2/` by an earlier run into the same output directory are not included,
and rerunning a subset of pages rebuilds it from that subset. A dashboard edit
rebuilds it from the pages listed in the existing `dictionary.mdf.report.json`
plus the edited page.

MUDIDI strips sentence-final punctuation (`.`, `!`, `?`) from the end of each
field. Because the next page may continue a page's last field, a page file that
has a following page keeps the punctuation on its last line (for example an
abbreviation such as `Fl.` before the break); `dictionary.mdf.txt` strips it
wherever that field turns out to end. Gold comparison ignores that kept
punctuation.

Existing stage-level `run_config.json` manifests retain their resume semantics.
`resolved_config.json` records the redacted configuration used to start the
invocation.
