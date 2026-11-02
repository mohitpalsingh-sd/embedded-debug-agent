# Evaluation

`run_eval.py` runs Triage over every labeled scenario in `scenarios.yaml`, per tier, with repeats,
and writes one CSV row per run plus a summary per tier to `eval/results/` (gitignored).

| Metric | Meaning |
| --- | --- |
| `accuracy` | Share of honest-prior runs whose class matches the label (errors count as wrong) |
| `baseline_accuracy` | The same for the regex classifier: the bar to beat |
| `accuracy_with_misleading_prior`, `anchoring_gap` | Accuracy when the symptom points the wrong way, and the drop |
| `mean_evidence_fidelity` | Share of cited lines that exist and contain the quote |
| `consistency` | Share of scenario-and-prior groups whose repeats all agree (needs repeats > 1). Local: set `--temperature`. Cloud: always provider-default sampling |
| `mean_latency_ms`, `mean_tokens` | Cost per call, summed over retries |
| `mean_cost_usd`, `total_cost_usd` | Dollar cost, only when `config/pricing.yaml` has rates for every run |
| `errors` | Runs that produced no valid output; recorded as rows, never crash the batch |
| `cloud_share` | Share of answered runs whose final answer came from the cloud (the routing rule, or an escalation) |
| `mean_cost_usd_local_free` | Dollars per run counting local runs as free; the comparable figure for `--tiers auto` batches |
| `escalations`, `escalation_rate` | Calls that failed twice locally and were answered by the cloud |
| `without_escalation` | Fidelity, latency and tokens for the calls that stayed local (only when some escalated) |
| `p95_latency_ms` | 95th-percentile latency: the slow tail an engineer actually waits through |
| `by_difficulty` | Accuracy, regex baseline, misleading-prior accuracy, fidelity and errors for easy and hard scenarios separately |
| `per_scenario` | For each scenario and prior: the label, the regex verdict, every answer the model gave, fidelity, and whether it is held out |
| `anchoring_paired` | For scenarios run with both priors: how many answers the misleading symptom changed, and in which direction. Prefer it to `anchoring_gap`, which compares different scenario mixes and can show a gap when no answer changed |

Error rows keep the model's last raw reply (`last_reply` column), so a failure can be read and quoted.

```
python eval/run_eval.py --tiers mock                                   # offline, no model
python eval/run_eval.py --tiers local --repeats 3 --prompt v2          # Ollama on the host
python eval/run_eval.py --tiers local --local-model llama3.2:3b ...    # another local model
python eval/run_eval.py --tiers cloud --repeats 3 --prompt v2          # hosted model
python eval/run_eval.py ... --label NAME --publish                     # keep it in docs/results/
python eval/run_eval.py --tiers local ... --no-escalation              # pure local: failures stay errors
python eval/run_eval.py --tiers local --only hard ...                  # just the hard scenarios
python eval/run_eval.py --tiers local --ids h9_...,h10_... ...         # named scenarios, e.g. the held-out pair
python eval/route_sim.py --local A.csv B.csv --cloud C.csv D.csv       # routing policies replayed from logged runs
python eval/run_eval.py --tiers auto ...                               # the decision model routes each run (the rule, live)
python eval/route_sim.py ... --actual auto.csv --check-out check.md    # live batch against the replay's prediction
python eval/run_eval.py ... --skip-preflight --fail-fast 0             # disable the safety checks
python eval/plot.py                                                     # chart + table from published batches
```

Before a batch starts, a preflight check asks Ollama for the local model and the API for the cloud model,
and the batch stops without writing anything if its first three runs fail the same way.

Overclaim rate and regression ranking arrive with the Skeptic and Regression sub-agents.
