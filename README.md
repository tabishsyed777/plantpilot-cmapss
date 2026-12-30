# PlantPilot · Turbofan maintenance

<!-- LIVE_SITE_OVERVIEW:START -->
## Live Demo & Web Showcase

> **Live Site:** [https://tabishsyed777.github.io/plantpilot-cmapss/](https://tabishsyed777.github.io/plantpilot-cmapss/)  
> *Catch engine degradation 40 cycles before failure.*

This repository includes a self-contained, zero-build static web showcase published automatically to **GitHub Pages** from [`site/`](site/) via [`.github/workflows/pages.yml`](.github/workflows/pages.yml).

### What's Inside the Live Page
- **Interactive Experience:** Mock CMMS work-order approval gate with SOP citations and FD001 downtime cost comparison (25/25 engines detected before failure, 0 false alarms, 87% simulated savings).
- **Architecture & Capabilities:** Animated end-to-end SVG pipeline diagram, core engineering guarantees, and intended buyer/user personas.
- **Transparent Readiness & Quickstart:** Clear separation between verified local/benchmark evidence and remaining production milestones, plus copyable CLI setup commands.
- **Production Frontend Standards:** Responsive desktop/tablet/mobile layout, `prefers-reduced-motion` support, light/dark readability, OpenGraph & Twitter Card metadata, canonical URL, inline SVG favicon, `robots.txt`, and optimized portrait loading (`loading="lazy"`, `decoding="async"`).
- **Important Disclosure:** The GitHub Pages site runs entirely client-side as an interactive browser demo backed by real repository artifacts and rule models. Run the Python stack locally (see below) for full backend execution.

### Deployment & Verification
- **Source:** `site/index.html`, `site/assets/tabish-syed.jpg`, `site/robots.txt`, `site/.nojekyll`
- **CI/CD:** `.github/workflows/pages.yml` deploys automatically on pushes to `main` touching `site/**` or the workflow file (`workflow_dispatch` supported).
- **Manual Redeploy:** `gh workflow run pages.yml -R tabishsyed777/plantpilot-cmapss --ref main`

### About the Founder
**Tabish Syed** — AI Agent Architect · Founder of PlantPilot · C-MAPSS  
- **Phone:** [+91 78750 12501](tel:+917875012501)  
- **Email:** [tabishsyed05@gmail.com](mailto:tabishsyed05@gmail.com?subject=Inquiry%20%E2%80%94%20PlantPilot%20%C2%B7%20C-MAPSS)  
- **LinkedIn:** [linkedin.com/in/tabish-syed-52970325b](https://www.linkedin.com/in/tabish-syed-52970325b/)

---
<!-- LIVE_SITE_OVERVIEW:END -->


**When should an engine come out of service?** Replay sensor readings from NASA’s C-MAPSS FD001 dataset, inspect a remaining-life estimate and follow a proposed repair through parts availability, scheduling and approval. This is a simulation with mock work orders.

Start with Python 3.12 and uv. Run `make setup`, `make train` and `make demo`. To approve each decision yourself, run `.venv/bin/python -m plantpilot.cli demo --manual`.

## System overview

Predictive-maintenance **agent system** for turbofan engines, built on the NASA
C-MAPSS FD001 run-to-failure dataset. PlantPilot streams sensor cycles,
detects degradation with deterministic rules, diagnoses likely fault modes
with a hybrid-RAG knowledge base, checks parts, schedules repairs with
OR-Tools, enforces safety policy, pauses at a human approval gate, and creates
a work order in a mock CMMS.

Built in `plantpilot/` inside this workspace (the surrounding directory belongs
to an unrelated project).

## Results (FD001, 25 held-out engines)

| metric | value |
|---|---|
| RUL RMSE (official test set) | **16.54** |
| NASA score (official test set) | **621.6** |
| Engines detected before failure | **25 / 25** |
| Mean detection lead time | **40 cycles** (median 39, min 25, max 71) |
| False alarms (alert with >100 true RUL) | **0** of 48 incidents |
| Diagnosis citation validity | **100 %** (275 / 275 citations point at retrieved chunks) |
| Policy violations | **0** |
| Work orders created and approved | **25 / 25** |
| Downtime cost, predictive | **$1,464,500** |
| Downtime cost, fixed-interval baseline | **$11,253,000** |
| **Savings** | **$9,788,500 (87 %)** |

`make eval` prints exactly this comparison and writes
`artifacts/eval_report.json` / `artifacts/eval_report.md`.

## Architecture

```
NASA C-MAPSS FD001 (run-to-failure)
        │
        ▼
  loader ──► replay simulator ──► MQTT (Mosquitto)  or  in-process queue
        │                              │
        │                              ▼
        │                    online features (80-cycle rolling mean/std)
        │                              │
        │              ┌───────────────┴───────────────┐
        │              ▼                               ▼
        │      RUL regressor                  drift tracker
        │      (HistGradientBoosting)         (rolling z-score + Isolation Forest)
        │              └───────────────┬───────────────┘
        │                              ▼
        │                    IncidentDetector (rules, cooldown)
        │                              │
        │                              ▼
        │              ┌──────── LangGraph incident graph ────────┐
        │              │ monitor → diagnosis → parts → planner    │
        │              │   → safety/policy → human approval       │
        │              │   (interrupt) → action                   │
        │              └───────────────┬───────────────────────────┘
        │                              │
        ▼                              ▼
  DuckDB store            FastAPI mock CMMS + inventory
  (telemetry, incidents,  (work order in → state diff out)
   events, approvals)
```

## Quickstart

```bash
# Run from the repository root
make setup      # uv venv + pip install -e ".[dev]"
make info       # dataset + artifact status
make train      # RUL model, drift model, RAG index
make demo       # 5 held-out engines → incidents → approved work orders
make eval       # full held-out evaluation + baseline comparison
make ui         # Streamlit dashboard (http://localhost:8501)
```

Individual commands:

```bash
.venv/bin/python -m plantpilot.cli replay --engines 5
.venv/bin/python -m plantpilot.cli demo --engines 5 --inject   # failure injection
.venv/bin/python -m plantpilot.cli demo --manual               # human approval in the terminal
.venv/bin/python -m plantpilot.cli rag -q "HPC blade fouling s3 s7 s11"
.venv/bin/python -m plantpilot.cli adapter-demo
.venv/bin/python -m plantpilot.cli serve                       # mock APIs on :8010 / :8011
.venv/bin/python -m plantpilot.cli adapter-demo --http         # agents over the real APIs
make test
```

The C-MAPSS files are already in `data/raw/` (downloaded from the public
`edwardzjl/CMAPSSData` GitHub mirror of the NASA data).

## How it works

### 1. Replay simulator

`plantpilot/replay.py` streams the recorded engine trajectories round-robin by
cycle with a virtual clock (one cycle = one simulated hour). Transport is
pluggable:

* `InProcessBus` – thread-safe queue, the default and the automatic fallback;
* `MQTTBus` – publishes JSON sensor messages to a Mosquitto broker via
  `paho-mqtt` when one is reachable.

`speed` is a real-time multiplier (`0` = as fast as possible). 25 % of the
training engines are held out for all testing (`data.holdout_units`), so the
replay never shows the models an engine they were trained on.

### 2. Detection (deterministic)

`plantpilot/drift.py` + `detect.py`:

* **rolling z-score** per sensor against a healthy baseline (mean/std of rows
  with true RUL ≥ 100), counting sensors outside 3σ and consecutive drifting
  cycles;
* **Isolation Forest** anomaly score trained on healthy rows only;
* an incident opens when predicted RUL ≤ 40, or when ≥ 2 sensors have drifted
  for 6 consecutive cycles *and* the Isolation Forest flags the row;
* severity is `critical` when RUL ≤ 15 or both rules fire;
* a per-engine cooldown stops incident storms.

The pipeline is causal: features, z-scores and anomaly scores only use the
current and past cycles. `OnlineFeatureBuilder` is unit-tested to match the
offline pandas rolling features to 1e-9.

### 3. RUL model

`plantpilot/model.py` / `training.py`: histogram gradient boosting over raw
sensors plus 80-cycle rolling mean/std, piecewise-linear RUL target capped at
125. Metrics are RMSE, MAE and the asymmetric NASA score (late predictions are
penalised more than early ones). The 80-cycle window was selected on the
held-out engines, never on the official test set.

### 4. Knowledge base (RAG)

`plantpilot/rag/`: 9 markdown documents (6 clearly-marked synthetic SOPs,
3 public-reference summaries) → heading-aware chunks with overlap → hybrid
retrieval:

* **BM25** (Okapi, implemented locally) for lexical matching;
* **dense embeddings** (TF-IDF 1–2 grams → truncated SVD → L2 norm) for
  semantic matching, stored in a local **FAISS** index (numpy fallback);
* **reciprocal rank fusion** combines both rankings.

Every chunk has a stable id and a citation (`SOP-HPC-01 §Recognisable
symptoms`). The diagnosis agent attaches chunk ids to each claim, and the
evaluation checks that every cited id was actually retrieved.

### 5. Agents (LangGraph)

`plantpilot/agents/` – a real `StateGraph` with a checkpointer:

| agent | what it does |
|---|---|
| **monitor** | opens the incident, attaches the sensor window |
| **diagnosis** | ranks sensors by in-window change, scores fault modes by sensor-group overlap + prior + RAG evidence, emits ranked modes with confidence and citations |
| **parts** | queries the mock inventory API, substitutes an alternate part when the primary is out of stock |
| **planner** | builds a maintenance job and solves it with OR-Tools CP-SAT (crews, shifts, parts lead time, weighted downtime) |
| **safety/policy** | rule engine: allow-list, cited procedure required, critical-asset approval, part availability, RUL floor – can downgrade a blocked action |
| **approval** | LangGraph `interrupt()` – a human approves, edits or rejects |
| **action** | creates the work order in the mock CMMS |

The agents are deterministic by design (no LLM required to reproduce the
evaluation); the node interfaces are the natural place to plug an LLM in.

### 6. Human approval gate

`interrupt()` checkpoints the graph and returns the pending recommendation,
policy result and maintenance slot. Execution resumes with
`Command(resume={"decision": "approve" | "edit" | "reject", ...})` from the
Streamlit dashboard, the CLI (`--manual`) or the deterministic auto-policy used
during evaluation. Rejections never reach the CMMS.

### 7. Mock services

`plantpilot/services/`:

* **inventory** – parts with stock, lead time, cost and alternates; FastAPI app;
* **CMMS** – work orders with status history and approval records; FastAPI app,
  plus `snapshot()`/`diff()` used by the adapter grader.

Agents call them in-process by default, or over HTTP with `--http` while
`make serve` runs both APIs.

### 8. Failure injection

`plantpilot/injection.py` – seeded faults: dropped sensor messages (derived
from the message sequence number, so order-independent), delayed/flaky tool
calls (retried with backoff), and forced out-of-stock parts. `make demo-inject`
shows retries and part substitution in the agent timeline.

### 9. Evaluation

`plantpilot/evaluation.py` replays every held-out engine and reports:

* **detection lead time** – failure cycle minus first incident cycle;
* **false-alarm rate** – incidents raised while true RUL > 100;
* **RUL error** – RMSE/MAE overall and at the first alert;
* **citation validity** – valid citations / all citations (a citation is valid
  only if the chunk was retrieved and exists in the corpus);
* **policy violations** – target zero;
* **downtime cost** – predictive vs fixed-interval maintenance.

Assumptions (all configurable in `plantpilot/config.py`): lost revenue
$8,500/engine-hour, planned maintenance $12,000, unplanned failure $250,000,
24 h AOG after a failure, 8 h maintenance, 16 production hours/day
(06:00–22:00), fixed interval 100 cycles. The fixed-interval baseline still
suffers the recorded end-of-life failure unless it serviced the engine within
10 cycles beforehand; the predictive strategy avoids failures by acting on the
lead time. These are synthetic planning assumptions, not airline economics.

### 10. Frontend

`plantpilot/frontend/app.py` (Streamlit): live engine cards, an incident
timeline with each agent's steps and citations, an approval queue
(approve / edit / reject, resuming the LangGraph interrupt), a fault-scenario
launcher, and the evaluation scorecard. Run `make ui`.

### 11. Adapter

`plantpilot/adapter.py` registers a `handle_incident` task:

* **input** – sensor window (+ engine id, cycle, RUL, drifted sensors);
* **output** – the work order, policy result and approval;
* **grading** – CMMS state diff before/after, checked for a created work order,
  matching engine, allowed action, citations, approval and scheduling.

`make adapter-demo` prints the diff and the grade.

## Repository layout

```
plantpilot/
  plantpilot/
    config.py          # paths, thresholds, cost model, fault-mode mapping
    data.py            # C-MAPSS loader + offline/online features
    model.py           # RUL regressor + NASA score
    training.py        # split, train, metrics
    drift.py           # z-scores + Isolation Forest
    detect.py          # incident rules
    pipeline.py        # streaming detection pipeline
    replay.py          # simulator + MQTT/in-process transports
    store.py           # DuckDB persistence
    rag/               # corpus, chunking, embeddings, hybrid index
    agents/            # LangGraph state, tools, nodes, graph, approval
    services/          # inventory + CMMS (logic, FastAPI, HTTP clients)
    planner.py         # OR-Tools CP-SAT scheduling
    policy.py          # safety rule engine
    injection.py       # failure injection
    evaluation.py      # held-out metrics + baseline cost
    adapter.py         # task registry + state-diff grading
    runtime.py         # composition root
    cli.py             # command line interface
    frontend/app.py    # Streamlit dashboard
  docs/kb/             # 9 knowledge-base documents
  data/raw/            # NASA C-MAPSS FD001 files
  tests/               # 40 tests
  Makefile
```

## Tests

```bash
make test
```

40 tests cover the loader and online/offline feature parity, RUL metrics and
NASA score, RAG retrieval and citation validation, policy rules, CP-SAT
scheduling (shifts, crews, priorities), inventory/CMMS behaviour, incident
rules, replay and injection, the full LangGraph run through the human gate,
primed-vs-online scoring equivalence, and adapter grading.

## Notes and limitations

* FD001 only: one operating condition, one fault mode (HPC degradation). The
  diagnosis mapping is a general heuristic; on FD001 it ranks HPC first for
  21/25 incidents, which is honest rather than perfect.
* Embeddings are local TF-IDF+SVD, not a transformer, to keep the project
  self-contained; the `Embedder` interface accepts any encoder.
* MQTT requires a running Mosquitto broker; without one the simulator falls
  back to the in-process queue (with a warning). TimescaleDB is replaced by
  DuckDB as the spec allows.
* The cost model is synthetic and clearly parameterised – use your own numbers
  before drawing economic conclusions.
* This is a demo, not an airworthiness tool. Every work order still needs a
  certificated human and an OEM-approved procedure.

## Data provenance

NASA Prognostics Center of Excellence, *Turbofan Engine Degradation Simulation
Data Set* (C-MAPSS), FD001. Files obtained from the public
`edwardzjl/CMAPSSData` GitHub mirror. Reference: A. Saxena, K. Goebel,
D. Simon, N. Eklund, “Damage Propagation Modeling for Aircraft Engine
Run-to-Failure Simulation”, PHM08, Denver, 2008.
