# Stage 2, Pass 2: MDF extraction

Every extraction request has a system message followed by user content in a
fixed order: the shared instructions and MDF parsing guide, any instruction
attachments, the page-specific transcription and page-context text, and last
the current dictionary-page image. With prompt caching on, that content is
split into two user messages after the attachments so the shared prefix can
be cached; with `prompt_cache: off` it is one user message in the same order.

Inference parses each page locally: the MDF covers exactly the dictionary lines
printed on that page (running heads, page numbers and footers produce no MDF),
and per-page outputs are concatenated in page order to form the dictionary. The
end of the previous page's transcript and the start of the next page's
transcript are supplied as text inside the user message, only so that lines at
either page break get the right markers. A neighbor whose Stage 1 transcript is
missing or blank is reported as unavailable instead. A field cut by a page break
continues on the next page as a line without a marker, which Toolbox standard
format joins to the field above. Neighboring pages are never sent as images.

| Mode | System message | User message |
| --- | --- | --- |
| Benchmark | `system_benchmark.txt` | `user_benchmark.j2` |
| Inference | `system_inference.j2` | `user_inference.j2` |

`page_boundary_rules.txt` is injected into the inference system message. The
inference user message's `<current_page>`, `<previous_page>` and `<next_page>`
blocks and the page-image note are rendered from `current_page.j2`,
`previous_page.j2`, `next_page.j2` and `page_image_order.j2`; the pipeline
supplies only the page names and the neighbor transcript excerpts.
Pass 2 does not receive the SIL MDF manual; the optional bundled manual text
informs only Pass 1 parsing-guide discovery.
