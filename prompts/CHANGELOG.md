# Prompt changelog

- triage v1: initial prompt. Rules 2 and 3 encode the "user context is a prior" design principle.
- triage v2 (2026-10-24): motivated by the first real local run. llama3.1:8b on samples/oom_kill.log returned
  the correct class but cited L2021/L2042/L2043 for lines 21/42/43 and truncated quotes with "...", so the
  citations were fabricated while accuracy read 1.0. v2 adds a worked citation example, spells out that the
  digits after L are one number, and forbids shortening. Measured with the new evidence_fidelity metric
  (agent/observe/evidence.py); compare `--prompt v1` vs `--prompt v2` in eval/run_eval.py.
