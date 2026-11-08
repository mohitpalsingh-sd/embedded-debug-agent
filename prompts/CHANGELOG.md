# Prompt changelog

- triage v1: initial prompt. Rules 2 and 3 encode the "user context is a prior" design principle.
- triage v2 (2026-10-24): motivated by the first real local run. llama3.1:8b on samples/oom_kill.log returned
  the correct class but cited L2021/L2042/L2043 for lines 21/42/43 and truncated quotes with "...", so the
  citations were fabricated while accuracy read 1.0. v2 adds a worked citation example, spells out that the
  digits after L are one number, and forbids shortening. Measured with the new evidence_fidelity metric
  (agent/observe/evidence.py); compare `--prompt v1` vs `--prompt v2` in eval/run_eval.py.
- triage v3 (2026-10-28): motivated by the first hard-scenario batch. llama3.1:8b with v2 scored 6 of 8 on the hard
  set; both misses (h3_oom_red_herring, h8_one_off_user_fault) contain two failures, one of which recovered (a factory
  memory test that finished; a daemon that restarted once and reported ready), and the model picked the recovered one
  in all 3 repeats, with or without a misleading symptom. Claude Sonnet 5.5 got all 8. v3 adds rule 7: answer with the
  failure whose effect persists to the end of the log, and name a recovered failure in notes. The rule is written as
  general domain knowledge, not as a description of h3 and h8. Two held-out cases of the same kind
  (h9_cgroup_oom_then_device_timeout, h10_one_off_crash_then_missing_binary) were written before v3 and are reported
  separately; the easy set is rerun with v3 to check nothing regressed.
- fix v1 (2026-11-05): first version. Proposes exact find-and-replace edits rather than a raw diff, because models often
  produce malformed diffs; every edit's old_text must occur exactly once in the real file, which the agent checks before
  accepting the reply (a mismatch gets one retry with the error). Rules forbid fixing a symptom by disabling a service,
  removing a check or ignoring errors, and require verification lines a healthy boot would print.
