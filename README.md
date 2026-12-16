# ATLAS — Autonomous Triage, Logical Agentic System

> **Team ClapTac** · General Sir John Kotelawala Defence University & Informatics Institute of Technology
> ModelX 2.0 · Phase 2: AI Disaster Response Coordinator
> **Second place, ModelX 2.0 Final, 12 December 2026**
>
> **Online demo:** the Hugging Face Space (<https://huggingface.co/spaces/Wicky2002/atlas>) is paused
> after the final. Run it locally with Docker or Python, below.

ATLAS helps a disaster-management office run the first hours of a flood, landslide or earthquake in
Sri Lanka. It watches river gauges, rainfall, soil moisture, slope sensors, earthquake reports and
field reports. When something significant
happens it opens an incident, works out who is at risk, plans evacuation routes and shelter places,
assigns rescue teams and vehicles, and drafts public alerts in Sinhala, Tamil and English.

It acts on its own for routine work and **asks a person before anything reaches the public or
commits scarce teams**. Every decision, by an agent or a person, is kept in a record that cannot be
altered.

It runs on a laptop with no internet, no hardware and no AI key. Real recorded disasters (Cyclone
Ditwah at Ratnapura, November 2025) can be replayed as practice drills.

---

![ATLAS demo: a real flood drill, the 3D map tour, a person approving the alert, the alert in Sinhala](docs/media/atlas-demo.gif)

## Run it with Docker (recommended)

**Prerequisites:** Docker with Compose v2: [Docker Desktop](https://www.docker.com/products/docker-desktop/)
on Windows or macOS, or Docker Engine with the compose plugin on Linux. Nothing else: no Python,
Node, database, AI key or hardware is needed. About 1 GB of disk for the image.

```bash
git clone https://github.com/Wicky2002/modelx-claptac.git
cd modelx-claptac
docker compose up --build
```

The first build takes a few minutes (it builds the console and installs the map and optimisation
libraries). When the log says `Uvicorn running on http://0.0.0.0:8000`, open:

| What | Address |
|---|---|
| The console (start here) | <http://localhost:8000/> |
| The earlier responder dashboard | <http://localhost:8000/dashboard> |
| API documentation | <http://localhost:8000/docs> |
| Health check | <http://localhost:8000/health> |

Then, in the console:

1. Open **Practice drills** and start *Ratnapura, Cyclone Ditwah floods, November 2025* (real data).
2. Watch **Overview** and **Map**: the soil saturates and the river rises past the danger line;
   ATLAS opens an incident and plans evacuation on its own.
3. Go to **Decisions**: ATLAS asks before warning the public. Type a name and approve.
4. See the alert in Sinhala, Tamil and English under **Alerts & reports**.

Also try the landslide and earthquake drills.

**Live mode (needs internet).** On **Overview** or **Practice drills**, press *Start live mode*. ATLAS
reads today's real Kalu Ganga level at Ratnapura (Irrigation Department) and the rain around it every
10 minutes, sends them through the Sentinel like any sensor, and shows a 12-hour river forecast with
its range. Every number says how old it is; a silent gauge is shown as stale, never filled in. Live
mode and drills cannot run at the same time.

**Useful commands**

```bash
docker compose up -d --build          # run in the background
docker compose logs -f atlas          # follow the log
docker compose down                   # stop (saved state is kept)
docker compose down -v                # stop and delete saved state: a clean start for the next demo
docker compose run --rm atlas python -m pytest -q     # the test suite, inside the container
ATLAS_PORT=8080 docker compose up     # if port 8000 is taken (then open http://localhost:8080)
docker compose --profile sensors up   # also start an MQTT broker for Raspberry Pi sensor nodes
```

**Configuration.** None is required. To change anything, copy `.env.example` to `.env` before
starting; Compose reads it automatically. The main settings are in [Configuration](#configuration)
below (an optional AI model key, access codes and roles, the site). State (the database, the audit
ledger, saved AI settings) lives in the `atlas-state` Docker volume, so it survives restarts until
`docker compose down -v`.

**Do testers need to log in? No.** With no access codes set (the default), the console opens in
**open demo mode**: everyone has full access, and the menu says "Open demo mode". Nothing to type.

To see the role-based access at work instead, put these demo codes in `.env` (the same line is in
`.env.example`), restart with `docker compose up`, and use **sign in** at the bottom of the menu:

```bash
ATLAS_TOKENS=[{"token":"admin-demo","name":"Demo Admin","role":"admin"},{"token":"commander-demo","name":"Demo Commander","role":"commander"},{"token":"developer-demo","name":"Demo Developer","role":"developer"},{"token":"viewer-demo","name":"Demo Viewer","role":"viewer"},{"token":"officer-demo","name":"Demo District Officer","role":"district_officer"},{"token":"evac-demo","name":"Demo Evacuation Lead","role":"evacuation_lead"},{"token":"reader-demo","name":"Demo Report Reader","role":"report_reader"},{"token":"field-demo","name":"Demo Field Officer","role":"field_officer"}]
```

| Access code | Role | Can |
|---|---|---|
| `admin-demo` | Admin | everything, including AI model settings |
| `commander-demo` | Incident Commander | approve or reject decisions, update missions, pause agents, run drills, read the audit log |
| `developer-demo` | Developer | drills, red team, what-if, evaluations, experiments |
| `viewer-demo` | Viewer | look at everything, change nothing |
| `officer-demo` | District officer | the district at a glance; decide approvals, update missions, confirm field reports, run drills |
| `evac-demo` | Evacuation lead | the operations board: people, shelters, teams, missions; confirm road reports |
| `reader-demo` | Report reader | a read-only briefing to read and print |
| `field-demo` | Field officer | the phone page: photograph a blocked road and send it |

These are demo values for evaluation, not secrets; use your own codes for anything real.

**Notes.** The map's background imagery and the rain radar come from public map services and need
internet; everything else, including the map's own layers, works offline. On Windows, if Docker
Desktop fails to start with an error about `userAnalyticsOtlpHttp.sock`, quit it, rename
`%LOCALAPPDATA%\Docker\run` to anything else, and start it again.

### Without Docker

Python 3.11+ (and Node 20 only if you change the console):

```bash
pip install -r requirements.txt
uvicorn atlas.api.main:app            # then open http://127.0.0.1:8000/
```

---

## The console

### A different view for each person

Each access code has a role, and each role gets its own view of the same system. The map is the
same for everyone.

| Role | View | What they see |
|---|---|---|
| **District officer** | Situation (light) | The district at a glance in pictures: the river against its danger levels, how far the response has got, people moved, shelters filling, risk by area, teams and roads, and what is waiting for their decision. Also decisions, field reports, alerts, incidents and Ask ATLAS. |
| **Evacuation lead** | Operations (dark) | Who is moving where: people, shelters and teams, a board of missions by stage, and the road reports sent from the field. |
| **Report reader** | Briefing (read only) | The situation as one document to read top to bottom, print or save as PDF. |
| **Field officer** | Phone | Four steps: what they saw, a photo, where it is (phone location or the demo spot) and a note. Their own reports and what happened to them. |
| Admin and the original roles | Full console | Every page, as below. |

In open demo mode there are no codes, so a **View as** menu at the bottom of the side menu switches
between these views. It changes only what is shown, not what anyone may do.

**Road reports from the field.** A field officer photographs a blocked road on their phone and sends it.
ATLAS shrinks the photo and strips its metadata, places the report on the nearest road on its map and
checks it against the river data. Nothing changes until a district officer or evacuation lead looks at
the photo and confirms it, with their name recorded. A confirmed report closes that road for the
evacuation agent, so routes go around it and the map shows it closed. A rejected one changes nothing.
Every step goes to the audit ledger. See [field reports](docs/field-reports.md). On a phone, reading the
location needs an https address (for example a Cloudflare quick tunnel); without it, use the demo location.

### Pages

The full console has two parts. The first is for the people running the response and is written in
plain language. The second is for the people building and checking the system.

**Operations** (what a district officer uses)

| Page | What it is for |
|---|---|
| **Overview** | What is happening now, and what needs you: open incidents, decisions waiting, missions, sensors against their danger lines, the latest situation report, and in live mode the real river at Ratnapura with its forecast. |
| **Incidents** | Each incident's assessment: who is at risk, what has been planned, and the gaps still open in the response. |
| **Map** | A live 3D view of the area: streets or satellite, hills in 3D, live rain radar, roads coloured by how likely they are to be passable, evacuation routes, shelters, teams and sensors. Click anything to follow it. A guided tour flies through the situation, and a fly-along follows an evacuation route. |
| **Decisions** | Actions ATLAS will not take without a person: what it wants to do, why, and why it needs you. Approve or reject; your name is recorded. |
| **Field reports** | Photos of blocked roads sent by field officers, placed on the road map with ATLAS's checks. Confirm or reject; a confirmed one closes the road for routing. |
| **Alerts & reports** | Public alerts that went out (Sinhala, Tamil, English, and a standard CAP file for warning systems) and the situation reports for the operations room. |
| **Teams & missions** | Work sent to rescue teams and vehicles, with buttons to record what a team reports by radio. |
| **Ask ATLAS** | Questions in plain words. Answers come only from what the system has recorded; anything it cannot back up is struck out. |
| **Practice drills** | Live mode on real data, a replay of a real past disaster, and a one-click test of the safety rules. |

**For technical staff** (collapsed by default): runs and traces, the event timeline, the agent graph,
the agents (with pause and resume), AI advice with evidence, automatic evaluations, ten benchmark
exercises, the playground (what-if and red team), metrics, the safety rules, the audit log,
**Data & history** (data sources and the training datasets, with their class balance and evaluation),
**Model review** (each trained model's metrics, drift and promotion history) and AI model settings.

A command line drives the same API:

```bash
python -m atlas.manager.cli agents list
python -m atlas.manager.cli scenario start ratnapura_ditwah_2025 --speed 30
python -m atlas.manager.cli approvals list
python -m atlas.manager.cli eval run          # exits 2 on a critical safety failure, so CI can gate on it
```

---

## How it works

```mermaid
flowchart TB
  subgraph FIELD["Field hardware"]
    NODE["Sensor nodes (Raspberry Pi)<br/>river level · rain · soil · slope tilt"]
    GW["LoRa gateway (Pi + SX1278)<br/>signed frames, repeats dropped"]
    NODE -- "LoRa radio, 433 MHz<br/>(no mobile signal needed)" --> GW
  end
  subgraph FEEDS["Data feeds and reports"]
    REAL["Irrigation Dept gauges · Open-Meteo<br/>USGS earthquakes (live watcher)"]
    REP["Official warnings · field reports"]
    SAR["Sentinel-1 radar scenes"]
  end
  GW -- "HTTP or MQTT" --> INGEST
  NODE -. "MQTT (within Wi-Fi)" .-> INGEST
  REAL --> INGEST
  REP --> INGEST
  SAR --> INGEST
  INGEST["Ingest API"] --> A1
  INGEST -- "radar scene" --> A2

  subgraph AGENTS["Agents on one event bus (every hand-off recorded)"]
    A1["A1 Sentinel<br/>checks, de-duplicates, scores:<br/>flood · landslide · earthquake"]
    A2["A2 Hazard & vulnerability"]
    A3["A3 Incident Commander<br/>(the only agent that delegates)"]
    A5["A5 Triage"]
    A4["A4 Evacuation<br/>(routes on real roads)"]
    A7["A7 Shelter"]
    A6["A6 Logistics"]
    A1 -- trigger --> A2 --> A3
    A3 --> A5 & A4 & A7 & A6
    A2 -- "flooded roads" --> A4
  end

  subgraph TRAIN["Offline training, each test set scored once"]
    DS["Training datasets<br/>MMFlood · disaster-news articles<br/>Mawiongrim slope sensors · Ratnapura gauge history"]
    TR["Training and evaluation<br/>U-Nets · genetic-algorithm search<br/>XLM-R · LightGBM"]
    DS --> TR
  end

  subgraph LEARN["Trained models, through the model registry"]
    RC["Report classifier<br/>keyword rules + XLM-R"]
    RF["Radar flood model<br/>three U-Nets"]
    A10["A10 Data & Learning<br/>watches drift and metrics"]
    FC["River forecast<br/>LightGBM, 1 to 12 h, with a range"]
  end
  FC -. "advisory only, never an alarm" .-> CONSOLE
  RC -. "hazard scores for field reports" .-> A1
  RF -. "which roads are under water" .-> A2
  TR -- "registered with data and metrics" --> RC & RF & FC

  subgraph CB["Control boundary"]
    PE["Policy engine"] --> GWY["Action Gateway"]
    GWY -- "high-consequence:<br/>evacuation alerts, many teams" --> HUMAN(["A person decides"])
  end
  A5 & A4 & A7 & A6 -- "one reconciled plan" --> PE
  HUMAN -- approve --> GWY
  GWY --> A8["A8 Dispatch<br/>missions to teams"]
  GWY --> A9["A9 Public alerts & reports<br/>Sinhala · Tamil · English · CAP"]
  A10 -- "promote or roll back a model:<br/>always a person's decision" --> GWY

  subgraph MEMORY["Shared state"]
    LEDGER[("Ledger<br/>append-only, hash-chained")]
    COP[("Common operating picture")]
    KG[("Knowledge graph<br/>and ontology")]
  end
  AGENTS -.-> COP
  CB -.-> LEDGER
  COP -.-> KG
  KG -.-> ADV["Intelligence advisor<br/>reads only; every claim checked"]
  A8 -. "mission status" .-> A3

  CONSOLE["Console: overview · 3D map · decisions · alerts<br/>missions · field radio · practice drills"]
  COP -.-> CONSOLE
  HUMAN --- CONSOLE
```


- **Agents never message each other directly.** They publish typed events on one bus; every event,
  its cause and its timing are recorded, so any decision can be traced back to the reading that
  started it.
- **Only A3 delegates; only A8 and A9 act, and only after the Gateway authorises.** Every action has
  an idempotency key, so a retry never sends the same order twice.
- **Numbers come from tools, not from a language model.** Routes (NetworkX on real OpenStreetMap
  roads with elevation), shelter placement (OR-Tools CP-SAT), priorities and risk levels are
  deterministic and auditable. The AI model, when one is configured, only advises and writes text,
  and runs outside the decision path.
- **Trained models only inform, and only once a person has promoted them.** The radar flood model
  tells A2 which roads are under water, so A4's routes avoid them; it can close a road but never
  lower a risk level, so the gauge warnings always hold. The report classifier checks whether a
  field report's text agrees with its hazard; agreement raises A1's confidence in the report a
  little, like one corroborating source. No model can raise or hold back an alarm. A model is
  registered as a candidate, runs in shadow, and goes live only with human approval. With no live
  model, the agents use their tested rules. The Docker image registers both trained models as
  candidates, so they appear under **Model review**; their weights are not shipped in the image.
- **The system replans** when new evidence arrives, within a bounded number of retries, then
  escalates to a person instead of looping.

**Autonomy: level 3.** Routine work runs and is logged. A person must approve every evacuation or
district-wide alert, any mission that commits more than two teams or vehicles, cancelling a
mission, and closing a major road. A missing or malformed detail counts as high-consequence.

---

## What is built

| Area | What it does | Read more |
|---|---|---|
| **Agents A1–A10** | The full loop above for floods, landslides and earthquakes, persistent across restarts, with per-incident state and bounded replanning. A10 watches the trained models. | [orchestration](docs/orchestration.md) |
| **Trained models** | A radar flood model (three U-Nets on Sentinel-1, trained on MMFlood) and a report classifier (keyword rules and a fine-tuned XLM-R), each scored once on a held-out test set. Weights are kept outside git. | [evaluation](docs/evaluation.md) |
| **Model registry** | Every model version with its data, metrics and threshold; candidate → shadow → live, where live needs a person's approval, with one-step rollback. Every prediction is logged. | [model registry](docs/model-registry.md) |
| **Control boundary** | Deny-by-default policy, per-agent identity, approvals, refusal of plans built on out-of-date information, idempotent execution, hash-chained ledger. | [control boundary](docs/control-boundary.md) |
| **Knowledge graph and ontology** | A typed world graph of roads, junctions, shelters, gauges, missions, groups and incidents. It rejects claims about things that do not exist, and answers "what depends on this road?". | [knowledge graph](docs/knowledge-graph.md) |
| **Intelligence** | Advice after each planning round, questions in plain words and field-report extraction. Every claim is checked against recorded evidence, and sentences naming unknown places are flagged. Works offline; OpenAI or Anthropic can be configured. | [intelligence](docs/intelligence.md) |
| **Real data** | River, rainfall and soil sources with an offline cache, plus history for earthquakes, tsunami and drought. Two replays of Cyclone Ditwah at Ratnapura from real records. | [data and hazards](docs/data-and-hazards.md) |
| **Field sensors and LoRa** | Raspberry Pi sensor nodes (river level, rain, soil, slope tilt) send over MQTT, or over a LoRa radio link (SX1278, 433 MHz) where there is no mobile signal. The gateway checks each frame's signature, drops repeats and forwards the same sensor readings; its link health (signal, messages, gaps) shows on the console. A mock radio for demos. | [hardware](hardware/README.md), [LoRa](hardware/lora/README.md) |
| **Public alerts** | CAP 1.2 alerts from fixed, checked phrasing in Sinhala, Tamil and English. | `atlas/agents/a9_comms.py` |
| **Observability** | Every incident is a trace (OpenTelemetry model, OTLP export); an event timeline; eighteen automatic evaluators, with the safety-critical ones gating CI. | [manager API](docs/manager_openapi.json) |
| **Testing tools** | A red-team suite (21 attempts to break the rules), what-if replays, ten seeded benchmark exercises, and the A/B/C routing evaluation. | [benchmarks](docs/simulation-benchmark.md) |
| **Access and audit** | Named permissions per route; roles admin, commander, developer, ai_lead, platform_engineer, viewer, district_officer, evacuation_lead, report_reader, field_officer, each with its own view; every change is audited automatically, never with a secret. | `.env.example` |

### Results we can reproduce

| Check | Result | Command |
|---|---|---|
| Automated tests | 1,228 pass | `pytest` |
| Red team: attempts to bypass the rules | 21 of 21 handled correctly | Practice drills → Test the safety rules |
| Benchmark exercises (10 tasks × 3 seeds) | 30 of 30 pass | `python -m atlas.benchmark run --seeds 42,43,44` |
| Proposal's routing results table | 24 of 24 numbers reproduced | `python -m eval.run_abc` |
| Safety evaluators on a Ditwah replay | 34 of 34 checks pass, 0 critical failures | Technical → Evaluations |

Trained-model results are under [Data, models and evaluation](#data-models-and-evaluation).

Numbers on the benchmark and drills come from real agents running on synthetic or replayed data with
scripted human and field responses. They show the software behaves as designed; they are not a
field trial.

---

## Data, models and evaluation

### Training datasets

The first four are public under CC BY 4.0; the gauge history is MIT. Each has a dataset card (`atlas/datasets/cards/`) with its
origin, licence, coverage, label meaning, missing values and limits, and a split file
(`data/splits/`) so no event, article or hour appears on two sides. Raw data and weights are kept
outside git.

| Dataset | What it is | Used for | Split |
|---|---|---|---|
| [MMFlood](https://zenodo.org/records/6534637) | 1,748 Sentinel-1 radar tiles (VV, VH) with elevation, hydrography and flood masks, from 95 flood events in 43 countries | Radar flood model | MMFlood's own event split; test is 34 events, 386 tiles. Flood is only 4.5% of pixels |
| [Disaster-news articles](https://ieee-dataport.org/documents/dataset-extract-event-location-and-impact-information-disaster-news-articles) | 7,692 news articles labelled with hazard type, plus which sentences give the location and the impact | Report classifier | By article, duplicates kept together; test is 770 articles |
| [Mawiongrim landslide sensors](https://ieee-dataport.org/documents/real-time-landslide-dataset-mawiongrim-meghalaya-india) | One month of hourly rain, water level, inclinometer and tensiometer readings from one slope in Meghalaya | Sensor forecasting study | By time: 70% / 15% / 15% |
| [AIFloodSense](https://ieee-dataport.org/documents/aifloodsense) | 470 aerial flood photos with flood masks, 64 countries | Carded and split only; no model trained on it yet | Re-split by flood name, because published test images shared events with training |
| [Ratnapura gauge history](https://github.com/nuuuwan/lk_irrigation) | 9,022 Irrigation Department readings of the Kalu Ganga at Ratnapura, Nov 2025 to Dec 2026, with Open-Meteo hourly rain | River forecast | By time: 70% / 15% / 15%; test is 11 Oct to 6 Dec 2026 |

### Real-world data for replays and the map

| Source | Used for |
|---|---|
| Irrigation Department river gauges | The Ditwah replay (Ratnapura peaked at 10.21 m on 28 Nov 2025) and live mode |
| Open-Meteo | ERA5 reanalysis rain and soil moisture for the replays; forecast-model rain for live mode |
| GDACS, IBTrACS, NOAA tsunami, USGS | Hazard history, and live earthquake reports |
| Sentinel-1 (Planetary Computer), Copernicus GLO-30 elevation, JRC permanent water | Flood layers for Ratnapura during Ditwah ([study](docs/ratnapura-sentinel1.md)) |
| OpenStreetMap | The road network the evacuation routes run on |

Every source and what we found when checking it: [data and hazards](docs/data-and-hazards.md).

### Models

| Model | How it was built | Connected to |
|---|---|---|
| **Radar flood** | Three U-Nets (two ResNet-34, one ResNet-50) averaged, inputs VV, VH, elevation and hydrography. Training settings explored with a genetic-algorithm search, scored on validation. No flood allowed on slopes over 10°. Probabilities calibrated by temperature scaling; threshold chosen on validation. | A2, on a radar scene: tells A4 which roads are under water |
| **Report classifier** | XLM-R fine-tuned on the news articles for hazard type and for location and impact sentences, plus keyword rules. Per hazard, the hybrid keeps whichever rule scored best on validation (keywords, XLM-R, or keywords checked by XLM-R); sentences use XLM-R. | A1, on a field report: agreement raises its confidence a little |
| **River forecast** | LightGBM quantile models (10%, 50%, 90%) for the change in level 1, 3, 6 and 12 hours ahead, from the gauge's recent levels and the last two days' rain. Version 2: retrained on more months, range calibrated by split-conformal prediction; catchment rain was tried and dropped on validation. CPU only. | Live mode only: shown to the officer with its range. Feeds no agent and never raises or holds back an alarm ([details](docs/river-forecast.md)) |
| **Sensor forecast** (study) | LightGBM against persistence, 1 to 6 hours ahead, on Mawiongrim. CPU only. | Not connected: the data has no landslide events ([study](docs/mawiongrim-forecast.md)) |

Models enter through the [model registry](docs/model-registry.md): candidate, then shadow, then live
only with a person's approval, with one-step rollback. A10 watches drift. Code is in `training/`.

### Evaluation

Every test set was scored once, after all choices were fixed on validation.

| Model | Test set | Result | Baseline |
|---|---|---|---|
| Radar flood | MMFlood, 34 unseen events | mean event F1 **0.340**, pixel F1 0.497, IoU 0.330, calibration error 1.9% | VV threshold: 0.215, 0.301, 0.177 |
| Report reading (XLM-R) | 770 articles | location sentences F1 **0.948**, impact sentences F1 **0.988** | keyword rules: 0.648, 0.657 |
| Hazard type | 770 articles | keyword rules macro-F1 **0.866**; XLM-R 0.667 | |
| River forecast v1, 3 h / 6 h | Ratnapura, 11 Oct to 6 Dec 2026 | MAE **0.15 m** / **0.33 m**; the 80% range held the truth 67% of the time | persistence: 0.27 m / 0.48 m |
| River forecast v2, 3 h / 6 h | Ratnapura, 6 to 11 Dec 2026: days neither version had seen | MAE **0.07 m** / **0.13 m**; the 80% range held the truth 92% / 96% (errs wide) | persistence: 0.13 m / 0.22 m; v1 on the same days 0.06 m / 0.13 m |
| Sensor forecast, 6 h | Mawiongrim, last 15% of hours | LightGBM cuts RMSE by about 20% | persistence; persistence wins at 1 h |

What these results do not show:

- On Ratnapura, the radar model does not separate flood from the dry-season baseline, and no pass
  caught the flood peak ([why](docs/ratnapura-sentinel1.md)). The map treats radar there as "no
  confident detection", not "no flood".
- The news labels look machine-generated, so report scores measure agreement with the labelling
  rules. English only.
- Mawiongrim is one month at one site, so the forecast is a study, not a warning.
- The river forecast v1's range was too narrow (67%, not 80%), and it caught fewer than half of the
  alert-level crossings 6 hours ahead. Version 2 calibrates the range, which now errs wide, but is no
  more accurate; its fresh test is five days with one moderate rise and no flood. It is one station with
  one large flood, in training. The console says so beside it ([details](docs/river-forecast.md)).

Full results and how to reproduce them: [evaluation](docs/evaluation.md).

## Proposal and what we built

We built what the proposal describes: a perceive, reason, plan, validate and communicate loop on the
Ratnapura road network, with a live map, situation reports, evacuation alerts and a human-approval
gate. Where we changed the technology, this is why:

| Proposal | Built | Why |
|---|---|---|
| Six agents | Ten agents plus a control boundary | Planning split into evacuation, triage, logistics and shelter, each checkable on its own (the proposal's section 11 anticipated this). A10 watches the trained models. |
| Flask + Folium dashboard | FastAPI + a React console with a MapLibre 3D map; the Folium responder page is still at `/dashboard` | Typed API contracts, live updates and a map usable by non-technical staff. |
| RDFLib / OWL ontology | A YAML ontology validated at load time, over a NetworkX world graph | The same checks (types, relations, units, evidence) with fewer moving parts; migration to a graph store remains possible. |
| LangGraph orchestration | A small asyncio event bus with recorded causes | The proposal named a custom orchestrator as the fallback. Ours makes every hand-off persistent and replayable, which the audit trail needs. |
| LLM on the reasoning path | Deterministic tools decide; the AI model advises and writes text, checked against records | Works with no internet or key, and a model error cannot move a vehicle. |
| Vector database | Not needed yet | Reports are short and structured enough to extract directly. |
| — | LoRa field link, real Ditwah replays, red team, benchmarks, 3D map, trained radar and report models, model registry | Added during development. |

---

## Configuration

Copy `.env.example` to `.env`. Nothing is required for the demo. The main settings:

| Setting | Purpose |
|---|---|
| `ATLAS_SITE` | Which road network and shelters to load (`ratnapura`, `kandy`, `colombo_fort`). |
| `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL` | Optional AI model for advice and text; can also be set in the console (Technical → AI model settings). |
| `ATLAS_TOKENS` | Access codes and roles. With none set the console runs in open demo mode. |
| `ATLAS_OTLP_ENDPOINT` | Send traces to any OpenTelemetry collector. |
| `LORA_HMAC_KEY` | Shared key for signed LoRa frames. Never commit a real one. |

The map uses public, keyless services: OpenStreetMap tiles, Esri World Imagery, AWS open terrain
tiles and RainViewer radar. With no internet, the ATLAS layers (roads, routes, shelters, teams,
sensors) still draw.

---

## Project structure

```
atlas/
  core/          events (team contract), event bus, COP, config
  agents/        A1 Sentinel … A10 Data & Learning
  orchestration/ A3's reconciliation and planning helpers
  control/       policy engine, Action Gateway, approvals
  knowledge/     ontology, world graph, entity guard, evidence index
  intelligence/  advisor, questions, extraction, providers and settings
  ingest/        sensors (MQTT/HTTP), LoRa gateway, scenario replayer
  datasets/      real data adapters, dataset cards and cache
  learning/      model registry, predict(), model contracts, the trained versions
  manager/       registry, traces, evaluations, access, audit, CLI
  benchmark/     seeded benchmark exercises
  api/           FastAPI routes
  dashboard/     developer views and the built console (static/manager)
frontend/        the console (React + TypeScript + MapLibre)
training/        training code: radar flood, report reading, sensor forecasting
hardware/        Raspberry Pi node, LoRa node and gateway
config/          policy.yaml, ontology.yaml, sentinel.yaml, reasoning.yaml
data/            road networks, scenarios, reference data, benchmarks, dataset splits, model-review data
eval/            A/B/C routing evaluation, end-to-end drill check
deploy/          Hugging Face Space
docs/            design of each component, data sources, API contract
tests/
```

## Who built what

| Area | Built by | Read more |
|---|---|---|
| Field hardware, the LoRa link, sensor drivers and the bench replay | Hasindu Viduranga | [hardware](hardware/README.md), [LoRa](hardware/lora/README.md) |
| Datasets and splits, the radar flood and report models, the Ratnapura radar study, the sensor forecasting study, live mode and the river forecast; the first console and map, data sources, control boundary, manager, integration and hosting | Dinuka Wickramasinghe | [evaluation](docs/evaluation.md), [Sentinel-1 at Ratnapura](docs/ratnapura-sentinel1.md), [Mawiongrim forecast](docs/mawiongrim-forecast.md), [river forecast](docs/river-forecast.md), [control boundary](docs/control-boundary.md), [data and hazards](docs/data-and-hazards.md) |
| Platform, Sentinel, orchestration, intelligence, benchmarks; the console's information labels, map rework, console audit, and the data and model-review pages | Aeshan Rosa | [platform](docs/reasoning-integration.md), [orchestration](docs/orchestration.md), [intelligence](docs/intelligence.md), [benchmarks](docs/simulation-benchmark.md) |
| Routing, shelters, logistics, ontology and knowledge graph; the model registry, connecting models to the agents, A10 Data & Learning, and evaluation | Sumudu Ratnayake | [routing](docs/routing-integration.md), [knowledge graph](docs/knowledge-graph.md), [model registry](docs/model-registry.md) |

## Hosting

The demo ran on Hugging Face Spaces at <https://huggingface.co/spaces/Wicky2002/atlas>, from the same
Docker image. The Space is paused for now; run it locally with Docker as above. To deploy your own copy, see [deploy/huggingface](deploy/huggingface/README.md). A
GitHub Actions workflow can open the Space to keep it awake; it now runs only by hand, since the Space is paused.

## Development

```bash
pytest                                        # the whole suite
python eval/e2e_drill.py http://localhost:8000  # the Ditwah drill end to end against a running app
ruff check atlas tests
cd frontend && npm install && npm run build   # rebuilds the console into atlas/dashboard/static/manager/
python -m atlas.manager.openapi               # after changing a manager endpoint (a test checks it)
pip install -r training/requirements.txt      # training code (needs a GPU for the flood models)
```

## Credits and AI use

- Gauge data: [nuuuwan/lk_irrigation](https://github.com/nuuuwan/lk_irrigation) (MIT), a scrape of the
  Irrigation Department's river-level dashboard. Weather: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0).
  Roads: OpenStreetMap contributors (ODbL). Training datasets and their licences are listed above.
- Open-source libraries we build on are listed in `requirements.txt`, `training/requirements.txt`, `training/reports/requirements.txt` and
  `frontend/package.json`, among them FastAPI, LightGBM, PyTorch, Hugging Face Transformers (XLM-R) and
  MapLibre GL.
- AI coding assistants (Claude Code) helped write parts of the code, tests and documentation. Changes
  went in through pull requests, and every result in this README comes from code in this repository
  that anyone can rerun.

## Team

Dinuka Wickramasinghe (lead) · Sumudu Ratnayake · Hasindu Viduranga · Aeshan Rosa
