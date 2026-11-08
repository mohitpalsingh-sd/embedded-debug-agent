# Prompts

One directory per sub-agent, one file per version (`v1.md`, `v2.md`, ...). A version is never
edited after it has been used in an evaluation run; a change becomes the next version with a
line in `CHANGELOG.md` saying which test failure motivated it. That history is the Prompt and
Testing Appendix.

| Sub-agent | Current | Output schema (`agent/schemas.py`) |
| --- | --- | --- |
| triage | v3 (v1 and v2 frozen) | `TriageResult` |
| fix | v1 | `FixProposal` (exact find-and-replace edits, checked against the files) |
| hypothesis | planned | — |
| probe | planned | — |
| verify | planned | — |
| regression | planned | — |
| skeptic | planned | — |

The pre-approval statement for T2 interventions lives in `agent/gate.py` and will get its own
template here once Probe exists.
