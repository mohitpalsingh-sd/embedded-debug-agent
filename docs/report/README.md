# Project report (LaTeX)

`report.tex` is the AAI-530 project documentation with the Prompt and Testing Appendix. `report.pdf` is the
compiled copy, committed so it can be read without building.

| Path | What it is |
| --- | --- |
| `report.tex` | Preamble, title page, abstract; inputs everything else |
| `sections/` | One file per section of the documentation |
| `figures/` | TikZ diagrams: architecture, pipeline, evaluation flow |
| `appendix/` | The appendix and its inputs: prompt v2, diffs, payload example, schema, scenario catalogue, selected outputs |
| `outputs/` | Optional exports from your own runs (see `make report-outputs`) |

Build on your machine (needs a TeX distribution with latexmk, for example MacTeX or BasicTeX):

```bash
make report
```

Or upload the whole `docs/report/` folder to Overleaf and compile `report.tex` with pdfLaTeX.

Charts are drawn by pgfplots from the measured numbers written in the `.tex` files; every number comes from a published
batch in `docs/results/`. When new batches change a result, update the matching table and chart.

To add the 3B model's raw malformed reply to Appendix E, after running the collapse capture:

```bash
make report-outputs
make report
```
