> **Note, December 2026.** This is the original design document from October 2026, kept for its rationale. The
> fix, repair and verify steps and the Raspberry Pi lab have since been built; live probes, the Skeptic and power
> control remain planned. The system as built, and its results, are in [`report/AAI530-Group2-Embedded-Debug-Agent-report.pdf`](report/AAI530-Group2-Embedded-Debug-Agent-report.pdf).

---
title: "Autonomous Embedded Debug Agent — Architecture Vision"
subtitle: "AAI-530 Large Language Model Engineering · Team design document"
date: "2026-10-22 · Mohit and team"
---

## Vision

An autonomous debug agent that diagnoses boot failures and crashes on physical ARM64 Linux targets, tests its own hypotheses by probing the live board, learns from every case, and tells you which build change introduced a regression.

**Who it serves.** Embedded and BSP engineers working on Yocto, Qualcomm LE, and systemd-based targets, from Qualcomm, NVIDIA, NXP and similar ARM64 silicon. Their daily reality: a board that worked on image 1 fails on image 2, and the only evidence is a serial log and a hunch.

**Why it is unsolved.** Every published LLM debugging agent works where mistakes are free: kernel source in an emulated VM, or the message traces of a software agent system. None operate on a deployed physical target that may be hung, unreachable, or one bad write away from a brick. That gap is the project.

**The core idea in one line.** Put the intelligence on the host so a crashed target cannot take it down, then run a scientist's loop against the board: observe, hypothesize, test the hypothesis with a risk-tiered intervention, confirm or refute, and remember what was learned.

## Positioning against prior work

The methods we use are established; the setting is not. Each pillar of this design has strong prior art in a revertible software environment, and none of it has been carried to live hardware.

| Prior work | What it does | Where it intervenes | What we change |
| --- | --- | --- | --- |
| [DoVer](https://arxiv.org/abs/2512.06749) (ICLR 2026) | Do-then-Verify: form a failure hypothesis, intervene, confirm or refute | Messages and plans of an LLM multi-agent system | Same loop, but the intervention lands on a physical board and can be irreversible |
| [KAGENT](https://arxiv.org/abs/2504.20412) | Hypothesis-scaffolded kernel crash repair, Edit-Compile-Test | Kernel source in the kGym++ gym | We never patch source; we probe and test a running image |
| [AgenTracer](https://arxiv.org/abs/2509.03312) (ICLR 2026) | Programmatic fault injection to build labeled failure traces | Agent execution traces | Same labeling trick, applied to real boot failures we inject ourselves |
| Kernel agents in QEMU (K-Repro, STARK, AUTODRIVER) | Reproduce and fix kernel bugs | Emulated VMs | Our target is a deployed board with vendor BSP, bootloader and peripherals |
| Microsoft .NET perf agent ([dotnet/perf-autofiling-issues](https://github.com/dotnet/perf-autofiling-issues)) | Regression attribution with separate finding and regression confidence; a second agent disputes overconfident culprits | Git commits in one repo, x64 CI | We bisect Yocto build metadata across many layers for functional boot failures, and we borrow the skeptic agent |

The one-sentence claim for a paper: **intervention-driven debugging where intervention is physically consequential**, which is why risk-tiering of interventions is the core contribution rather than a safety afterthought.

## Design principles

Seven rules govern every component. When a design question comes up later, the answer should follow from one of these.

1. **Intelligence lives on the host.** The target is the patient, never the doctor. A crashed board cannot take down the thing diagnosing it.
2. **Read-only by default, write by exception.** Observation and read-only probes flow freely. Anything that changes target state passes a gate, and the gate gets stricter as the risk rises.
3. **Every intervention is a stated experiment.** Before the agent touches the board it writes down the hypothesis, the expected observation if true, and the recovery path if the board hangs. A human approves an experiment, not an opaque action.
4. **Learned knowledge carries provenance.** A root cause confirmed by bisection is not the same as one inferred from a log. Memory entries record how they were established and on which platform, and become trusted only after human validation.
5. **Common core, vendor adapters.** Kernel panic formats, systemd state, device tree and Yocto buildhistory are shared across silicon. Boot chains, flashing tools and vendor subsystems are not, and live behind an adapter interface, exactly as a BSP sits under a common kernel.
6. **Claim only what was tested.** The architecture is designed for any ARM64 target; the paper claims the boards it was run on and documents the extension path for the rest.
7. **User context is a prior, not ground truth.** The symptom a user describes, the image they believe is flashed and the cause they suspect all speed up diagnosis, and all can be wrong. Each enters as a ranked candidate the evidence can overturn, and a claimed image is checked against what the board actually reports.

## System architecture

![System architecture: optional intake, host with decision model, connection layer, target, build tree](diagrams/architecture.svg)

Optional user context enters first: a symptom description, the flashed image, a build source path. The host runs the orchestrator, six sub-agents, case memory and a decision model that picks local, cloud or no LLM for each call; four channels reach the board, and only serial sees a failed boot as it happens. A human approver gates every T2 experiment, and the Yocto build tree gives the agent buildhistory for regression ranking and `vmlinux` for decoding stack traces, all read-only.

## Connection layer

Four channels connect host to target, and each needs the target to be alive to a different degree. The agent detects which channels a given board offers at session start, because ADB is not universal: Qualcomm LE boards expose it, Jetson and i.MX boards typically offer serial and SSH only.

| Channel | Target must be | Gives the agent | Role in the design |
| --- | --- | --- | --- |
| Serial / UART | Powered, nothing more | Bootloader output, kernel boot log, panic text, early-boot state | The always-on witness; the only channel that sees a boot failure as it happens |
| ADB (USB) | Userspace up far enough to run `adbd`; no network needed | `adb shell`, `adb push`, `adb pull` | The injection transport: push a probe, run it, pull the result |
| SSH | Userspace up and network stack configured | Full shell, file transfer | Fallback transport on boards without ADB; richer tooling once networking is up |
| Power / reset control | Any state, including hung | Hard reset, power cycle | Recovery after a failed T2 experiment; required before any T2 is approved |

Two systemd facts make crash-on-boot tractable even without a live board. `journalctl -b -1` reads the previous boot's journal from the current boot when the journal is persistent, so a target that crashed and recovered still tells its story. `systemctl --failed`, unit dependency trees and restart counts give structured failure state rather than free text to parse.

## Orchestrator, sub-agents and model tiers

One orchestrator on the host runs the loop and delegates to six narrow sub-agents. Each sub-agent has one job, one prompt, and one output format, which keeps prompt iteration and testing tractable. Before any of them run, the orchestrator takes whatever context the user offers.

**Session intake.** Every input is optional. More context means a faster, narrower search; no context means the agent starts from the logs alone.

| Input | What it unlocks | If absent |
| --- | --- | --- |
| Symptom description | A prior for Triage and Hypothesis ranking | The agent reads the logs cold |
| Image identity, ideally a good and a failing build | Case-memory retrieval for that platform; Regression starts at once rather than after triage; the claimed image is checked against the `Linux version` banner on serial and `/etc/os-release` on the target, because a wrong A/B slot or a flash that did not take is a common root cause in itself | The agent reads identity from the target |
| Build source path, the Yocto build tree | Host-side read-only tooling: `scripts/decode_stacktrace.sh` against `vmlinux` turns oops addresses into `file:line`; device-tree and `.config` inspection; buildhistory diff; the image manifest; the driver source around a crash offset | Hypothesis works from log text; regression ranking is unavailable |

Reading source as evidence is not patching it. Build-tree work touches the host only, so it is T0 and ungated, and the rule that the agent never modifies source or applies a fix is unchanged.

| Sub-agent | Input | Output |
| --- | --- | --- |
| Triage | Serial log, previous-boot journal, dmesg, and the stated symptom if one was given | Failure class (panic, OOM, failed unit, hang, no boot) and the evidence lines |
| Hypothesize | Triage result, retrieved similar cases from memory, the decoded stack trace when a build tree is available, and the user's suspected cause as one candidate among others | Ranked root-cause hypotheses, each with the observation that would confirm it |
| Probe / Inject | Chosen hypothesis, board capabilities | A proposed intervention with its risk tier and pre-approval statement |
| Verify | Intervention result, expected observation | Confirmed, refuted, or inconclusive, with reasoning |
| Regression analyzer | buildhistory diff between good and bad image, failure class | Ranked candidate changes and a proposed bisection plan |
| Skeptic | Any attribution before it is reported or stored | Confidence downgrade and flags such as unverified-culprit when evidence is thin, or user-prior-contradicted when the evidence disagrees with the stated symptom |

**Three model tiers, one decision model.** Before every LLM call, a decision model chooses which tier answers it, or whether an LLM is needed at all, from signals available at that moment and from policy constraints the session carries. The capability map measured during evaluation is its training data, not a guess.

- **On-target monitor.** A tiny model or statistical detector that runs while the board is healthy, watching memory growth, OOM pressure and noisy correlated signals for warning signs. Its job ends when the system fails; it is a canary, not a diagnostician.
- **Host-local model.** An open-weight quantized model served by Ollama on the host. Handles triage and routine hypotheses offline, at fixed cost, and keeps logs on the bench.
- **Cloud frontier model.** Escalation tier for complex multi-step reasoning, regression ranking across a large diff, and anything the local model scores poorly on in the capability map.

**The decision model.** It is a small classifier, not an LLM, and it answers one question per call: what is the cheapest route that will get this right? It runs in front of every sub-agent call and logs its choice and its inputs, so the deployment study can audit it afterwards.

| Route | Chosen when | Example |
| --- | --- | --- |
| No LLM | A trusted case-memory entry matches the signature exactly, or a deterministic tool answers the question | A panic signature already bisected on this platform; a stack trace that `decode_stacktrace.sh` resolves |
| Local LLM | The predicted probability that the local model succeeds clears the threshold set for this sub-agent | Triage on a clean serial log with a clear panic |
| Cloud LLM | Predicted local success is low, the local answer failed schema validation, or Verify came back inconclusive | Hypothesis over a noisy log with no stack trace; a large buildhistory diff |
| Human | Policy forbids both tiers, or the loop has spent its budget | An offline bench with a privacy flag that bars cloud; three refuted hypotheses in a row |

**Its inputs are only what is known before the call.** Which sub-agent is asking, the fault class once Triage has run, log length and noisiness, whether a decoded stack trace exists, the similarity of the nearest memory hit, the local model's calibrated confidence, and the session's policy flags: connectivity, a privacy restriction on the logs, the cost and latency budget. Policy flags are hard constraints; everything else feeds the prediction.

**Where its training data comes from.** The deployment study already runs every scenario under all-local and all-hosted, so each call carries a free label: was the local answer good enough? A logistic regression or small gradient-boosted model on those labels is the version-two decision model; version one is the capability-map table. Sweeping its threshold traces a cost-against-accuracy frontier, which is the headline chart for MLO 3 and the same curve shape as the AAI-501 cost-benefit frontier.

**What it never decides.** The decision model chooses compute, never actions. Tiers T0 to T3 and the human gate belong to the tier gate alone.

## Risk-tiered intervention loop

Not all interventions are equal, so the gate is graduated. The agent classifies every proposed action into a tier before anything reaches the board, and the tier decides who approves it.

| Tier | What it is | Example | Changes target state | Approval |
| --- | --- | --- | --- | --- |
| T0 Observe | Read logs, journal and dmesg; read build-tree artifacts on the host | `journalctl -b -1`; `decode_stacktrace.sh` with `vmlinux` | No | None |
| T1 Read-only probe | Push and run a script that only reads | Dump `/proc/meminfo`, `systemctl --failed`, `lsmod` | No persistent change | Automatic |
| T2 Controlled fault test | Induce a condition to confirm or refute a hypothesis | Memory-pressure test to confirm an OOM theory; revert one candidate change and retest | Yes, runtime state; may hang the board | Human approves the stated experiment |
| T3 Candidate fix | A change intended to resolve the failure | systemd unit override, kernel parameter, config edit | Yes, persistent | Agent proposes only; a human applies; agent verifies |

**The pre-approval statement.** A T2 request is refused by the orchestrator unless it carries all four fields, and the human sees exactly these before approving:

1. Hypothesis under test, in one sentence.
2. Expected observation if the hypothesis is true, and what refutes it.
3. The intervention, as the exact command or script.
4. Recovery precondition: power or reset control is available, and persistent state is protected.

This turns approval into a review of an experiment rather than a rubber stamp, and it is the same discipline an experienced engineer applies by hand.

**Two kinds of injection, kept apart.** The team injects faults into a known-good image to build the labeled test corpus, so ground truth is known because we caused it. The agent injects T1 and T2 probes as its diagnostic technique. The first builds the exam; the second is what sits the exam.

## Memory and learning

The agent gets better with each case through a case memory the orchestrator consults before hypothesizing. Three forms of learning are on the table, and only the first is cheap enough to be core.

| Form | What is stored | Course scope | Why |
| --- | --- | --- | --- |
| Episodic case memory | Symptom signature → root cause → resolution, with provenance and platform tags | Core | Built fresh for this project as a JSON store (`agent/memory.py`), following the memory pattern of the team's earlier Investment Research Agent; no code reused |
| Skill library | Diagnostic procedures that worked, saved as named reusable probe sequences | Stretch | Voyager-style procedural learning; agent skills are a mainstream pattern in 2026 |
| Fine-tuning the local model | Updated weights from accumulated sessions | Out | Needs data and compute beyond a course; honest future work |

**Every memory entry carries four fields.**

- **Provenance**: how the root cause was established. Bisected-and-confirmed outranks confirmed-by-T2 outranks inferred-from-logs.
- **Confidence**: the Skeptic's score at the time of storage.
- **Platform**: SoC, vendor layer and kernel version, so a Qualcomm finding is never retrieved as a fact about an NXP board.
- **Stated symptom**: how the user described the failure, kept beside the confirmed cause, so the memory learns how people describe problems as well as what caused them.

**A learning agent can learn wrong.** The failure path is simple: a hypothesis, a flawed T2 test that appears to confirm it, storage, then every later session biased toward it. Three defenses close it. The Skeptic reviews every attribution before storage. New entries are stored as provisional. An entry is promoted to trusted only after a human validates it, which is also the human-oversight requirement of the course made structural.

**The research bridge.** A growing case memory costs context tokens on every retrieval, which is exactly the tradeoff the AAI-501 memory study measured: roughly 18% more tokens for roughly 20% higher task completion under hosted pricing. Whether that tradeoff holds when the cost unit is GPU-seconds on a self-hosted model is an open question this project can answer inside its deployment study.

## Regression analysis: image 1 worked, image 2 fails

When a known-good image is followed by a failing one, the agent correlates the failure with what changed between the builds and ranks the likely culprits. It does not assert a cause; it ranks candidates with reasoning and proposes how to confirm the top one.

**Yocto already records the change space.** The `buildhistory` class, enabled in `local.conf`, records package versions, image contents, recipe source revisions and configuration for every build, and `buildhistory-diff` flattens two builds into one readable diff ([Yocto reference manual](https://docs.yoctoproject.org/ref-manual/classes.html)). Kernel `.config` diffs and device-tree diffs come from the same build tree. The agent reasons on top of this; it does not invent a diff mechanism.

**The analysis runs in four steps.**

1. Collect the metadata diff: recipe SRCREV changes, package version bumps, kernel config changes, device tree changes, layer revision changes.
2. Take the failure class and evidence lines from Triage.
3. Correlate: a USB enumeration failure points at a changed USB PHY driver config or a modified USB device-tree node far more than at three unrelated package bumps. Output a ranked list, each candidate with the evidence that links it to the symptom.
4. Propose a bisection plan: which single candidate to revert first, and what observation confirms it.

**It can start before triage finishes.** When the user supplies a good and a failing image at intake, the analysis runs in parallel with triage rather than after it, so ranked candidates are ready by the time the first hypothesis forms.

**Bisection is hypothesis testing.** Reverting one candidate change and retesting is a T2 intervention with a stated hypothesis and expected observation. The regression analyzer therefore needs no machinery of its own; it feeds the loop that already exists.

**The Skeptic applies here most of all.** Following the pattern in Microsoft's production regression agent, every attribution carries separate finding confidence and regression confidence, and a culprit that has not been bisected is reported as speculative, never as found.

**Scope line.** Metadata-diff ranking and a proposed bisection plan are in. Automatically building, flashing and testing intermediate images is out: it is slow, vendor-specific, and a project of its own.

## SoC-agnostic vendor adapter layer

The agent is built like a BSP: a common core that reasons about Linux, systemd and Yocto, with a thin adapter per silicon vendor for what differs. Adding a vendor means writing an adapter, not touching the core.

| Concern | Common across ARM64 Linux | Vendor-specific, behind the adapter |
| --- | --- | --- |
| Kernel failure signals | Panic, oops and OOM-killer formats, dmesg structure | Vendor driver and subsystem log signatures (Qualcomm remoteproc and QMI, Tegra drivers, i.MX drivers) |
| Init and services | systemd units, journal, dependency trees, restart counts | Vendor services started at boot and their expected order |
| Hardware description | Device tree as the source of truth | Vendor DT bindings and overlays |
| Build metadata | Yocto buildhistory, bitbake recipes, layer structure | The vendor meta-layer (meta-qcom, meta-tegra, meta-freescale) |
| Boot chain | A log appears on serial | XBL and ABL on Qualcomm, UEFI chain on newer Jetson, U-Boot on NXP; each stage's normal log differs |
| Transport | Serial is universal | ADB on Qualcomm LE; SSH-only on Jetson and i.MX; detected at session start |
| Flashing and recovery | A reset line or power switch | QFIL, fastboot and EDL; `flash.sh`; `uuu` |

**The adapter interface** is small: a boot-stage grammar (what a healthy boot log looks like at each stage), a transport capability list, a set of vendor-subsystem failure signatures, and the flashing and recovery commands. Case memory is tagged with the adapter that produced each entry.

**What we claim.** The core is designed for any ARM64 target. The course deliverable validates it on the boards the team owns, states which, and documents the adapter interface so a second vendor is a bounded task. A claim of "works on any SoC" without a board to show for it is the kind of overreach this team's own prior work was built to catch.

**A bonus for MLO 4.** Target compute varies by vendor: a Jetson carries a GPU that can run a far more capable on-target monitor than a Qualcomm IoT part or an i.MX. Deployment strategy therefore differs by SoC, which is the learning outcome's "different application contexts" made concrete.

## Safety architecture

Safety here is structural, not a disclaimer: five mechanisms bound what the agent can do to a board and to its own memory, and six rules are absolute.

**Five mechanisms.**

1. **The tier gate.** Every proposed action is classified T0 to T3 before it reaches a transport. T1 runs; T2 waits for a human; T3 never executes.
2. **The pre-approval statement.** No T2 without hypothesis, expected observation, exact command and recovery precondition, all shown to the approver.
3. **The Skeptic.** An independent sub-agent that reviews every attribution before it is reported or stored, downgrades confidence and raises flags when evidence is thin.
4. **Provisional memory.** New knowledge is stored as provisional with provenance; promotion to trusted requires human validation.
5. **Prior handling.** The user's suspected cause and claimed image enter as candidates, never as the frame. The Skeptic raises `user-prior-contradicted` when the evidence and the stated symptom disagree, and a claimed image is checked against the board before any hypothesis is formed.

**Six hard rules.**

- The agent never flashes an image, modifies persistent storage, or applies a fix on its own.
- The agent never runs a T2 test without a verified recovery path.
- The agent never reports a root cause as confirmed unless a T2 test or a bisection confirmed it; otherwise it is ranked and labeled speculative.
- The agent never retrieves a memory entry for a different platform tag as if it applied.
- The agent never adopts the user's suspected cause as its frame; it ranks it against the evidence like any other hypothesis.
- Every action and its tier is logged with the approving human's decision, so the session is auditable afterwards.

**Why this is the contribution, not the overhead.** Prior intervention-driven debuggers never needed this because their mistakes could be undone. On hardware they cannot, so the gate design is what makes the method usable at all.

## Evaluation plan

Ground truth is free here: the team breaks a known-good image on purpose, so every test scenario has a known root cause. The agent is scored on whether it finds it, how fast, at what cost, and how often it claims more than it proved.

**The labeled fault corpus.** Starting from a known-good Yocto or LE image, inject one fault per scenario and record the cause. Target 20 to 30 scenarios across the failure classes the agent must handle.

| Failure class | Example injected faults |
| --- | --- |
| No boot | Corrupted device-tree overlay, missing kernel module the rootfs needs, bad bootargs |
| Panic early in boot | Removed storage driver, wrong root device |
| Failed systemd unit | Broken unit dependency, missing binary, bad config path, unit timeout |
| Crash loop | Service that segfaults on start, restart-limit hit |
| OOM | Leaking service, memory cgroup limit too low, oversized tmpfs |
| Regression | Image 2 = image 1 plus one recipe bump or kernel config change that causes any of the above |
| Misleading prior | Any fault above, with the user stating a different suspected cause at intake |
| Image identity mismatch | Good image claimed, failing image actually flashed; wrong A/B slot booted |

**Metrics.**

- **Root-cause accuracy**: injected cause in the agent's top-1 and top-3 ranked hypotheses.
- **Time to diagnosis** and number of interventions used, by tier.
- **Overclaim rate**: how often the agent reports a cause as confirmed without a confirming T2 or bisection. The Skeptic's job is to drive this toward zero.
- **Anchoring resistance**: root-cause accuracy with a misleading user prior compared with no prior. A large gap means the agent is agreeing with the user instead of reading the board.
- **Cost per session**: tokens and dollars on the cloud tier, GPU-seconds and latency on the local tier.
- **Regression ranking**: rank of the true culprit change among candidates.

**Baselines.** Two comparisons make the contribution measurable. Passive log-only triage with no interventions shows what T1 and T2 probing adds. A single frontier-model prompt with the raw logs shows what the orchestrated loop adds over simple prompting, which is the comparison the course rubric asks for directly.

**Repeats.** Each scenario runs several times per configuration, because single runs of a stochastic agent prove nothing. The AAI-501 harness's repeat-and-model methodology applies as is.

## Deployment study and MLO mapping

The deployment comparison is not bolted on; the architecture needs it to configure its own router. The whole evaluation corpus runs under the configurations below, and the per-sub-agent results become the capability map the decision model reads.

| Configuration | Models | What it answers |
| --- | --- | --- |
| All-hosted | Frontier API model for every sub-agent | The quality ceiling and the per-session dollar cost |
| All-local | Quantized open-weight model via Ollama for every sub-agent | Whether an offline bench with no API spend can do this at all, and where it fails |
| Tiered by table | The capability-map table assigns each sub-agent task a tier | The static cost-quality tradeoff, and the version-one product configuration |
| Decision-model routed | A learned router chooses local, cloud or no LLM per call, under the session's policy flags | The cost-accuracy frontier as the threshold sweeps, and how close a learned policy gets to the hosted ceiling at local cost |

**Mapping to the four learning outcomes.**

| MLO | How this project exercises it |
| --- | --- |
| MLO 1: hosted vs self-hosted | The configurations above, measured per sub-agent task on the same corpus |
| MLO 2: optimization techniques | Quantization level of the local model as a studied factor (for example 4-bit vs 8-bit), its effect on triage and hypothesis quality, and the on-target monitor as the extreme case of a small model |
| MLO 3: cost-performance tradeoffs | Dollars per session on the cloud tier against GPU-seconds, VRAM and latency on the local tier; latency matters because a debugging loop is interactive |
| MLO 4: deployment strategies by context | A connectivity-constrained bench, a privacy-sensitive customer board, and SoCs with very different on-target compute each favor a different configuration |

**The question only this project can ask.** Case memory grows with every session and costs context on every retrieval. Under hosted pricing that is a token bill; under self-hosting it is KV-cache memory and latency on a fixed GPU. Whether memory still pays for itself when the cost unit changes is unmeasured anywhere, including in the team's own AAI-501 paper, which flagged the open-weight arm as future work.

## Scope for the course deliverable

The full vision is several semesters of work, so the course builds a chosen core with the architecture designed for everything else. Each component below is in, stretch, or out, and the roadmap at the end of this document shows the phases and gates.

| Component | Course scope | Note |
| --- | --- | --- |
| Session intake: optional symptom, image identity and build source path | Core | Cheap to build; it is requirement #4's user-provided background and structured inputs, verbatim |
| T0 passive triage from serial and journal | Core | Works from captured logs alone; no live board needed to start |
| T1 read-only probes over ADB or SSH | Core | First live-board capability |
| Episodic case memory with provenance and platform tags | Core | Built fresh; JSON store in `agent/memory.py` |
| Regression ranking from buildhistory diff | Core | Requires buildhistory enabled on the team's builds |
| Deployment study across the routing configurations | Core | This is the course's own subject |
| Decision model: capability-map table in v1, learned router in v2 | Core (v1), Stretch (v2) | v1 is a config file; v2 trains on labels the deployment study produces anyway |
| Risk-tiered gate with T2 fault tests | Stretch | The paper's most interesting result; needs power control on the bench |
| Skeptic agent | Stretch, high value | Small to build, large effect on overclaim rate |
| Skill library | Stretch | Only after case memory is proven |
| Vendor adapter architecture | Design in now | Validate on owned boards only |
| On-target monitor model | Stretch | Depends on which boards are available |
| Automated multi-image bisection | Out | Documented future work |
| T3 autonomous fixes | Out | Agent proposes, human applies, always |
| Fine-tuning the local model | Out | Documented future work |

**Decision rule when time runs short.** Protect T0, T1, case memory and the deployment study. Everything in the stretch rows is additive; losing one does not break the others.

## Mapping to the AAI-530 project requirements

Every one of the six required elements is met by a component that would exist anyway, and the two most heavily weighted rubric criteria, the repository and the documentation at 25% each, are served by artifacts the project produces as a side effect of doing the work.

| Requirement | How this project meets it |
| --- | --- |
| 1. Applied LLM use case | Embedded and BSP engineers diagnosing boot failures and regressions on physical targets; a daily professional workflow with a clear audience |
| 2. LLM integration | Hosted frontier model via API plus a self-hosted open-weight model via Ollama, both documented with the model, version and quantization used per sub-agent |
| 3. Prompt or instruction customization | One prompt per sub-agent with a structured output schema; the pre-approval statement is itself a prompt template; the appendix records each revision and the test failure that motivated it |
| 4. Context, evaluation, or safety feature | All three: context from uploaded logs, buildhistory diffs and retrieved cases, plus user-provided background and build artifacts as structured inputs; evaluation across deployment configurations; the risk-tiered gate, Skeptic and provisional memory as safety features |
| 5. Testing and evaluation | The labeled fault corpus, the metrics and the two baselines in the Evaluation plan, with repeats |
| 6. Documentation, AI use, ethical reflection | This document seeds the design documentation; the ethics section has real material in an agent that takes physically consequential actions |

**Rubric criteria and what feeds them.**

| Criterion | Weight | What the project naturally produces |
| --- | --- | --- |
| GitHub repository | 25% | Harness, sub-agent prompts, fault-injection scripts, sample serial logs and outputs, test results, README with setup and limitations |
| Project documentation | 25% | This architecture document plus results, limitations and recommendations |
| Prompt and testing appendix | 20% | Prompt revision history per sub-agent, the fault corpus, selected transcripts of confirmed and refuted hypotheses |
| AI use and ethical reflection | 10% | Autonomy boundaries, human oversight, what happens when the agent is wrong on hardware, privacy of customer logs, and how AI tools were used and verified during development |
| Presentation and demonstration | 20% | A live demo: break a board, watch the agent triage, probe, propose a T2 test, get approval, confirm the cause |

**Deliverables checklist.** The submission is four artifacts; each line is a must-have the rubric or the deliverables brief names.

- [ ] **Repository**: public or shared with the instructor; source, prompts and templates, sample inputs and outputs, test and evaluation materials, this document; a README with purpose, structure, setup, required tools and services, model and API used, major files, known limitations, and the steps a reviewer follows to run it; no credentials anywhere, with the README naming the environment variables instead.
- [ ] **Project document**: title, purpose and users; problem; models and APIs; prompt strategy; context, evaluation and safety features; system design; test scenarios; results and revisions; limitations and failure modes; ethics and responsible use; how AI tools were used in development; recommendations. This document covers the design half; results, revisions and the AI-use reflection are added as the work lands.
- [ ] **Prompt and testing appendix**: every sub-agent prompt with its revision history and the test failure behind each revision, the pre-approval template, the fault corpus, and selected transcripts of confirmed and refuted hypotheses.
- [ ] **Recorded presentation, 10 to 15 minutes**: an introduction of at most five minutes covering problem, users, design, LLM integration, customization, evaluation, limitations and responsible use; then at least five minutes of the system running. Recommended demo scenario: the misleading-prior case on an injected OOM, because one pass shows intake, triage, a T2 approval and the Skeptic overriding the user's theory, with inputs and outputs visible throughout.

## Team roles

The project splits cleanly along the host-target boundary: the target layer needs embedded expertise, the LLM-engineering layer does not, and the second is where the course's learning outcomes live. Nobody is left with a minor role.

| Layer | Owner | Work |
| --- | --- | --- |
| Target and bench | Mohit | Board setup, serial, ADB and power-control wiring, LE and systemd failure-mode expertise, designing and injecting the fault corpus, writing the vendor adapter for owned boards, defining the risk tiers |
| Orchestration | Teammate | Orchestrator, sub-agent prompts and output schemas, the tier gate and pre-approval flow, case memory integration |
| Deployment study | Teammate | Ollama setup and quantization variants, the configuration runs, cost and latency measurement, the capability map, and the decision model trained on the study's own labels |
| Evaluation and documentation | Shared | Metrics harness, repeats and analysis, prompt appendix, README, ethics section, presentation |

**Two coordination rules.** The interface between layers is the transport abstraction and the sub-agent output schemas; agree those first so the layers can proceed in parallel. Every session on real hardware is logged to the repository so teammates without a board can replay and test against captured runs.

**No prior-course code is reused.** Case memory follows a pattern from the team's earlier Investment Research Agent, but `agent/memory.py` was written fresh for this project, so no reuse disclosure is needed.

## Implementation stack and repository

The host side is Python; the target side is POSIX shell. Development happens on a MacBook, but the Yocto build and the emulated target need Linux, so the bench is two machines from day one.

**Why Python, and where it stops.** The orchestrator, sub-agents, transports, memory, evaluation harness and analysis are Python: the LLM SDKs, the Ollama client, pyserial, paramiko and the statistics stack are all Python-first, and the team's prior agent and harness code already is. Two things are not Python. T1 probes run on the target, and many production images carry only BusyBox, so probes are POSIX `sh`, never bash or Python. And the build-tree tools (`decode_stacktrace.sh`, `buildhistory-diff`, `bitbake -e`, the aarch64 binutils) run inside the Yocto environment on Linux.

**The two-machine bench.**

| Role | Machine | Runs |
| --- | --- | --- |
| Agent host | MacBook | Orchestrator and sub-agents; Ollama with Metal acceleration for the local tier; serial over `/dev/cu.*`; `adb` from Homebrew platform-tools; SSH; power control |
| Build host | Linux box, Linux VM on the Mac, or an ARM64 cloud instance | Yocto builds (BitBake needs Linux and a case-sensitive filesystem); `qemuarm64` for the fault corpus; cross toolchain; build-tree tools, reached over SSH |

An ARM64 cloud instance is the strongest build-host option: QEMU runs aarch64 guests with KVM there, which makes thousands of fault-corpus boots fast. Running everything on one Linux machine with the Mac as the editor is the simplest option if the split costs time.

**Dependencies.** Pin versions, use Python 3.11 or newer, and create the environment with `uv` or `venv`. A `requirements.txt` satisfies the rubric's setup instructions; a `pyproject.toml` with a lockfile is the better habit if the team is comfortable with it.

| Purpose | Packages |
| --- | --- |
| LLM tiers | `anthropic`; `openai` as an optional second hosted tier; `ollama` |
| Orchestration and schemas | `pydantic` for every sub-agent output schema; `langgraph` optional, a plain Python state machine is enough for six agents |
| Transports | `pyserial`; `paramiko`; ADB through `subprocess` calling the platform-tools binary |
| Memory | `networkx` with JSON or SQLite persistence; embeddings through the model API for retrieval |
| Evaluation and analysis | `pandas`, `numpy`, `scipy`, `scikit-learn` for the decision model, `statsmodels` for mixed-effects models as in AAI-501, `matplotlib` |
| CLI and config | `typer`, `rich`, `pyyaml`, `python-dotenv` |
| Quality | `pytest`, `ruff` |

**Repository layout.** The GitHub criterion is 25% of the grade and lists exactly what it wants, so the tree mirrors that list and the grader finds each item where they expect it.

| Path | Contents |
| --- | --- |
| `README.md` | Setup, usage, file descriptions, models used, known limitations |
| `agent/` | Orchestrator, sub-agents, model router, tier gate, memory, transports, vendor adapters |
| `prompts/` | One versioned file per sub-agent plus the pre-approval template; the prompt appendix is built from this history |
| `probes/` | POSIX `sh` T1 probe scripts and T2 test scripts |
| `faults/` | Fault-injection scripts that build the labeled corpus |
| `eval/` | Harness, metrics, results and the deployment study |
| `samples/` | Sample serial logs, journals and agent outputs |
| `tests/` | `pytest` suite |
| `docs/` | This document, the ethics and AI-use reflection, the presentation |

Secrets stay in `.env` and out of the repository; `.gitignore` covers it along with build artifacts and any captured log that has not been scrubbed.

## Risks and open questions

The largest risk is scope, and the scope table already contains the answer. The rest are specific and each has a mitigation or an owner.

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| Scope creep | Eight components, one semester | The decision rule: protect T0, T1, memory and the deployment study; stretch rows are additive |
| Only one or two boards available | Limits what the SoC-agnostic claim can honestly say | Design the adapter interface now; claim only tested boards; document the extension path |
| Local model too weak for hypothesis generation | The all-local configuration may fail outright | That is a result, not a failure of the project; the tiered configuration exists for exactly this case |
| A T2 test bricks a board | Lost hardware and lost time | Recovery precondition is mandatory; keep a golden image and a flashing procedure ready; start T2 on the least valuable board |
| The agent learns a wrong root cause | Memory poisons later sessions | Skeptic review, provisional storage, human promotion to trusted |
| Overclaiming in reported results | Undermines the paper and the grade | Overclaim rate is a first-class metric; separate finding and regression confidence on every attribution |
| Customer or proprietary logs in the corpus | Privacy and IP exposure | Use only team-generated faults on open images; scrub any vendor-confidential strings before anything enters the repository |
| buildhistory not enabled on existing builds | Regression analysis has no diff to read | Enable it on the first build of the project; the good and bad images must both be built with it on |
| Yocto and the cross toolchain need Linux; development is on a MacBook | BitBake is supported only on Linux, and the default APFS filesystem is case-insensitive, which breaks builds | Keep the agent and Ollama on the Mac; run Yocto, QEMU and the build-tree tools on a Linux build host reached over SSH: a personal Linux box, a Linux VM, or an ARM64 cloud instance where QEMU runs with KVM |

**Open questions to settle in the first two weeks.**

- [ ] Which boards does the team actually have, and which offer ADB versus SSH only?
- [x] Prior-course code reuse: none. Case memory was written fresh for this project.
- [ ] Which open-weight model and quantization is the local baseline, and does the bench GPU hold it?
- [ ] Is power or reset control available on the bench, which gates whether any T2 work is possible this term?
- [ ] Which Yocto or LE release is the known-good base image for the fault corpus?
- [ ] Which Linux build host: a personal box, a VM on the Mac, or an ARM64 cloud instance?

## Roadmap

![Roadmap: five phases, four gates](diagrams/roadmap.svg)

The first three phases are the course deliverable, each gated by a condition the team can check rather than a date: the corpus triage passes before anything touches a live board, a live probe works on an owned board before regression ranking is trusted on hardware, and power control is verified before any T2 test runs. Phases 4 and 5 are the future-work section made concrete, and the second vendor board is the gate that turns the SoC-agnostic design into a tested claim.

## References

- Zhang et al., [DoVer: Intervention-Driven Auto Debugging for LLM Multi-Agent Systems](https://arxiv.org/abs/2512.06749), ICLR 2026.
- [KAGENT: An execution-guided crash resolution agent for the Linux kernel](https://arxiv.org/abs/2504.20412), 2025.
- [AgenTracer: Who Is Inducing Failure in the LLM Agentic Systems?](https://arxiv.org/abs/2509.03312), ICLR 2026.
- [Taming System Complexity: Demystifying Software Engineering Agents in Diagnosing Linux Kernel Faults](https://arxiv.org/abs/2505.19489), 2025.
- Microsoft, [dotnet/perf-autofiling-issues](https://github.com/dotnet/perf-autofiling-issues): production LLM regression attribution with confidence scoring and adversarial re-analysis.
- Yocto Project, [buildhistory class reference](https://docs.yoctoproject.org/ref-manual/classes.html).
- Course: AAI-530 Large Language Model Engineering, University of San Diego. Texts: Alto, *Building LLM Powered Applications*; Iusztin, *LLM Engineer's Handbook*.
- Prior team work: AAI-501 memory cost-benefit study for tool-use agents; NLP/GenAI Investment Research Agent (its memory pattern informed case memory here; no code reused).
