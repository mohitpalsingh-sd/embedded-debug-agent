# Code map

How the Python files depend on each other, what runs when you type `eda triage`, and which
classes live where. Diagrams are Mermaid, so GitHub renders them; edit this file in the same
commit that changes the code it describes. **Status: Phase 1 + iterations 2 to 8e.** Section 7 lists what each iteration changed. Boxes marked
*planned* do not exist yet.

---

## 1. Layered dependency map

Arrows point from a module to what it imports. Every module in layers 1–5 imports
`agent/schemas.py`; those edges are omitted to keep the picture readable.

```mermaid
flowchart TB
  subgraph L0["Layer 0 · contracts (no logic)"]
    schemas["agent/schemas.py<br/>FaultClass · Tier · RiskTier<br/>PolicyFlags · SessionContext<br/>EvidenceLine · TriageResult<br/>CallRecord · MemoryEntry"]
  end

  subgraph L1["Layer 1 · deterministic, no LLM"]
    logs["agent/observe/logs.py<br/>Evidence · load_log · parse_kernel_banner<br/>extract_evidence · features · excerpt · signature"]
    rules["agent/observe/rules.py<br/>classify — regex baseline"]
    evidence["agent/observe/evidence.py<br/>check_evidence — citation check"]
    cost["agent/cost.py<br/>load_pricing · cost_usd"]
    gate["agent/gate.py<br/>Intervention · classify<br/>missing_pre_approval_fields · decide"]
    memory["agent/memory.py<br/>CaseMemory"]
    intake["agent/intake.py<br/>build_context · check_image_identity"]
    decision["agent/decision.py<br/>DecisionModel"]
    transports["agent/transports/<br/>Transport · ReplayTransport<br/>Serial/Adb/Ssh/Power stubs"]
  end

  subgraph L2["Layer 2 · LLM tiers behind one interface"]
    llmbase["agent/llm/base.py<br/>LLMClient · LLMResponse"]
    mock["mock_client.py<br/>MockClient"]
    anthropic["anthropic_client.py<br/>AnthropicClient"]
    ollama["ollama_client.py<br/>OllamaClient"]
  end

  subgraph L3["Layer 3 · sub-agents"]
    subbase["agent/subagents/base.py<br/>SubAgent · extract_json"]
    triage["agent/subagents/triage.py<br/>TriageAgent"]
  end

  subgraph L4["Layer 4 · assembly"]
    config["agent/config.py<br/>Settings · make_llm_factory"]
    orch["agent/orchestrator.py<br/>Orchestrator"]
  end

  subgraph L5["Layer 5 · entry points"]
    cli["agent/cli.py<br/>eda triage · baseline · memory"]
    evalrun["eval/run_eval.py<br/>preflight · run · summarize"]
    evalplot["eval/plot.py<br/>load · table · chart"]
  end

  rules --> logs
  transports --> logs
  mock --> llmbase
  mock --> logs
  mock --> rules
  anthropic --> llmbase
  ollama --> llmbase
  subbase --> decision
  subbase --> llmbase
  triage --> subbase
  config -. lazy import .-> mock
  config -. lazy import .-> anthropic
  config -. lazy import .-> ollama
  orch --> triage
  orch --> decision
  orch --> memory
  orch --> intake
  orch --> logs
  orch --> rules
  orch --> evidence
  cli --> cost
  evalrun --> cost
  evalrun --> rules
  cli --> orch
  cli --> config
  cli --> intake
  cli --> memory
  evalrun --> orch
  evalrun --> config
  evalrun --> intake
  evalrun --> memory
  L1 -.-> L0
  L2 -.-> L0
  L3 -.-> L0
```

**Reading order that never references something you have not seen:**
`schemas` → `observe/logs` → `observe/rules` → `observe/evidence` → `cost` → `llm/base` → `llm/mock_client` → `llm/anthropic_client` → `llm/ollama_client` → `decision` → `subagents/base` → `subagents/triage` → `memory` → `gate` → `intake` → `config` → `transports` → `orchestrator` → `cli` → `eval/run_eval`.

Two files are deliberately **not** on the hot path yet: `gate.py` is built and tested but the
orchestrator only issues T0, so nothing calls `decide()` until Probe exists; `transports/base.py`
fixes the interface for Phase 2 while `ReplayTransport` is the only implementation.

---

## 2. What happens when you run `eda triage`

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant CLI as cli.py
  participant IN as intake.py
  participant CFG as config.py
  participant OR as Orchestrator
  participant LG as observe/logs.py
  participant RU as observe/rules.py
  participant MEM as CaseMemory
  participant DM as DecisionModel
  participant TA as TriageAgent
  participant LLM as LLMClient (mock / Ollama / Anthropic)
  participant EV as observe/evidence.py
  participant FS as runs/*.json

  U->>CLI: eda triage LOG --symptom --image --platform --tier
  CLI->>IN: build_context(symptom, image, platform, offline, privacy)
  IN-->>CLI: SessionContext (PolicyFlags inside)
  CLI->>CFG: Settings(), make_llm_factory(mock?)
  CLI->>DM: DecisionModel.from_yaml(capability_map, policy)
  CLI->>OR: Orchestrator(factory, decision, memory).run_triage(lines, ctx)

  OR->>LG: parse_kernel_banner · extract_evidence · features · signature
  OR->>RU: classify(evidence) → rule_hint
  OR->>MEM: lookup(signature, platform)

  alt trusted memory hit
    OR->>DM: route("triage", memory_hit_trusted=True) → NONE
    OR-->>OR: TriageResult built from the stored entry, no model called
  else no hit, or provisional only
    OR->>LG: excerpt(lines, evidence)
    OR->>TA: build_payload(ctx, excerpt, banner, rule_hint)
    OR->>TA: run(payload, features)
    TA->>DM: route("triage", features) → LOCAL or CLOUD
    TA->>CFG: llm_factory(tier) → client
    loop up to 3 attempts (retry once, then escalate local→cloud if allowed)
      TA->>LLM: complete(system prompt vN, payload)
      LLM-->>TA: LLMResponse(text, tokens)
      TA->>TA: extract_json → TriageResult.model_validate
    end
    TA-->>OR: (TriageResult, CallRecord)
    OR->>MEM: add(MemoryEntry provisional, provenance=inferred-from-logs)
  end

  OR->>EV: check_evidence(lines, result.evidence) → fidelity
  OR->>IN: check_image_identity(ctx, banner) → note or None
  OR->>FS: write report JSON (features, baseline, call, decision log)
  OR-->>CLI: report dict
  CLI-->>U: Rich panel: class, confidence, tier, tokens, cost, evidence lines, fidelity, mismatch note
```

The same path runs inside `eval/run_eval.py`, once per scenario × tier × repeat × prior, with a
fresh `CaseMemory` per tier so a hit in one arm never leaks into another.

---

## 3. Classes

### 3a. Domain objects (`agent/schemas.py`)

```mermaid
classDiagram
  class FaultClass {
    <<enum>>
    no_boot
    panic
    oom
    failed_unit
    crash_loop
    hang
    unknown
  }
  class Tier {
    <<enum>>
    none
    local
    cloud
    human
  }
  class RiskTier {
    <<enum>>
    T0
    T1
    T2
    T3
  }
  class PolicyFlags {
    +online: bool = True
    +privacy_restricted: bool = False
    +max_cloud_calls: int = 20
  }
  class SessionContext {
    +symptom: str?
    +suspected_cause: str?
    +image_claimed: str?
    +image_good: str?
    +build_tree: str?
    +platform: str = "unknown"
    +policy: PolicyFlags
  }
  class EvidenceLine {
    +line_no: int
    +text: str
    +why: str
  }
  class TriageResult {
    +fault_class: FaultClass
    +confidence: float 0..1
    +summary: str
    +evidence: list~EvidenceLine~ 1..10
    +kernel_version: str?
    +symptom_consistent: bool?
    +notes: str?
  }
  class CallRecord {
    +subagent: str
    +tier: Tier
    +model: str?
    +latency_ms: float
    +input_tokens: int?
    +output_tokens: int?
    +attempts: int
    +escalated: bool
  }
  class MemoryEntry {
    +signature: str
    +fault_class: FaultClass
    +root_cause: str?
    +provenance: str
    +confidence: float
    +platform: str
    +stated_symptom: str?
    +trusted: bool = False
  }
  SessionContext *-- PolicyFlags
  TriageResult *-- EvidenceLine
  TriageResult --> FaultClass
  CallRecord --> Tier
  MemoryEntry --> FaultClass
```

`Tier` is **compute** (who answers a call); `RiskTier` is **action risk** (what may touch the
board). They are separate types on purpose so one can never be passed where the other belongs.

### 3b. Runtime components

```mermaid
classDiagram
  class LLMClient {
    <<protocol>>
    +name: str
    +complete(system, user, max_tokens) LLMResponse
  }
  class LLMResponse {
    +text: str
    +model: str
    +input_tokens: int?
    +output_tokens: int?
  }
  class MockClient {
    +fail_first: bool
    +fail_always: bool
    +calls: int
    +complete() applies the rule table to the excerpt
  }
  class AnthropicClient {
    +model: str
    +min_max_tokens: int = 8000
    +effort: str?
    +complete() no sampling parameters, thinking allowed
  }
  class OllamaClient {
    +model: str
    +temperature: float
    +complete() chat with format=json
  }
  LLMClient <|.. MockClient
  LLMClient <|.. AnthropicClient
  LLMClient <|.. OllamaClient
  LLMClient ..> LLMResponse

  class DecisionModel {
    +map: dict subagent→tier
    +policy: PolicyFlags
    +cloud_calls: int
    +log: list
    +from_yaml(path, policy)$
    +cloud_allowed() bool
    +route(subagent, features) Tier
  }

  class SubAgent {
    +name: str
    +schema: type
    +prompt_version: str
    +system_prompt() str
    +run(user_payload, features) tuple
  }
  class TriageAgent {
    +name = "triage"
    +schema = TriageResult
    +build_payload(ctx, excerpt, banner, rule_hint)$ str
  }
  SubAgent <|-- TriageAgent
  SubAgent --> DecisionModel : route()
  SubAgent --> LLMClient : via llm_factory(tier)

  class CaseMemory {
    +path: Path
    +entries: list~MemoryEntry~
    +lookup(signature, platform) MemoryEntry?
    +add(entry)
    +promote(signature, platform) bool
    +save()
  }

  class Orchestrator {
    +triage: TriageAgent
    +decision: DecisionModel
    +memory: CaseMemory
    +run_triage(lines, ctx, source) dict
  }
  Orchestrator --> TriageAgent
  Orchestrator --> DecisionModel
  Orchestrator --> CaseMemory

  class Intervention {
    +tier: RiskTier
    +description: str
    +command: str?
    +hypothesis: str?
    +expected_observation: str?
    +refuting_observation: str?
    +recovery_precondition: str?
  }
  class gate {
    <<module>>
    +classify(iv) RiskTier
    +missing_pre_approval_fields(iv) list
    +decide(iv, ask_human) tuple
  }
  gate ..> Intervention

  class Transport {
    <<protocol>>
    +capabilities() set
    +read_boot_log() list
    +run_readonly(script) str
  }
  class ReplayTransport
  class SerialTransport["SerialTransport (stub)"]
  class AdbTransport["AdbTransport (stub)"]
  class SshTransport["SshTransport (stub)"]
  class PowerControl["PowerControl (stub)"]
  Transport <|.. ReplayTransport
  Transport <|.. SerialTransport
  Transport <|.. AdbTransport
  Transport <|.. SshTransport
```

---

## 4. The three control paths worth knowing by heart

### 4a. `DecisionModel.route()` — which tier answers a call *(routing rule from iteration 6)*

```mermaid
flowchart TD
  A([route subagent, features]) --> B{memory_hit_trusted?}
  B -- yes --> N[Tier.NONE<br/>serve from memory]
  B -- no --> C{force_tier set?}
  C -- yes --> F[that tier]
  C -- no --> E{local_failed?}
  E -- yes --> G{cloud allowed?}
  G -- yes --> CL[Tier.CLOUD]
  G -- no --> H[Tier.HUMAN]
  E -- no --> D[default = capability_map subagent]
  D --> R{"not forced, default local,<br/>kinds of error >= rule threshold?"}
  R -- yes --> RA{cloud allowed?}
  RA -- yes --> CL2[Tier.CLOUD<br/>rule sends to cloud]
  RA -- no --> LO2[Tier.LOCAL<br/>rule wanted cloud; policy wins]
  R -- no --> I{default is CLOUD<br/>and cloud not allowed?}
  I -- yes --> LO[Tier.LOCAL]
  I -- no --> J[default]
  CL & CL2 --> K[cloud_calls += 1]
  N & F & H & LO & LO2 & J & K --> L[append tier and reason to decision log]
```

`cloud allowed` means online, not `--privacy`, budget left, and a cloud key configured; `cloud_barred_reason()`
names whichever is missing. The rule's threshold comes from `routing_rules` in `config/capability_map.yaml`
(2 for triage). `force(tier)` sets the table and bypasses the rule. Every entry in the decision log carries
a plain-language `reason`, which the report and the CLI panel show.

### 4b. `SubAgent.run()` — retry and escalation

```mermaid
flowchart TD
  A([run payload, features]) --> B[tier = decision.route]
  B --> C{tier NONE or HUMAN?}
  C -- yes --> X[raise: orchestrator handles it]
  C -- no --> D[client = llm_factory tier]
  D --> E[attempt 1: complete]
  E --> V1{extract_json + schema validate}
  V1 -- ok --> R([return result, CallRecord])
  V1 -- fail --> F[attempt 2: same tier,<br/>payload + validation error]
  F --> V2{valid?}
  V2 -- ok --> R
  V2 -- fail --> G{tier LOCAL and not yet escalated?}
  G -- no --> K[attempt 3 on the same tier]
  K --> V4{valid?}
  V4 -- ok --> R
  V4 -- fail --> X2[raise after attempts]
  G -- yes --> H[features.local_failed = True<br/>tier = decision.route]
  H --> I{tier is CLOUD?}
  I -- no --> X2
  I -- yes --> J[attempt 3 on cloud client,<br/>escalated = True]
  J --> V3{valid?}
  V3 -- ok --> R
  V3 -- fail --> X2
```

A call that starts on cloud, or has already escalated, gets its third attempt on the same tier.
Only a local call whose escalation is refused (policy bars cloud) stops after two attempts.

### 4c. `gate.decide()` — may an intervention touch the board? *(built, not yet wired)*

```mermaid
flowchart TD
  A([decide intervention]) --> B[tier = classify]
  B --> B2{command contains a write hint<br/>but declared T0 or T1?}
  B2 -- yes --> B3[reclassify to T2]
  B2 -- no --> C
  B3 --> C{tier}
  C -- T0 or T1 --> R1([run, no approval])
  C -- T3 --> R2([refuse: agent proposes only])
  C -- T2 --> D{all five pre-approval fields present?}
  D -- no --> R3([refuse: statement incomplete])
  D -- yes --> E{human approves?}
  E -- yes --> R4([run the stated experiment])
  E -- no --> R5([refuse: human declined])
```

### 4d. `run_eval.run()` — one batch *(preflight and fail-fast from iteration 3d)*

```mermaid
flowchart TD
  A([run tiers, repeats, label]) --> P{preflight<br/>model served? key accepted?}
  P -- problem --> X1([BatchAborted: nothing run])
  P -- ok --> L[for tier × scenario × repeat × prior]
  L --> N{no_escalation<br/>and tier local?}
  N -- yes --> N2[cloud budget = 0]
  N -- no --> O
  N2 --> O[orchestrator.run_triage]
  O -- answer --> R[row: class, fidelity, tokens,<br/>latency, cost, escalated]
  O -- exception --> E[row: error text]
  E --> F{first 3 runs of the tier<br/>all failed the same way?}
  F -- yes --> X2([BatchAborted: nothing written])
  F -- no --> L
  R --> L
  L -- done --> S[summarize per tier]
  S --> W[write CSV and summary to eval/results/]
  W --> Q{--publish?}
  Q -- yes --> PB[copy to docs/results/label.*]
  Q -- no --> Z([return])
  PB --> Z
```

Accuracy counts a failed run as wrong. Consistency, the anchoring gap, fidelity, latency, tokens
and cost use answered runs only. When calls escalated, `without_escalation` repeats the answer
metrics for the calls that stayed local. `eval/plot.py` then reads every published summary.

---

## 5. Every file in the repository

### Python

| File | Contains | Used by |
| --- | --- | --- |
| `agent/schemas.py` | All enums and pydantic models (section 3a) | everything |
| `agent/observe/logs.py` | `Evidence` dataclass; `PATTERNS` regex table; `load_log`, `parse_kernel_banner`, `extract_evidence`, `features`, `excerpt`, `signature` | rules, mock client, orchestrator, cli, eval, replay transport |
| `agent/observe/rules.py` | `PRIORITY`, `TO_CLASS`, `classify` — the no-LLM baseline | orchestrator (hint + baseline), mock client, cli `baseline` |
| `agent/llm/base.py` | `LLMClient` protocol, `LLMResponse` | all clients, SubAgent |
| `agent/llm/mock_client.py` | `MockClient` — deterministic, offline; `fail_first` for retry tests, `fail_always` for escalation and fail-fast tests | config (mock factory), tests |
| `agent/llm/anthropic_client.py` | `AnthropicClient` — hosted tier; never sends sampling parameters (SDK 1.0 removed them); token cap at least 8,000 for thinking; optional effort | config (cloud factory) |
| `agent/llm/ollama_client.py` | `OllamaClient` — self-hosted tier; honours the configured temperature | config (local factory) |
| `agent/decision.py` | `DecisionModel`, `DEFAULT_MAP` (section 4a) | SubAgent, orchestrator, cli, eval |
| `agent/subagents/base.py` | `SubAgent`, `extract_json`, `NoValidOutput` (carries the last raw reply), `check()` hook (a ValueError retries like a schema error) (section 4b) | TriageAgent, FixAgent |
| `agent/fix.py` | `FixAgent`, `apply_edits`, `unified_patch`, `gate_statement`, `run_fix` — edits checked against the real files, turned into a patch, checked with `git apply --check` | cli (`eda fix`), tests |
| `agent/repair.py` | `repair` (propose, apply on a branch, build, flash, boot, verify, recover; a gate approval before each change), `verify`, `canon` (numbers masked), `statement` | cli (`eda repair`), `eval/run_repairs.py` |
| `eda verify` (in `agent/cli.py`) | Checks a hand-flashed fix: `repair.verify` on the failing and the new boot log, plus the rule baseline on the new boot; `runs/verify_<stamp>.json` | you |
| `eval/run_repairs.py` | The closed loop over every real fault, unattended (emulated profiles only); `docs/results/repairs-<label>.md` | you, `make repairs` |
| `agent/target.py` | `TargetProfile` (`emulated`, `manual_flash`), `load_profile`, `Runner` (SSH or local), `read_source`, `check_patch`, `check_profile` | cli (`eda fix`, `eda target check`), fix |
| `agent/subagents/triage.py` | `TriageAgent` with `build_payload` | orchestrator |
| `agent/memory.py` | `CaseMemory` — JSON store, platform-scoped lookup, `promote` | orchestrator, cli `memory`, eval |
| `agent/gate.py` | `Intervention`, `classify`, `missing_pre_approval_fields`, `decide` (section 4c) | tests only, until Probe exists |
| `agent/intake.py` | `build_context`, `check_image_identity` | cli, eval, orchestrator |
| `agent/config.py` | `Settings` (env-driven: models, prompt, temperature, cloud token cap and effort, pricing file), `make_llm_factory` | cli, eval, tests |
| `agent/transports/base.py` | `Transport` protocol; Serial/ADB/SSH/Power stubs | Phase 2 |
| `agent/transports/replay.py` | `ReplayTransport` — a captured log as the board | Phase 2 orchestrator wiring |
| `agent/orchestrator.py` | `Orchestrator.run_triage` (section 2) | cli, eval |
| `agent/cli.py` | Typer app: `triage` (with `--prompt`, `--temperature`; prices the call), `baseline`, `memory list`, `memory promote`; `_render` | you |
| `prompts/fix/v1.md` | The Fix system prompt: exact edits, verification lines, never hide a symptom | `FixAgent.system_prompt()` |
| `lab/meta-eda-lab/`, `lab/setup-lab.sh`, `lab/qemuarm64/*.sh`, `lab/profiles/qemuarm64.yaml` | Yocto layer with five services and five fault branches; build, flash, recovery, boot-and-capture scripts; the target profile | the build host, `eda fix` |
| `lab/rpi3/*.sh`, `lab/profiles/rpi3.yaml`, `eval/scenarios_real_pi.yaml` | Raspberry Pi 3B+: build, SD-card write with safety checks, serial capture, the hand-flashed profile, the hardware scenario set | you, `make real-pi`, `eda fix`, `eda verify` |
| `agent/observe/evidence.py` | `_norm`, `_find`, `check_evidence` — are cited lines real and verbatim? | orchestrator |
| `agent/cost.py` | `load_pricing`, `cost_usd` — dollar cost from `config/pricing.yaml` | cli, eval |
| `eval/run_eval.py` | `preflight`, `run` (failed runs become rows; `--local-model`, `--temperature`, `--no-escalation`, `--label`, `--publish`; stops early on identical failures), `summarize` (consistency, escalations, p95 latency, cost) | you, `make eval`, `make study` |
| `eval/route_sim.py` | `scenario_features`, `load_rows`, `POLICIES`, `simulate`, `markdown`; `compare`, `check_markdown` — routing rules replayed over logged runs, and a live `--tiers auto` batch checked against the replay; no model calls | you, `make route`, `make route-check` |
| `eval/plot.py` | `load`, `table`, `chart` — `docs/results/deployment.png` and `docs/results/README.md` from published batches | you, `make plot` |
| `tests/test_logs.py` | banner, evidence, excerpt, signature, rule baseline on all six samples | `make test` |
| `tests/test_decision.py` | routing under policy flags, budget, escalation, trusted-memory route | `make test` |
| `tests/test_gate.py` | T1 runs, write reclassified to T2, T2 statement + human, T3 refused | `make test` |
| `tests/test_evidence.py` | each citation verdict, including the real v1 failure (line 2042 for 42) | `make test` |
| `tests/test_cost.py` | unpriced, cloud per-million rates, local per-hour, free no-LLM route | `make test` |
| `tests/test_eval.py` | batch counts, consistency, failed runs as rows, publish, overrides, dated pricing, fail-fast, escalation split, `--no-escalation`, preflight | `make test` |
| `tests/test_route_sim.py` | all-local and all-cloud reproduce the batches; the oracle; competing tags catches the 8B misses | `make test` |
| `tests/test_anthropic_client.py` | no sampling parameters ever sent, token floor, effort only when set | `make test` |
| `tests/test_triage_mock.py` | end-to-end triage per sample, retry, image mismatch, memory promotion, platform scoping | `make test` |

### Not Python

| File | What it is | Who reads it |
| --- | --- | --- |
| `prompts/triage/v3.md` | v2 plus rule 7: answer with the failure whose effect persists; a recovered failure is context | `SubAgent.system_prompt()` when the version is v3 |
| `prompts/triage/v2.md` | v1 plus a worked citation example and a ban on shortened quotes; fidelity 0.26 → 1.00 | `SubAgent.system_prompt()` when the version is v2 |
| `config/pricing.yaml` | Prices for dollar cost; empty until you copy current rates in | `agent/cost.py` |
| `docs/results/` | Published batches (`<label>.csv`, `<label>.summary.json`), `deployment.png`, generated `README.md` | the report, the appendix, the grader |
| `docs/explorer.html` | The interactive explorer; open it in a browser | you, teammates |
| `prompts/triage/v1.md` | The Triage system prompt: schema, six rules, class definitions | `SubAgent.system_prompt()` at runtime; the grader, as the prompt appendix |
| `prompts/README.md`, `prompts/CHANGELOG.md` | Versioning convention and the revision history | team; the appendix is built from the changelog |
| `config/capability_map.yaml` | Decision model v1: default tier per sub-agent | `DecisionModel.from_yaml` |
| `eval/scenarios.yaml` | Labeled scenarios: log, label, symptom, misleading prior, claimed image | `eval/run_eval.py` |
| `samples/*.log` (6) | Synthetic ARM64 serial captures, one per failure class | tests, eval, demos |
| `samples/hard/*.log` (8), `samples/hard/make_h7.py` | Hard set: logs built so the regex baseline is wrong or blind; h7 is generated from a fixed seed | tests, `eval --only hard` |
| `samples/README.md` | What each sample contains and that none is from a real board | team, grader |
| `probes/t1_meminfo.sh` | The one T1 probe: POSIX `sh`, read-only | Phase 2 transports |
| `probes/README.md` | Probe conventions (POSIX only, tier header, gate re-check) | team |
| `faults/README.md`, `faults/manifest.example.yaml` | Fault-corpus plan and the record format for injected scenarios | Phase 2 |
| `eval/README.md` | How to run the harness and what it measures | team |
| `docs/architecture.md`, `docs/architecture.pdf`, `docs/diagrams/*.svg`, `docs/pdf.css` | The design document and its figures; CSS used to render the PDF | grader, team |
| `docs/code_map.md` | This file | you |
| `README.md` | Purpose, status, structure, setup, usage, limitations, responsible use | grader first |
| `requirements.txt`, `pyproject.toml` | Dependencies (floors; `make lock` pins), package metadata, `eda` entry point, ruff and pytest config | `make setup`, CI later |
| `Makefile` | `setup · test · lint · demo · baseline · eval · lock` | you |
| `.env.example` | Names of every environment variable; copy to `.env` (gitignored) and fill in | you |
| `.gitignore` | Keeps `.env`, `runs/`, `eval/results/`, Yocto artifacts and models out of git | git |

### Generated at runtime (gitignored)

| Path | Written by | Contents |
| --- | --- | --- |
| `runs/triage_<timestamp>.json` | `Orchestrator._save` | Full report per run: context, features, baseline, triage, call record, decision log |
| `runs/memory.json` | `CaseMemory.save` | Provisional and trusted entries |
| `eval/results/results_<timestamp>[_label].csv`, `.summary.json` | `eval/run_eval.py` | One row per scenario × tier × repeat × prior, and its summary; publish the ones you report |

---

## 6. Keeping this map current

When a sub-agent is added: a row in section 5, a box in diagram 1 (layer 3), a participant in
diagram 2 if it changes the main path, and a class in 3b. When a transport goes live: move it
from *stub* to implemented in 3b and connect it in diagram 2. When the decision model becomes
v2: redraw 4a — the policy branch stays, the table lookup becomes a prediction.
When the eval harness gains a step: redraw 4d.

---

## 7. History

What each iteration changed in the code, and the failure that prompted it. The explorer's Progress
page tells the same story with more detail.

| Iteration | Triggered by | Code that changed | Tests |
| --- | --- | --- | --- |
| Phase 1 | Building the smallest end-to-end pipeline that needs no board | everything under `agent/`, `eval/`, `tests/` | 30 |
| 2 | llama3.1:8b cited line 2021 for line 21 while accuracy read 1.0 | `observe/evidence.py`, `prompts/triage/v2.md`, `--prompt` | 35 |
| 3 | No hosted-vs-self-hosted numbers yet | `eval/run_eval.py`, `eval/plot.py`, `cost.py`, `config/pricing.yaml`, temperature and model overrides | 46 |
| 3b | `messages.create()` rejected `temperature` (Anthropic SDK 1.0) | `llm/anthropic_client.py`, pricing validation | 50 |
| 3c | An unquoted date in `pricing.yaml` could not be written to the summary | `cost.py`, `eval/run_eval.py` | 52 |
| 3d | A batch failed 30 times because the model was never pulled; 3B results hid 3 cloud answers | `eval/run_eval.py` (preflight, fail-fast, `--no-escalation`, escalation split, p95), `eval/plot.py` | 56 |
| 4 | Every configuration and the regex baseline scored 1.00; 3B failed the crash loop under a misleading prior and its reply was lost | `samples/hard/` (8 logs), `--only`, `by_difficulty`, `per_scenario`, `NoValidOutput.last_reply`; fixed `excerpt()`, which showed only the banner when a log had no evidence | 70 |
| 5 | Hard set: cloud 8 of 8, local 8B 6 of 8, both misses a recovered failure picked over the lasting one; the anchoring gap of 0.25 changed no answer | prompt v3 (rule 7), held-out h9 and h10, `anchoring_paired`, per-scenario fidelity, `--ids`, `eval/route_sim.py` | 79 |
| 6 | The replay showed "two or more kinds of error → cloud" matches all-cloud accuracy at about two-thirds of the cost | `agent/decision.py` (rule, `force()`, reasons, cloud-key awareness), `config/capability_map.yaml`, route reason in reports and CLI, `cloud_share`, `route_sim.py --actual` | 91 |
| 7 | The project needs a fix-and-verify loop on real builds | `agent/fix.py`, `agent/target.py`, `prompts/fix/v1.md`, `FixProposal`, `check()` hook, `eda fix`, `eda target check`, `lab/` (layer, fault branches, scripts, profile) | 105 |
| 7b–7f | The first real builds and boots: GNU-only `sed -i` and `setsid` on macOS, Yocto 4.2+ image names, `runqemu`'s naming and kernel rules, service output missing from the serial console | portable lab scripts, slot folders, `eda-console` (journal to console), boot stops on `runqemu` errors | 109 |
| 7g | On the first real log, both models scored 0 on citation fidelity: colour codes and carriage returns made quotes unmatchable, and the excerpt missed the service's own error | `load_log` cleans lines (numbering unchanged), excerpt ranked by priority with the failing services' own lines, `eval/scenarios_real.yaml`, `make real` | 113 |
| 8 | The fix agent proposed a correct patch for a real fault; the project needs the fix proved | `agent/repair.py`, `eda repair`, `eval/run_repairs.py`, gate: T3 allowed with a complete statement and a human yes, `emulated` and `baseline_log` in profiles | 120 |
| 8b | A repair's build failed: the host's root partition was full; the table hid the error | disk-space checks (`eda target check`, before a repair), full error output, QEMU overlays off `/` | 123 |
| 8c | Given a healthy boot, local 8B declared `no_boot` with verbatim but irrelevant citations | `none` outcome, `boot_completed()` (last boot only), healthy-boot route with no model, fix and repair stop on `none`, golden control scenario, declined-proposal gate statement, full proposals in `repairs-<label>.json` | 129 |
| 8d | The lab moved to a physical Pi: hand-flashed SD cards, a journal-replayed kernel banner after the login prompt, board noise | `lab/rpi3/`, `manual_flash`, `eda verify`, `boot_starts()` ignores replayed banners, completion named correctly, no-model calls shown plainly, `make real-pi` | 140 |
| 8e | Recording the demo: grep numbered the error line 627, the agent L0732. Python's universal newlines turned each bare carriage return (systemd's spinner redraws) into a line | `load_log` reads without newline translation and keeps a redrawn line's last segment; the repair loop fetches boot logs as exact bytes. Synthetic logs have no carriage returns, so their results are unchanged; real-log accuracy and fidelity were self-consistent, only the shown numbers were off | 142 |
