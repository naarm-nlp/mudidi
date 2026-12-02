# Stage 2, Pass 1: MDF field discovery

Each request combines `system.j2` as the system message with exactly one user
message: `user_single.j2` for one sample page or `user_multi.j2` for multiple
sample pages. Sample-page image/PDF attachments follow the text content.
Introduction attachments are optional; `has_intro` controls their input-list
entry and attachment description, retaining the original prompt when present.

`mdf_marker_reference.txt` is always injected into `system.j2`. When the MDF
manual flag is on (`input.mdf_manual: true`, `--mdf-manual`, or the dashboard's
"Include the SIL MDF manual" choice), `mdf_reference_manual.txt` — text
extracted from the MDF section of the SIL Toolbox Reference Manual, ending
before "Other General Information" — is appended to the same system message.

The `config_hint` section in both user templates is conditional: it appears
only when benchmark `dictionary_languages.yaml` metadata or an inference
Dictionary Profile supplies language-role and layout context.

Cached guide metadata records the discovery model, sorted sample-page stems,
and SHA-256 of the rendered system prompt followed by the raw user template.
Changes to these fields warn on reuse, rather than discarding a human-reviewed
guide; `--overwrite` regenerates it. Missing provenance in older metadata or
Pass-2-only requests is not compared. Instruction and MDF-manual compatibility
checks still reject incompatible cached guides.
