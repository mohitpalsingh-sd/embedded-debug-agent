# Closed-loop repairs (v2)

4 of 5 faults fixed and verified by a fresh boot; 3 restored the golden source exactly.

| Fault | Diagnosed | Verified | Exact restore | Seconds | Cost | Status |
|---|---|---|---|---|---|---|
| missing-modem-conf | failed_unit | yes | yes | 381.3 | $0.0222 | fixed and verified by a fresh boot |
| wrong-execstart | failed_unit | yes | yes | 243.4 | $0.0180 | fixed and verified by a fresh boot |
| gnssd-bad-mode | crash_loop | yes | no | 387.4 | $0.0515 | fixed and verified by a fresh boot |
| data-wrong-device | hang | no | no | 8.4 | $0.0413 | not fixable in the given source |
| logshipper-oom | oom | yes | yes | 385.3 | $0.0257 | fixed and verified by a fresh boot |
