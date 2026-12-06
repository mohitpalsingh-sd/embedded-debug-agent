# Documentation

Start with the report; everything else is supporting material.

| Path | What it is |
| --- | --- |
| [`report/AAI530-Group2-Embedded-Debug-Agent-report.pdf`](report/AAI530-Group2-Embedded-Debug-Agent-report.pdf) | The final report: page 1 is the architecture and data-flow diagram, page 2 the executive summary; it contains the documentation, the Prompt and Testing Appendix and the AI use and ethics reflection. LaTeX sources in [`report/`](report/) |
| [`results/`](results/README.md) | Every published evaluation batch: one CSV and one JSON summary each, plus the repair batch and the routing analysis |
| [`demo/`](demo/) | Evidence from the recorded demos: the Raspberry Pi fix proposal, patch and verification, and every lab fix as a diff against the known-good source |
| [`presentation/`](presentation/) | The slides, teleprompter and script used to record the presentation |
| [`code_map.md`](code_map.md) | How the Python files depend on each other, and the iteration log with the run that motivated each change |
| [`architecture.md`](architecture.md), [`architecture.pdf`](architecture.pdf) | The original design document (October 2026): vision, principles, safety model, evaluation plan. Kept for its rationale. Since then the fix, repair and verify steps and the Raspberry Pi lab were built; live probes, the Skeptic and power control remain planned. The report describes the system as built |
| [`explorer.html`](explorer.html) | Interactive code explorer, an October snapshot of the diagnosis pipeline; it predates the fix-and-verify loop |
| [`diagrams/`](diagrams/) | October architecture and roadmap sketches, superseded by the diagrams in the report |
