# Review tool

```sh
python -m research_signal_pipeline.review_app review.csv --codebook codebook.json
```

The command opens a page in your browser at a private local address. It runs on your computer only
and stops with `Ctrl+C`.

| Key | Action |
| --- | --- |
| `1`–`9` | Pick a theme (order follows the codebook) |
| `0` | No supported theme |
| `Enter` | Save as reviewed and go to the next unreviewed issue |
| `X` | Mark as needs context and move on |
| `N` | Write an evidence note (`Esc` to leave, `Cmd/Ctrl+Enter` to save) |
| `←` `→` | Move between issues without changing their status |

The page shows the issue title and body from the preserved raw run, so you rarely need to open
GitHub. If the raw run has moved, it shows the title and a GitHub link instead.

## What gets saved

Each save rewrites the CSV in place: `review_status`, `reviewer_theme`, `evidence_notes` and
`review_seconds`. Closing the page or the terminal loses nothing already saved. A partly coded file
can be reopened at any time and the page resumes at the first unreviewed issue.

`review_seconds` accumulates active time per issue across visits. The timer pauses when the page is
hidden or out of focus, or after 60 seconds without keyboard, mouse or scroll input. Reading the
issue on GitHub in another tab therefore does not count; note this when you report review effort.
Older CSVs without the column gain it on the first save.

## Blind coding

The tool never reads model predictions. Finish coding a cohort before running `classify_themes`
on it, and keep the codebook fixed while you code.
