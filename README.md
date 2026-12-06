# Autonomous Embedded Debug Agent

An LLM agent that diagnoses embedded Linux boot failures from a serial log, cites the exact log lines behind its
verdict, proposes a fix in the Yocto source, and proves the fix with a fresh boot, asking a person before anything
risky.

Final project for **AAI-530-01 Large Language Model Engineering**, Master of Science in Applied Artificial
Intelligence, University of San Diego. **Group 2: Mohit Pal Singh** (sole team member).

- **Who it is for:** embedded and BSP engineers who flash a new image and find that a board that worked yesterday
  no longer boots, with a thousand-line serial log as the only evidence; and test farms that boot new images every day.
- **Models:** Llama 3.1 8B through Ollama (local tier, on the laptop) and Claude Sonnet 5.5 through the Anthropic
  API (cloud tier). A decision model picks the tier for each log.
- **Tested on:** a Yocto Scarthgap `qemuarm64` emulator and a real Raspberry Pi 3B+, each running our own Yocto
  layer with five realistic faults.
- **Presentation:** [the recorded presentation and demo](docs/presentation/AAI530-Group2-Embedded-Debug-Agent-presentation.mp4)
  (17:26, stored with Git LFS: open it on GitHub and use Download)
- **Headline results:** every real boot log diagnosed correctly by both tiers; four of five QEMU faults fixed and
  proved by a fresh boot, the fifth correctly refused; one fault fixed and verified on the Raspberry Pi with a
  person doing the flashing. Details in [Results](#results).

## How it works

```mermaid
flowchart LR
  IN["Serial log<br/>target profile<br/>source branch"] --> OBS["1 Observe<br/>(code)"]
  OBS --> RT["2 Route<br/>(code)"]
  RT --> TRI["3 Triage<br/>(LLM)"]
  TRI --> CHK["4 Check citations<br/>(code)"]
  CHK --> FIX["5 Fix proposal<br/>(LLM)"]
  FIX --> GATE["6 Gate<br/>(human approval)"]
  GATE --> ACT["7 Apply, build,<br/>flash, boot<br/>(target scripts)"]
  ACT --> VER["8 Verify<br/>(rules, no LLM)"]
  VER -- "fails" --> REC["Restore the<br/>known-good image"]
```

1. **Observe** (`agent/observe/`): cleans the log (ANSI codes, carriage-return redraws), numbers lines exactly as
   `grep -n` does, and pulls out evidence lines by pattern. A boot that completed with no failure evidence stops
   here, and no model is called.
2. **Route** (`agent/decision.py`, `config/capability_map.yaml`): one kind of error stays on the local model; two or
   more go to the cloud. `--privacy` and `--offline` keep everything local.
3. **Triage** (`agent/subagents/triage.py`, `prompts/triage/`): the model must answer in strict JSON, validated
   against a schema: one fault class from a fixed list (`no_boot`, `panic`, `oom`, `failed_unit`, `crash_loop`,
   `hang`, `none`, `unknown`) and the exact log lines that support it.
4. **Check** (`agent/observe/evidence.py`): every cited line is checked word for word against the log, and a
   rule-based classifier gives a second opinion.
5. **Fix proposal** (`agent/fix.py`, `prompts/fix/v1.md`): the cloud model reads the Yocto layer over SSH and
   proposes exact find-and-replace edits. Code checks each edit against the real file, builds a unified diff and
   confirms it with `git apply --check`. The prompt rules out shortcuts such as disabling the failing service.
6. **Gate** (`agent/gate.py`): before changing anything, the agent states its hypothesis, the expected result, what
   would prove it wrong, the exact command and how to recover, and a person answers yes or no.
7. **Act** (`agent/repair.py`, `lab/`): the patch goes on a new branch, and the target profile's own scripts build,
   flash and boot the board and capture its console.
8. **Verify** (`agent/repair.py`): deterministic rules, not a model. The fix's predicted success lines must appear,
   its failure lines and every original evidence line must be gone (timestamps and process IDs masked), and lines
   that also appear in a healthy boot are ignored. If verification fails, the known-good image is restored.

A **target profile** (`lab/profiles/*.yaml`) tells the agent where the source lives and which scripts build, flash,
recover and boot the board. On a physical board (`manual_flash: true`) the agent stops after step 5: a person
applies, builds and flashes, and `eda verify` then checks the next boot with the same rules.

## Results

All batches are published in [`docs/results/`](docs/results/README.md), one CSV and one summary per batch.

| What was measured | Result | Where |
|---|---|---|
| Diagnosis, real `qemuarm64` logs (5 faults, 3 runs each) | 1.00 local, 1.00 cloud | `docs/results/real-*-v2.*` |
| Diagnosis, real Raspberry Pi logs (3 faults and a healthy control, 3 runs each) | 1.00 local, 1.00 cloud; the healthy boot needs no model | `docs/results/real-pi-*-v2.*` |
| Closed loop on QEMU, all five faults | 4 of 5 fixed and verified by a fresh boot, 4 to 6.5 minutes and $0.02 to $0.05 each; the fifth correctly refused | [`docs/results/repairs-v2.md`](docs/results/repairs-v2.md) |
| Raspberry Pi, human in the loop | `logshipper-oom` fixed and verified on hardware | [`docs/demo/pi-demo/`](docs/demo/pi-demo/) |
| Triage prompt v1 to v2, local 8B, 30 synthetic runs | citation fidelity 0.26 to 1.00 | `local-8b-v1`, `local-8b-v2` |
| Hard synthetic logs h1 to h10, built so the regex baseline fails | regex 1 of 10; local 8B 7 of 10 with v2, 6 of 10 with v3 (rejected); cloud 10 of 10 | `hard-*`, `holdout-*` |
| Held-out hard logs (h9, h10) | cloud 1.00, local 8B 0.50 | `holdout-*` |
| Routing rule, 78 logged runs replayed | all-cloud accuracy (0.96) at $0.0136 instead of $0.0209 per log | [`docs/results/routing.md`](docs/results/routing.md) |

Every fix the agent made in the lab is archived as a diff against the known-good source in
[`docs/demo/fix-branches/`](docs/demo/fix-branches/).

## Review it in five minutes (no key, no hardware)

```bash
git clone https://github.com/mohitpalsingh-sd/embedded-debug-agent.git
cd embedded-debug-agent
make setup
source .venv/bin/activate
make test
make demo
eda baseline samples/real/missing-modem-conf.log
eda verify samples/real-pi/demo-oom.log samples/real-pi/demo-oom-fixed.log --fix docs/demo/pi-demo/fix_20261125T040203Z.json --baseline samples/real-pi/golden.log
```

`make test` runs 142 tests against a deterministic mock model, so it needs no network, key or model. `make demo` is a
mock triage of a sample log. The last command replays the Raspberry Pi verification from the recorded demo run: the
failing boot, the boot after the fix, the agent's own fix record and a healthy boot from the same board.

Then, for the evidence behind the results: [`docs/results/`](docs/results/README.md),
[`prompts/CHANGELOG.md`](prompts/CHANGELOG.md), [`docs/demo/`](docs/demo/) and the written report in
[`docs/report/AAI530-Group2-Embedded-Debug-Agent-report.pdf`](docs/report/AAI530-Group2-Embedded-Debug-Agent-report.pdf).

## Requirements

| For | You need |
|---|---|
| The agent and the tests | Python 3.11 or later, on macOS or Linux |
| The local tier | [Ollama](https://ollama.com) running, and `ollama pull llama3.1:8b` |
| The cloud tier | An Anthropic API key; model `claude-sonnet-5-5` by default |
| The lab (optional) | A Linux build host with Yocto Scarthgap 5.0 (we used Ubuntu 22.04), reachable from the agent machine by key-based SSH |
| Real hardware (optional) | A Raspberry Pi 3B+, a microSD card and reader, and a 3.3 V USB-serial cable on the UART pins (6 GND, 8 TX, 10 RX) |

## Setup

```bash
make setup
source .venv/bin/activate
cp .env.example .env
make test
```

`make setup` uses `uv` if it is installed and `venv` plus `pip` otherwise, and installs the `eda` command.

**Credentials.** No key is stored in this repository. Put `ANTHROPIC_API_KEY` in `.env`, which is gitignored;
`.env.example` lists every variable. Without a key, the cloud tier is simply unavailable and the agent stays local.

**Models and prompts.** `EDA_CLOUD_MODEL` (default `claude-sonnet-5-5`), `EDA_LOCAL_MODEL` (default `llama3.1:8b`,
any Ollama tag) and `EDA_TRIAGE_PROMPT`. Every published result uses triage prompt **v2**, which `.env.example` sets.

**The lab.** [`lab/README.md`](lab/README.md) covers building the image, creating the five fault branches, capturing
logs on QEMU and on the Pi, and keeping the build host awake. `eda target check lab/profiles/qemuarm64.yaml` checks a
profile end to end before you use it.

## Usage

```bash
eda triage LOG --platform qemuarm64
eda triage LOG --tier local
eda triage LOG --tier cloud
eda triage LOG --privacy
eda baseline LOG
eda target check lab/profiles/qemuarm64.yaml
eda fix LOG --target lab/profiles/qemuarm64.yaml --source-branch fault/missing-modem-conf
eda repair LOG --target lab/profiles/qemuarm64.yaml --source-branch fault/missing-modem-conf
eda verify OLD_LOG NEW_LOG --fix runs/fix_STAMP.json --baseline GOOD_LOG
```

- `triage` diagnoses a log. Useful options: `--symptom` and `--suspect` (treated as priors, not facts), `--image`
  (checked against the kernel the board actually booted), `--prompt v1|v2|v3`, `--offline`.
- `fix` diagnoses, reads the source over SSH, and proposes a checked patch without changing anything.
- `repair` runs the closed loop with two approvals, one before applying and building and one before flashing and
  booting. `--approve-all` is accepted only for profiles marked `emulated: true`; profiles marked
  `manual_flash: true` are refused.
- `verify` checks a fix that was flashed by hand.

Every run writes a JSON record to `runs/` (gitignored): the verdict, the decision log, tokens, latency, cost, the
patch and the checks.

**Make targets**

| Target | What it does |
|---|---|
| `make test`, `make lint` | Offline tests; `ruff` |
| `make demo`, `make eval` | Mock triage of one sample; mock evaluation of every scenario |
| `make study`, `make hard`, `make v3` | Deployment-study batches, the hard set, and the prompt v3 and held-out runs |
| `make real`, `make real-pi` | The real QEMU and Raspberry Pi logs, on both tiers |
| `make auto`, `make route`, `make route-check` | The routing rule live, simulated from logged runs, and the two compared |
| `make repairs` | The closed loop over all five QEMU faults, approved in advance (emulated targets only) |
| `make plot`, `make report` | Results charts and tables; the PDF report (needs TeX) |

## Repository structure

| Path | Contents |
|---|---|
| `agent/` | `cli.py`; `orchestrator.py` (the triage loop); `decision.py` (routing); `subagents/triage.py`; `fix.py` (fix agent); `repair.py` (closed loop and `verify`); `target.py` (target profiles, SSH runner); `gate.py` (risk tiers T0 to T3); `observe/` (log cleaning, evidence, rule-based baseline); `llm/` (Anthropic, Ollama and mock clients); `schemas.py`; `memory.py`; `cost.py`; `transports/` |
| `prompts/` | Versioned prompts: triage v1, v2, v3 and fix v1, with [`CHANGELOG.md`](prompts/CHANGELOG.md) giving the reason for each change |
| `config/` | `capability_map.yaml` (tiers and the routing rule), `pricing.yaml` |
| `lab/` | The `meta-eda-lab` Yocto layer, the script that creates its five fault branches, build, flash, recovery and capture scripts for `qemuarm64/` and `rpi3/`, and the target profiles |
| `samples/` | Synthetic logs (one per fault class), `hard/` (10 logs built to defeat the regex baseline, two held out), `real/` (QEMU captures: five faults and a healthy boot), `real-pi/` (Raspberry Pi captures, including boots after a fix) |
| `eval/` | `run_eval.py` (triage batches), `run_repairs.py` (closed loop), `route_sim.py` (routing policies replayed), `plot.py`, scenario labels |
| `docs/results/` | Every published batch, `repairs-v2.md`, `routing.md`, `deployment.png` |
| `docs/demo/` | The agent's lab fixes as diffs, and the recorded Raspberry Pi runs (proposal, patch, verification) |
| `docs/report/` | Written report (LaTeX source and PDF) and the prompt and testing appendix |
| `docs/` | `architecture.md` and `.pdf`, `code_map.md`, `explorer.html` (interactive code map) |
| `tests/` | 142 offline tests |
| `faults/`, `probes/` | Fault-corpus format; a read-only T1 probe |

## Evaluation

`eval/run_eval.py` runs labelled scenarios on any tier and records accuracy, accuracy under a misleading user prior,
citation fidelity, consistency across repeats, latency, tokens and cost, next to the rule-based baseline. `--publish`
copies a batch to `docs/results/`; `make plot` rebuilds the table and chart. `eval/run_repairs.py` runs the closed
loop and records, for each fault, whether it was diagnosed, fixed, verified, and restored to the known-good source
exactly. Example:

```bash
python eval/run_eval.py --tiers local --repeats 3 --prompt v2 --label local-8b-v2 --publish
python eval/run_eval.py --tiers cloud --only hard --repeats 3 --prompt v2 --label hard-cloud-v2 --publish
```

## Safety and responsible use

- **A person approves every change.** Actions are classified T0 to T3 before they run. Read-only work runs freely;
  anything that changes the source or the board needs a complete statement (hypothesis, expected result, falsifier,
  command, recovery) and a human yes.
- **Physical boards get proposals only.** `eda repair` refuses `manual_flash` profiles, and approving in advance is
  allowed only on emulators.
- **No unchecked claims.** Citations are verified word for word; fixes are judged by deterministic rules, never by a
  model; a failed fix restores the known-good image; every fix lives on its own branch.
- **Privacy.** Logs can contain customer or proprietary data. Simple logs stay on the local model, and `--privacy` or
  `--offline` keep every log off the cloud. The faults here are our own, on open images.
- **Safe flashing.** `lab/rpi3/flash.sh` refuses NVMe disks, partitions, non-removable devices and anything over
  256 GiB, and erases nothing until you type the device name.
- **Auditable.** Every run is recorded with its verdict, patch, checks, cost and latency.

## Known limitations

- **Passing checks are not proof of the right fix.** For `gnssd-bad-mode` the agent relaxed a bound in the code
  instead of correcting the configuration value, and every check still passed. A person still has to review the patch.
- **Extra edits.** The `missing-modem-conf` patch also added the file to `FILES`, which Yocto did not need.
- **Scope.** The agent only edits the Yocto layer. `data-wrong-device` was caused by the QEMU machine setup, so the
  agent correctly refused to patch the layer, but the fault stayed unfixed.
- **The local model on hard logs.** On logs with two failures, one of them recovered, Llama 3.1 8B often picks the
  wrong one: 0.75 with prompt v2, 0.60 with v3, 0.50 on the held-out logs, against 1.00 for the cloud model. v2
  remains the default.
- **A small test set.** Five lab faults, hard logs written by us, one physical board, and only boot-time failures.
- **No automated flashing on real boards.** The Pi is flashed by hand; serial, ADB and power-control transports are
  interfaces only. Closed-loop runs use SSH to the build host.
- **The fix agent writes its own success criteria.** This is mitigated by also requiring every original evidence line
  to be gone, a login prompt, and comparison with a healthy boot.
- **Repeatability.** Cloud calls use the provider's default sampling, so repeated cloud runs can differ.
- **Simple routing and memory.** The router is one measured rule, not a learned model; case memory matches exact
  signatures only.

## AI use in development

The project was designed and built with Claude (Anthropic) as an assistant in a chat: architecture, code, lab
scripts, evaluation and documentation. Every change was applied by hand as a patch, reviewed, and checked by the test
suite and by real runs on QEMU and the Raspberry Pi. Some suggestions were wrong and were corrected. Masking the
build host's sleep targets made it retry suspend in a loop that filled `/var/log`, so it was replaced with logind
settings (`lab/README.md`). A claim that log line numbers matched `grep -n` was false for logs with carriage
returns; recording the demo exposed it, and iteration 8e fixed it with a test. The full reflection, including the
ethical considerations, is in the report.

## Documentation

- [`docs/report/AAI530-Group2-Embedded-Debug-Agent-report.pdf`](docs/report/AAI530-Group2-Embedded-Debug-Agent-report.pdf): the written report and the prompt and testing appendix
- [`docs/code_map.md`](docs/code_map.md): how the code fits together, and every iteration with the run that motivated it
- [`docs/architecture.md`](docs/architecture.md): the original design document (October 2026), kept for its
  rationale; the report describes the system as built
- [`docs/explorer.html`](docs/explorer.html): an interactive code explorer, an October snapshot of the diagnosis
  pipeline (it predates the fix-and-verify loop)
- [`prompts/CHANGELOG.md`](prompts/CHANGELOG.md): every prompt revision and why it was made
- [`docs/presentation/`](docs/presentation/): the slides, teleprompter and script used to record the
  presentation (open `present.html` in Chrome)
- [`lab/README.md`](lab/README.md): building and running the lab
- [`eval/README.md`](eval/README.md): the evaluation harness

## License

MIT, see [`LICENSE`](LICENSE). The models are covered by their own terms: the Llama 3 community licence for the local
model and Anthropic's API terms for the cloud model.
