# Routing policies, simulated from logged runs

78 runs that exist on both tiers. Each policy sees only the regex evidence tags, which are known before any model call. No model was called to make this table.

| Policy | Accuracy | Easy | Hard | Sent to cloud | Cost per call | Mean time | p95 time |
|---|---|---|---|---|---|---|---|
| all local | 0.73 | 1.00 | 0.56 | 0% | $0.0000 | 18.9 s | 31.7 s |
| all cloud | 0.96 | 1.00 | 0.94 | 100% | $0.0209 | 11.5 s | 16.0 s |
| competing tags → cloud | 0.96 | 1.00 | 0.94 | 62% | $0.0136 | 12.8 s | 17.2 s |
| no evidence → cloud | 0.73 | 1.00 | 0.56 | 12% | $0.0022 | 18.7 s | 31.7 s |
| competing tags or no evidence → cloud | 0.96 | 1.00 | 0.94 | 73% | $0.0158 | 12.6 s | 17.2 s |
| oracle (needs the answer, not deployable) | 0.96 | 1.00 | 0.94 | 27% | $0.0065 | 16.3 s | 27.8 s |

Assumptions: a call sent to the cloud makes no local call first; local calls cost $0 unless their rows carry a price; a failed run counts as wrong. The oracle needs to know the answer, so it only marks the ceiling.

## Evidence tags per scenario

| Scenario | Difficulty | Tags |
|---|---|---|
| oom_telemetryd | easy | oom |
| panic_dwc3_probe | easy | panic |
| failed_unit_modem_config | easy | failed_unit |
| crash_loop_gnssd | easy | crash_loop, failed_unit |
| no_boot_wrong_root | easy | no_boot |
| hang_mmc | easy | failed_unit, hang |
| image_mismatch_oom | easy | oom |
| h1_panic_on_oom | hard | oom, panic |
| h2_hung_task_panic | hard | hang, panic |
| h3_oom_red_herring | hard | failed_unit, oom |
| h4_truncated_wrong_dtb | hard | none |
| h5_rootwait_forever | hard | none |
| h6_watchdog_reset | hard | none |
| h7_noisy_crash_loop | hard | crash_loop, failed_unit |
| h8_one_off_user_fault | hard | crash_loop, failed_unit, hang |
| h9_cgroup_oom_then_device_timeout | hard (held out) | crash_loop, failed_unit, hang, oom |
| h10_one_off_crash_then_missing_binary | hard (held out) | crash_loop, failed_unit |
