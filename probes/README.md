# Probes (target side)

Scripts pushed to and run on the target. **POSIX `sh` only** — production images often carry
BusyBox, not bash, and never Python. Every file declares its risk tier in a header comment and
the gate (`agent/gate.py`) re-checks the command text before it runs: a write in a script that
claims T1 is reclassified to T2.

| File | Tier | What it does |
| --- | --- | --- |
| `t1_meminfo.sh` | T1 | Dumps memory and failed-unit state; changes nothing |

T2 test scripts (controlled fault tests) arrive in Phase 3 and each carries its pre-approval
statement fields in the header.
