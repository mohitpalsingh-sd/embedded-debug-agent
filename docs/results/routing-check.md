# Routing rule: replay against live

Rule: competing tags → cloud. 78 runs present in the replay files and the live batch.

| | Accuracy | Easy | Hard | To cloud | Cost per call | Mean time | p95 time |
|---|---|---|---|---|---|---|---|
| Predicted by replay | 0.96 | 1.00 | 0.94 | 62% | $0.0136 | 12.8 s | 17.2 s |
| Live batch | 0.96 | 1.00 | 0.94 | 62% | $0.0138 | 12.2 s | 17.0 s |

The replay held: live accuracy is within 0.03 and the share sent to the cloud within 5 points of the prediction.

## Runs where live differs from the replay

None.
