# Autonomous Embedded Debug Agent

An LLM-driven agent that diagnoses boot failures and crashes on ARM64 embedded Linux targets
(Yocto, Qualcomm LE, systemd) from the host side — reading serial logs, forming hypotheses,
and testing them through risk-tiered interventions a human can audit. Built for AAI-530
*Large Language Model Engineering* (University of San Diego).

**Who it is for.** Embedded and BSP engineers who get a board that worked on image 1 and fails
on image 2, with a serial log and a hunch as the only evidence.

**Status: Phase 1 (MVP).** T0 passive triage from a captured serial log works end to end, with
both a hosted and a self-hosted LLM tier, a v1 decision model, case memory, and an offline
evaluation harness. Nothing touches a board yet. See the roadmap in `docs/architecture.md`.

## What it does today

```
$ python -m agent.cli triage samples/oom_kill.log --tier mock \
    --symptom "telemetry dies a minute after boot" --image 6.6.52-yocto-standard-image2

╭─ Triage ─────────────────────────────────────────────────────────────────────╮
│ oom  confidence 0.90   tier=local model=mock-triage-v1 attempts=1 ...        │
╰──────────────────────────────────────────────────────────────────────────────╯
  L0021  telemetryd invoked oom-killer: gfp_mask=0x140cca(...)      matches oom signature
  L0045  Out of memory: Killed process 812 (telemetryd) ...         matches oom signature
baseline (rules): oom  agrees=True
MISMATCH: user says image '6.6.52-yocto-standard-image2' is flashed, but the board booted
kernel '6.6.30-yocto-standard'. Check the A/B slot and whether the flash completed ...
```

The pipeline: **intake** (optional symptom, suspected cause, claimed image, build tree) →
**observe** (deterministic log parsing: kernel banner, evidence lines, excerpt) → **decision
model** (no LLM / local / cloud / human, from a capability map plus policy flags) → **Triage
sub-agent** (structured JSON, schema-validated, retried once, escalated on local failure) →
**report** with the rule-based baseline verdict, cost and latency, and a provisional case-memory
entry.

## Repository structure

| Path | Contents |
| --- | --- |
| `agent/` | `orchestrator.py` (deterministic loop), `subagents/` (Triage; others planned), `decision.py` (v1 router), `gate.py` (T0–T3 risk gate), `memory.py`, `intake.py`, `observe/` (log parsing + rule baseline), `llm/` (Anthropic, Ollama, mock clients), `transports/` (replay now; serial/ADB/SSH/power stubs), `cli.py` |
| `prompts/` | One versioned system prompt per sub-agent (`triage/v1.md`) and `CHANGELOG.md` — the prompt appendix is built from this history |
| `probes/` | POSIX `sh` scripts that run on the target; T1 only so far |
| `faults/` | Fault-corpus plan and manifest format (injection scripts arrive in Phase 2) |
| `eval/` | `run_eval.py` harness, `scenarios.yaml` labels; results are gitignored |
| `samples/` | Six synthetic ARM64 serial logs, one per failure class |
| `tests/` | `pytest` suite; runs offline against the mock LLM |
| `docs/` | Architecture document (Markdown + PDF), `code_map.md` (dependency, flow and class diagrams), figures |
| `config/capability_map.yaml` | Decision model v1: default tier per sub-agent |

## Setup

Requires Python 3.11+. The agent runs on macOS or Linux; Yocto builds and `qemuarm64` need a
Linux build host (see "Bench" below).

```bash
git clone <your-fork-url> && cd embedded-debug-agent
make setup                 # uv if installed, otherwise venv + pip; installs `eda` CLI
cp .env.example .env       # then edit: API key, model IDs
make test                  # offline test suite, no model needed
make demo                  # mock triage on a sample log
```

**Credentials.** Nothing in this repository contains a key. The hosted tier reads
`ANTHROPIC_API_KEY` from `.env` (gitignored); the self-hosted tier needs Ollama running locally
or `OLLAMA_HOST` set. `.env.example` lists every variable.

**Models.** Set `EDA_CLOUD_MODEL` (default `claude-sonnet-5-5`; verify current IDs at
https://docs.claude.com/en/docs/about-claude/models) and `EDA_LOCAL_MODEL` (default
`llama3.1:8b`, any Ollama tag). Pull the local model once: `ollama pull llama3.1:8b`.

## Usage

```bash
eda triage samples/panic_early.log                 # auto routing from config/capability_map.yaml
eda triage samples/panic_early.log --tier local    # force Ollama
eda triage samples/panic_early.log --tier cloud    # force the hosted model
eda triage LOG --privacy                            # bars the cloud tier (logs stay on the bench)
eda triage LOG --offline                            # same, by connectivity
eda triage LOG --symptom "..." --suspect "..." --image "..." --good-image "..." --platform qcom-rb3gen2
eda baseline LOG                                    # rule-based verdict only
eda memory list | eda memory promote <signature> <platform>
python eval/run_eval.py --tiers mock                # offline evaluation
python eval/run_eval.py --tiers local,cloud --repeats 3   # the deployment study
```

Every run writes a JSON report to `runs/` (gitignored) with the decision log, token counts,
latency, baseline agreement, and the image-identity check.

## Deployment study

The course question, hosted vs self-hosted, is answered by running the same scenarios under
different models and publishing each batch:

```bash
python eval/run_eval.py --tiers local --repeats 3 --prompt v2 --label local-8b-v2 --publish
python eval/run_eval.py --tiers local --local-model llama3.2:3b --repeats 3 --prompt v2 --no-escalation --label local-3b-v2 --publish
python eval/run_eval.py --tiers local --local-model llama3.2:3b --repeats 3 --prompt v2 --label tiered-3b-cloud-v2 --publish
python eval/run_eval.py --tiers cloud --repeats 3 --prompt v2 --label cloud-v2 --publish
python eval/run_eval.py --tiers local --temperature 0.7 --repeats 5 --prompt v2 --label local-8b-t07 --publish
python eval/plot.py      # docs/results/deployment.png and docs/results/README.md
```

**Hard scenarios** (`samples/hard/`) are built so the regex baseline is wrong or blind; `--only hard` runs
just those, `--ids` runs named scenarios, and every summary splits accuracy by difficulty next to the baseline.
Two of them (h9, h10) were written before prompt v3 and are reported as held out:

```bash
python eval/run_eval.py --tiers local --only hard --repeats 3 --prompt v2 --no-escalation --label hard-local-8b-v2 --publish
python eval/run_eval.py --tiers cloud --only hard --repeats 3 --prompt v2 --label hard-cloud-v2 --publish
```

`--publish` copies the batch to `docs/results/<label>.csv` and `.summary.json`, which is what the
report and appendix cite. Each summary reports accuracy, the regex baseline, accuracy under a
misleading prior, evidence fidelity, consistency across repeats, latency, tokens, errors, and
dollar cost once you copy current rates into `config/pricing.yaml` (left empty on purpose).
A run that fails is recorded as an error row; the batch carries on. By default a local call that fails
twice escalates to the cloud, which is the tiered design at work; `--no-escalation` gives pure local
numbers instead. A preflight check catches a missing model or key before the batch starts. Current results:
[`docs/results/`](docs/results/README.md).

**Fixes (iteration 7).** `eda fix LOG --target PROFILE` diagnoses a failing boot, reads the target's source
tree over SSH, and proposes a fix as exact edits that are checked against the real files and turned into a
patch, which `git apply --check` verifies without changing anything. A target profile names the host, the
source tree and one script each for build, flash, recovery and boot. The `lab/` folder holds a Yocto layer
with five real faults on qemuarm64 and the scripts to build, boot and capture them; see `lab/README.md`.
`eda repair` closes the loop (iteration 8): after the proposal it applies the patch on a new branch, builds,
flashes, boots and verifies the fix against a fresh boot log, with your approval before applying and before
flashing; a fix that does not verify is rolled back to the known-good image. `make repairs` runs it over all
five lab faults; approving in advance is allowed only on a profile marked `emulated: true` (QEMU).

**Physical hardware (iteration 8d).** The same faults run on a Raspberry Pi 3B+, captured over a serial cable
(`lab/rpi3/`, `make real-pi`). Its card is written by hand, so `eda repair` refuses the Pi's profile; instead
`eda fix` proposes the change, a person applies, builds and flashes it, and `eda verify OLD_LOG NEW_LOG --fix ...`
checks the next boot with the same deterministic rules.

**The routing rule.** For triage, the decision model sends a log to the cloud when the regex scan finds two
or more different kinds of error, and keeps it local otherwise (`config/capability_map.yaml`, set to `null`
to switch it off). `--privacy`, `--offline`, a spent cloud budget or a missing `ANTHROPIC_API_KEY` keep the
log local; `--tier local|cloud` bypasses the rule. Every run reports why it went where it did. `make auto`
runs it live over all scenarios and `make route-check` compares the result with the replay's prediction.

**Routing policies** can be tried without calling a model: `eval/route_sim.py` replays logged local and cloud
runs of the same scenarios and reports what each rule (all local, all cloud, "competing evidence tags go to
the cloud", ...) would have scored and cost. `make route` writes `docs/results/routing.md`.

To understand the code itself, open `docs/explorer.html` in a browser, or read `docs/code_map.md`.

## How the design decisions show up in code

- **User context is a prior, not truth** — `prompts/triage/v1.md` rules 2–3; the misleading-prior
  scenarios in `eval/scenarios.yaml`; `intake.check_image_identity`.
- **Decision model chooses compute, never actions** — `agent/decision.py` vs `agent/gate.py`,
  tested separately.
- **Read-only by default** — `gate.classify` reclassifies any write in a declared T1 to T2;
  T3 never executes (`tests/test_gate.py`).
- **Provenance-tagged, provisional memory** — `agent/memory.py`; only a human-promoted entry can
  serve the no-LLM route.
- **Cost is a first-class output** — `CallRecord` on every call; the eval harness aggregates it.

## Bench

Two machines. The MacBook (or any laptop) runs the agent, Ollama, serial over `/dev/cu.*`,
`adb`, and SSH. A Linux build host runs Yocto, `qemuarm64`, and the cross toolchain: BitBake is
Linux-only and needs a case-sensitive filesystem. An ARM64 cloud instance works well for the
build host because QEMU gets KVM there.

## Testing

`make test` runs the suite against the deterministic mock client, so it needs no model, key, or
network. Coverage today: log parsing and the rule baseline on all six samples; decision-model
routing under policy flags, budget, and escalation; the risk gate; end-to-end triage with retry,
image-mismatch reporting, platform-scoped memory, and the trusted-memory no-LLM route.

## Known limitations (Phase 1)

- Only the Triage sub-agent exists; Hypothesis, Probe, Verify, Regression and Skeptic are
  specified in `docs/architecture.md` but not implemented.
- Only the replay transport works; serial, ADB, SSH and power control are interface stubs.
- Sample logs, easy and hard, are synthetic. Real `qemuarm64` and board captures replace them in Phase 2.
- The decision model is a table plus one measured rule (v1.5). The learned router needs more labelled runs.
- Dollar costs need current rates in `config/pricing.yaml`; until then only tokens and latency are reported.
- At temperature 0 repeated runs give identical answers, so consistency is measured with `--temperature`.
- Temperature applies to the local tier only. Anthropic's SDK and current API no longer accept sampling
  parameters, so cloud runs use the provider's default sampling and cannot be made fully repeatable.
- Memory lookup is exact-signature; similarity retrieval is planned.
- No live-target claim is made yet. The architecture is designed for any ARM64 target; the
  project will claim only the boards it is actually tested on.

## Responsible use

The agent is read-only by design at this stage. When live probes arrive, every intervention is
classified T0–T3 before it reaches a transport: T1 runs automatically, T2 requires a complete
pre-approval statement and a human yes, and T3 is never executed by the agent. Logs can contain
proprietary or customer information; `--privacy` keeps them on the bench, and the fault corpus
uses only team-generated faults on open images.

## AI use in development

Design, scaffolding and initial code were developed with an LLM assistant; every suggestion was
reviewed, and the test suite is the verification record. A full reflection accompanies the final
submission.

## License

To be chosen by the team before publication (MIT or Apache-2.0 recommended for a portfolio repo).
