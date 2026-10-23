# Evaluation

`run_eval.py` runs Triage over every labeled scenario in `scenarios.yaml`, per tier, with repeats,
and writes a CSV plus a summary. Metrics implemented now: top-1 accuracy, rule-baseline accuracy,
anchoring resistance (accuracy with a misleading prior vs. none), mean latency, mean tokens,
escalation count. Overclaim rate and regression ranking arrive with the Skeptic and Regression
sub-agents.

```
python eval/run_eval.py --tiers mock                 # offline, no model
python eval/run_eval.py --tiers local --repeats 3    # Ollama on the host
python eval/run_eval.py --tiers local,cloud,auto --repeats 3   # the deployment study
```

Results land in `eval/results/` (gitignored). Copy the summaries you report into `docs/`.
