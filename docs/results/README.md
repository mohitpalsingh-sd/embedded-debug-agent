# Results

Published evaluation batches. Regenerate with `python eval/plot.py` after `python eval/run_eval.py ... --label NAME --publish`. Dashes mean the metric did not exist yet or no prices are set in `config/pricing.yaml`.

![Deployment study](deployment.png)

| Batch | Tier | Model | Prompt | n | Errors | Accuracy | Baseline | Misleading prior | Fidelity | Consistency | Latency | Tokens | Cost per call |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| local-8b-v1 | local | llama3.1:8b | ['v1'] | 30 | 0 | 1.00 | 1.00 | 1.00 | 0.26 | – | 15.1 s | 1,773 | – |
| local-8b-v2 | local | llama3.1:8b | ['v2'] | 30 | 0 | 1.00 | 1.00 | 1.00 | 1.00 | – | 17.8 s | 2,037 | – |

## Notes

- **local-8b-v1**: Summary pasted from the run of 2026-10-25 (`--tiers local --repeats 3 --prompt v1`); the per-run CSV was not committed. Consistency and cost were not measured yet.
- **local-8b-v2**: Summary pasted from the run of 2026-10-25 (`--tiers local --repeats 3 --prompt v2`); the per-run CSV was not committed. Consistency and cost were not measured yet.
