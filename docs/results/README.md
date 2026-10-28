# Results

Published evaluation batches. Regenerate with `python eval/plot.py` after `python eval/run_eval.py ... --label NAME --publish`. Dashes mean the metric did not exist yet or no prices are set in `config/pricing.yaml`.

![Deployment study](deployment.png)

| Batch | Tier | Model | Prompt | n | Errors | Accuracy | Baseline | Misleading prior | Fidelity | Consistency | Latency | Tokens | Cost per call | Finished on cloud |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cloud-v2 | cloud | claude-sonnet-5-5 | v2 | 30 | 0 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 11.2 s | 3,902 | $0.0202 | – |
| hard-cloud-v2 | cloud | claude-sonnet-5-5 | v2 | 36 | 0 | 1.00 | 0.12 | 1.00 | 1.00 | 1.00 | 11.3 s | 3,990 | $0.0208 | – |
| hard-local-8b-v2 | local | llama3.1:8b | v2 | 36 | 0 | 0.75 | 0.12 | 0.50 | 0.88 | 1.00 | 20.0 s | 2,046 | – | – |
| local-3b-v2 | local | llama3.2:3b | v2 | 30 | 3 | 1.00 | 1.00 | 0.67 | 0.89 | 1.00 | 12.5 s | 2,841 | – | – |
| local-8b-v1 | local | llama3.1:8b | v1 | 30 | 0 | 1.00 | 1.00 | 1.00 | 0.26 | – | 15.1 s | 1,773 | – | – |
| local-8b-v2 | local | llama3.1:8b | v2 | 30 | 0 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 16.8 s | 2,037 | – | – |
| tiered-3b-cloud-v2 | local | claude-sonnet-5-5, llama3.2:3b | v2 | 30 | 0 | 1.00 | 1.00 | 1.00 | 0.90 | 1.00 | 15.5 s | 3,572 | – | 3 of 30 |

## By difficulty

Hard scenarios are built so the regex baseline is wrong or blind; this is where a model earns its cost.

| Batch | Easy accuracy | Easy regex | Hard accuracy | Hard regex | Hard, misleading prior | Hard fidelity | Hard errors |
|---|---|---|---|---|---|---|---|
| hard-cloud-v2 | – | – | 1.00 | 0.12 | 1.00 | 1.00 | 0 |
| hard-local-8b-v2 | – | – | 0.75 | 0.12 | 0.50 | 0.88 | 0 |

## Notes

- **local-8b-v1**: Summary pasted from the run of 2026-10-25 (`--tiers local --repeats 3 --prompt v1`); the per-run CSV was not committed. Consistency and cost were not measured yet.
- **tiered-3b-cloud-v2**: 3 call(s) failed twice locally and were answered by the cloud. The 27 calls that stayed local: fidelity 0.89, latency 13.1 s, tokens 2,846. Rerun with --no-escalation for a pure local measurement.
