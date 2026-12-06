# Project report (LaTeX)

`report.tex` is the AAI-530 final project report: project documentation, the Prompt and Testing Appendix, and the AI use
and ethics reflection, in one PDF. `AAI530-Group2-Embedded-Debug-Agent-report.pdf` is the compiled copy, committed so it can be read without building.

Page 1 is the architecture and data-flow diagram (`figures/dataflow.tex`): every component, and lettered flows A to L
that follow one failing boot from the serial log to a verified fix. Page 2 is the executive summary.

| Path | What it is |
| --- | --- |
| `report.tex` | Preamble, page 1 (title, data-flow diagram, key results); inputs everything else |
| `sections/` | One file per section: executive summary, reader's guide, sections 1 to 12, references |
| `figures/` | TikZ diagrams: data flow (page 1), the lab, the evaluation harness |
| `appendix/` | The appendix and its inputs: prompts (triage v2, fix v1), diffs, payload, schema, capability map, target profiles, scenario catalogue, selected outputs 1 to 11 |
| `outputs/` | Optional exports from your own runs (see `make report-outputs`) |

Build on your machine (needs a TeX distribution with latexmk, for example MacTeX or BasicTeX):

```bash
make report
```

Or upload the whole `docs/report/` folder to Overleaf and compile `report.tex` with pdfLaTeX.

Charts are drawn by pgfplots from the measured numbers written in the `.tex` files; every number comes from a published
batch in `docs/results/` or a run record in `docs/demo/`. When new batches change a result, update the matching table
and chart.

To add the 3B model's raw malformed reply to Appendix E, after running the collapse capture:

```bash
make report-outputs
make report
```
