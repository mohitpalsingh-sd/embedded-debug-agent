# Results

Published evaluation batches. Regenerate with `python eval/plot.py` after `python eval/run_eval.py ... --label NAME --publish`. Dashes mean the metric did not exist yet or no prices are set in `config/pricing.yaml`.

![Deployment study](deployment.png)

| Batch | Tier | Model | Prompt | n | Errors | Accuracy | Baseline | Misleading prior | Fidelity | Consistency | Latency | Tokens | Cost per call | Finished on cloud |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto-v2 | auto | claude-sonnet-5-5, llama3.1:8b | v2 | 78 | 0 | 1.00 | 0.47 | 0.89 | 0.97 | 1.00 | 12.2 s | 3,310 | – | – |
| cloud-v2 | cloud | claude-sonnet-5-5 | v2 | 30 | 0 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 11.2 s | 3,902 | $0.0202 | – |
| hard-cloud-v2 | cloud | claude-sonnet-5-5 | v2 | 36 | 0 | 1.00 | 0.12 | 1.00 | 1.00 | 1.00 | 11.3 s | 3,990 | $0.0208 | – |
| hard-local-8b-v2 | local | llama3.1:8b | v2 | 36 | 0 | 0.75 | 0.12 | 0.50 | 0.88 | 1.00 | 20.0 s | 2,046 | – | – |
| hard-local-8b-v3 | local | llama3.1:8b | v3 | 48 | 0 | 0.60 | 0.10 | 0.33 | 0.82 | 1.00 | 19.2 s | 2,157 | – | – |
| holdout-cloud-v2 | cloud | claude-sonnet-5-5 | v2 | 12 | 0 | 1.00 | 0.00 | 0.50 | 0.99 | 1.00 | 12.9 s | 4,168 | $0.0231 | – |
| holdout-local-8b-v2 | local | llama3.1:8b | v2 | 12 | 0 | 0.50 | 0.00 | 0.00 | 0.96 | 1.00 | 21.1 s | 2,068 | – | – |
| local-3b-v2 | local | llama3.2:3b | v2 | 30 | 3 | 1.00 | 1.00 | 0.67 | 0.89 | 1.00 | 12.5 s | 2,841 | – | – |
| local-8b-v1 | local | llama3.1:8b | v1 | 30 | 0 | 1.00 | 1.00 | 1.00 | 0.26 | – | 15.1 s | 1,773 | – | – |
| local-8b-v2 | local | llama3.1:8b | v2 | 30 | 0 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 16.8 s | 2,037 | – | – |
| local-8b-v3 | local | llama3.1:8b | v3 | 30 | 0 | 1.00 | 1.00 | 1.00 | 0.88 | 1.00 | 17.5 s | 2,180 | – | – |
| real-auto-v2 | auto | claude-sonnet-5-5, llama3.1:8b | v2 | 6 | 0 | 1.00 | 1.00 | – | 1.00 | – | 9.7 s | 2,503 | – | – |
| real-cloud-v2 | cloud | claude-sonnet-5-5 | v2 | 15 | 0 | 1.00 | 1.00 | – | 1.00 | 1.00 | 11.2 s | 4,186 | $0.0204 | – |
| real-local-8b-v2 | local | llama3.1:8b | v2 | 15 | 0 | 1.00 | 1.00 | – | 0.96 | 1.00 | 22.8 s | 2,926 | – | – |
| real-pi-auto-v2 | auto | claude-sonnet-5-5, llama3.1:8b | v2 | 4 | 0 | 1.00 | 1.00 | – | 0.96 | – | 10.5 s | 3,669 | – | – |
| real-pi-cloud-v2 | cloud | claude-sonnet-5-5 | v2 | 12 | 0 | 1.00 | 1.00 | – | 1.00 | 1.00 | 9.5 s | 4,181 | $0.0200 | – |
| real-pi-local-8b-v2 | local | llama3.1:8b | v2 | 12 | 0 | 1.00 | 1.00 | – | 0.96 | 1.00 | 15.0 s | 2,353 | – | – |
| tiered-3b-cloud-v2 | local | claude-sonnet-5-5, llama3.2:3b | v2 | 30 | 0 | 1.00 | 1.00 | 1.00 | 0.90 | 1.00 | 15.5 s | 3,572 | – | 3 of 30 |

## By difficulty

Hard scenarios are built so the regex baseline is wrong or blind; this is where a model earns its cost.

| Batch | Easy accuracy | Easy regex | Hard accuracy | Hard regex | Hard, misleading prior | Hard fidelity | Hard errors |
|---|---|---|---|---|---|---|---|
| auto-v2 | 1.00 | 1.00 | 1.00 | 0.10 | 0.83 | 0.95 | 0 |
| hard-cloud-v2 | – | – | 1.00 | 0.12 | 1.00 | 1.00 | 0 |
| hard-local-8b-v2 | – | – | 0.75 | 0.12 | 0.50 | 0.88 | 0 |
| hard-local-8b-v3 | – | – | 0.60 | 0.10 | 0.33 | 0.82 | 0 |
| holdout-cloud-v2 | – | – | 1.00 | 0.00 | 0.50 | 0.99 | 0 |
| holdout-local-8b-v2 | – | – | 0.50 | 0.00 | 0.00 | 0.96 | 0 |
| local-8b-v3 | 1.00 | 1.00 | – | – | – | – | – |
| real-auto-v2 | – | – | – | – | – | – | – |
| real-cloud-v2 | – | – | – | – | – | – | – |
| real-local-8b-v2 | – | – | – | – | – | – | – |
| real-pi-auto-v2 | – | – | – | – | – | – | – |
| real-pi-cloud-v2 | – | – | – | – | – | – | – |
| real-pi-local-8b-v2 | – | – | – | – | – | – | – |

## Notes

- **local-8b-v1**: Summary pasted from the run of 2026-10-25 (`--tiers local --repeats 3 --prompt v1`); the per-run CSV was not committed. Consistency and cost were not measured yet.
- **tiered-3b-cloud-v2**: 3 call(s) failed twice locally and were answered by the cloud. The 27 calls that stayed local: fidelity 0.89, latency 13.1 s, tokens 2,846. Rerun with --no-escalation for a pure local measurement.
