# Fault corpus

Ground truth is free because we break the image ourselves. Each scenario is one injected fault
on a known-good `qemuarm64` (Phase 1–2) or real-board (Phase 2+) image, with the cause recorded
in `manifest.yaml`. The team's injection builds the exam; the agent's T1/T2 probes sit it.

Planned injectors (Phase 2, one script each, all reversible on a golden image):

| Class | Injection |
| --- | --- |
| no_boot | wrong `root=` in bootargs; remove the storage driver module; corrupt a DT overlay |
| panic | `panic_on_oops=1` plus a known-bad driver config |
| failed_unit | delete a unit's config file; break a `Requires=` dependency; set a 1s `TimeoutStartSec` |
| crash_loop | install a service binary that segfaults; set `StartLimitBurst` low |
| oom | a leaking service; `MemoryMax=` far too low on a real service |
| hang | a unit `After=` a device that never appears |
| regression | rebuild with one recipe bump or `.config` change, with `buildhistory` on for both images |

See `manifest.example.yaml` for the record format.
