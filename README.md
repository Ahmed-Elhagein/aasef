# AASEF Wind Intelligence

[![CI](https://github.com/Ahmed-Elhagein/aasef/actions/workflows/ci.yml/badge.svg)](https://github.com/Ahmed-Elhagein/aasef/actions/workflows/ci.yml)

**AI condition monitoring for wind turbines.** AASEF learns how a *healthy* turbine behaves from its own SCADA data,
scores every new 10-minute reading against that baseline as it arrives, and turns sustained deviations into explained
alerts that engineers can investigate, document and act on.

**Live demo:** https://aasef-production.up.railway.app &nbsp;·&nbsp;
**Video:** [4-minute overview, in Arabic](https://drive.google.com/file/d/1z0gUrdCTOwmWqlm-3IORNy9gsjiiHAL2/view) &nbsp;·&nbsp;
**Presentation:** [PDF](Presentation/AASEF_Project_Presentation.pdf) &nbsp;·&nbsp;
**Proposal:** [PDF](Proposal/AASEF_Project_Proposal_v2.pdf) &nbsp;·&nbsp;
**Data:** DkIT Vestas V52, 10-minute SCADA 2006-2020 ([doi:10.17632/tm988rs48k.2](https://doi.org/10.17632/tm988rs48k.2), CC BY 4.0)

![Live monitoring: each reading scored as it arrives](docs/screenshots/03-live-monitoring.png)

> Alerts are statistical deviations from a healthy-turbine model, to be reviewed by an engineer. They are not confirmed faults.

---

## Contents
[Try it in two minutes](#try-it-in-two-minutes) · [Features](#features) · [How it works](#how-it-works) ·
[Results](#results) · [Live monitoring API](#live-monitoring-api) · [Run it yourself](#run-it-yourself) ·
[Configuration](#configuration) · [Documentation](#documentation) · [Limitations](#limitations) · [Team](#team)

## Try it in two minutes
1. Open the [live demo](https://aasef-production.up.railway.app) and sign in with the account you were given.
2. Go to **Live monitoring**. Choose **Stored history (replay)**, start from **2020-02-22**, speed **10 records a second**, and press **Start**.
3. Watch the five tiles update with every reading. Within about 20 seconds the gearbox oil temperature drops far below
   its healthy expectation, the tile turns red and live alert `LIVE-202002230530` opens. It opens at the same
   timestamp as the offline alert `ALR-0221`.
4. Open **Alerts → ALR-0221** to see the full explanation: measured vs expected, the deviation chart, the evidence and
   the inputs the expectation depends on. From there you can start an investigation and download a PDF report.

## Features

| | |
|---|---|
| **Healthy-turbine models** | One gradient-boosting model per signal: active power and four drivetrain temperatures (gearbox oil, gearbox bearing, generator winding, generator bearing). |
| **Live monitoring** | Every 10-minute reading is scored the moment it arrives and pushed to the browser over Server-Sent Events. Live alerts open, grow and close as data comes in. Replay stored or imported data at any speed, or push real readings from a SCADA gateway. |
| **Explained alerts** | Severity, a plain-language summary, operating context at the peak, and the model inputs the expectation relies on. No root-cause claims. |
| **Investigations** | Status, priority, outcome, notes and a PDF report. Closing an investigation updates its alert. |
| **Maintenance assistant** | Answers only from approved documents (PDF, Markdown, text) and cites document and page. |
| **CSV import** | Column mapping for any SCADA export, with unit conversion, separator and date-format detection, a quality report and scoring by the trained models. |
| **Exports** | Alerts, signals, reports and imported data, produced in the background. |
| **Roles** | Viewer, engineer and admin. Layouts for desktop, tablet and phone. An in-app "How AASEF works" page. |

| | |
|---|---|
| ![Overview](docs/screenshots/02-overview.png) **Overview**: open alerts, capacity factor, alerts per month | ![Alert detail](docs/screenshots/04-alert-detail.png) **Alert detail**: explanation, evidence and next steps |
| ![Signal analysis](docs/screenshots/05-signal-analysis.png) **Signal analysis**: measured vs healthy expectation | ![Model performance](docs/screenshots/10-model-performance.png) **Model performance**: accuracy and fault-injection results |

## How it works

```mermaid
flowchart LR
  A[10-minute SCADA reading] --> B{Operating?<br/>wind > 4 m/s, power > 0}
  B -- no --> X[not scored]
  B -- yes --> C[Healthy-turbine model<br/>predicts expected value]
  C --> D[residual = measured - expected]
  D --> E[robust z-score<br/>median and MAD of validation errors]
  E --> F[smoothed over 6 to 72 h]
  F --> G{beyond threshold<br/>for 3 h or more?}
  G -- yes --> H[Alert with explanation]
  H --> I[Investigation, notes, PDF report]
```

Each model learns healthy behaviour from 2006-2011 using:
- wind speed, corrected for air density
- turbulence and yaw alignment
- recent power
- ambient and nacelle temperature

Residuals are standardised with the median and MAD of validation errors, then smoothed over a window chosen per signal
on validation faults. A deviation beyond a calibrated threshold for 3 hours or more becomes an event, and events within
24 hours merge into one alert. Thresholds allow about 0.5 false alerts per month per signal on the 2012-2013 validation
years. Generator-temperature models start in April 2011 because of a sensor level shift.

The live stream uses exactly the same features, models, smoothing and event rule as the offline pipeline. Scored record
by record, it matches the offline scores to within 0.01 standard deviations
([test](backend/tests/test_stream.py)).

## Results
DkIT data. Trained on 2006-2011, tuned on 2012-2013, tested on 2014-2015.

| Signal | Test error (MAE) | False alerts / month |
|---|---|---|
| Active power | 12.9 kW (1.5% of rated) | 0.04 |
| Gearbox oil temperature | 1.05 degC | 0.29 |
| Gearbox bearing temperature | 1.02 degC | 0.25 |
| Generator winding temperature | 2.45 degC | 0.08 |
| Generator bearing temperature | 4.93 degC | 0.88 |

**Fault-injection testing** (20 simulated faults per type in the test years):

| Injected fault | AASEF | Isolation Forest | Fixed temperature limit |
|---|---|---|---|
| Gearbox oil drift +12 degC over 14 days | **100%** | 30% | 45% |
| Generator winding drift +10 degC over 14 days | **85%** | 15% | 0% |
| Generator bearing step +8 degC for 7 days | **30%** | 0% | 0% |
| Power derate -10% for 7 days | **55%** | 5% | cannot detect |

**Retrospective:** gearbox alerts rose from about 5 to 13 a year in the three years before the documented 2018-2019
gearbox changeout. This is a correlation, not proof.

Method, detection delays and limitations: [docs/RESULTS.md](docs/RESULTS.md).

## Live monitoring API
The Live monitoring screen covers replays. To feed real readings from a SCADA gateway or script, use an engineer or
admin token:

```bash
# 1. start a stream that accepts pushed readings (its alerts go to the alert register)
curl -X POST https://<host>/api/stream/start -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" -d '{"source": "ingest"}'

# 2. push readings, oldest first (kW, m/s, degC)
curl -X POST https://<host>/api/stream/readings -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"readings": [{"timestamp": "2026-12-16T10:00", "values": {"WindSpeed": 8.2, "Power": 410, "GearOilTemp": 52.1}}]}'

# 3. subscribe to scored results
curl -N https://<host>/api/stream/events -H "Authorization: Bearer $TOKEN"
```

All endpoints: [docs/API.md](docs/API.md). Swagger UI is at `/docs` on a running instance.

## Run it yourself

### Docker (recommended)
```bash
cp .env.example .env                 # set AASEF_SECRET (32+ chars) and ADMIN_PASSWORD
cp path/to/VestasV52_10_min_raw_SCADA_DkIT_30_Jan2006-12_Mar2020.xlsx input/
docker compose up -d --build         # prepares the data and trains the models (~2 min), then serves
```
Open http://localhost:8000 and sign in as `admin@aasef.local` with your `ADMIN_PASSWORD`.

### Without Docker
Requirements: Python 3.11+ and Node.js 20+.
```bash
pip install -r requirements.txt
python -m backend.ml.prepare_data path/to/VestasV52_....xlsx     # or the .csv
python -m backend.ml.train                                       # ~2 min
export ADMIN_PASSWORD='choose-one' AASEF_SECRET='at-least-32-random-characters'   # Windows: set NAME=value
uvicorn backend.app.main:app --reload                            # API at http://localhost:8000, Swagger at /docs
cd frontend && npm install && npm run dev                        # app at http://localhost:5173
```

### Railway
The repository deploys as-is with the included `Dockerfile` and `railway.json`. Set `AASEF_SECRET` and
`ADMIN_PASSWORD`, plus `AASEF_SCADA_URL` (a direct download link to the DkIT file). The container downloads the file,
prepares it and trains the models on first start. Other platforms and HTTPS on a VM: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### No DkIT file?
`python -m backend.ml.demo_data` writes a stand-in file with the same columns so the software runs end to end (this is
what CI uses). Its outputs are not project results.

### Tests
```bash
pytest backend/tests                                             # 10 tests, needs the trained artifacts
cd frontend && VITE_API_URL=http://127.0.0.1:8001 npm test       # against a fresh API on port 8001, admin password TestPass123!
```

## Configuration

| Variable | Required | Purpose |
|---|---|---|
| `AASEF_SECRET` | yes | Signing key for login tokens, at least 32 random characters |
| `ADMIN_PASSWORD` | yes | Password of the first administrator, created on first start |
| `ADMIN_EMAIL` | no | Email of the first administrator (default `admin@aasef.local`) |
| `AASEF_SCADA_URL` | no | Direct link to the DkIT `.xlsx`/`.csv`, for hosts that build from Git (Railway) |
| `ANTHROPIC_API_KEY` | no | Written answers in the maintenance assistant. Without it, the assistant returns the matching passages with citations |
| `AASEF_DEMO_PASSWORD` | no | Also creates `engineer@aasef.local` and `viewer@aasef.local` with this password |
| `AASEF_VAR_DIR` | no | Writable folder for the database, imports and exports. Point it at a persistent volume in production |
| `AASEF_CORS` | no | Allowed origins if the frontend is served from another host |

### Maintenance assistant documents
Admins upload approved documents (.pdf, .md or .txt, up to 25 MB) on the Maintenance assistant screen. Some
open-access starting points from NREL (free of charge; check each file's terms):
- [Gearbox diagnostics from SCADA temperatures](https://docs.nlr.gov/docs/fy18osti/71166.pdf)
- [Condition monitoring and O&M](https://docs.nlr.gov/docs/fy13osti/58774.pdf)
- [Reliability database and O&M update](https://docs.nlr.gov/docs/fy16osti/66028.pdf)
- [Revised gearbox standard, including lubrication](https://docs.nlr.gov/docs/fy23osti/85224.pdf)

These are general references, not Vestas V52 manuals.

## Documentation
| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, alert pipeline, live streaming, data model, security, design decisions |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Roles, workflow, every screen, reading results, troubleshooting |
| [docs/API.md](docs/API.md) | Endpoints, roles, examples, [openapi.json](docs/openapi.json) |
| [docs/RESULTS.md](docs/RESULTS.md) | Model accuracy, fault-injection evaluation, gearbox case study |
| [docs/MARKET.md](docs/MARKET.md) | Value proposition, competitors, business model, roadmap |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Docker, HTTPS on a VM, other platforms, checklist |
| [Proposal/AASEF_Project_Proposal_v2.pdf](Proposal/AASEF_Project_Proposal_v2.pdf) | Academic project proposal: method, results, market readiness, Business Model Canvas |
| [Presentation/AASEF_Project_Presentation.pdf](Presentation/AASEF_Project_Presentation.pdf) | Project presentation, 15 slides ([PowerPoint](Presentation/AASEF_Project_Presentation.pptx)) |

## Project structure
```
backend/ml/      training pipeline: prepare_data, train, aasef_ml (models and evaluation), demo_data
backend/app/     FastAPI app: core (auth, DB), routes_*, streaming (live scoring), imports, exports, rag, store
backend/tests/   API, import/export, assistant and live-stream tests
frontend/src/    React app: pages/, ui.jsx, api.js, styles.css
data/            alerts.json, metrics.json (results); parquet files are generated
docs/            documentation and screenshots
deploy/          container entrypoint, Caddy (HTTPS)
scripts/         screenshot generator
```

**Stack:**
- **Backend:** FastAPI and SQLAlchemy (SQLite)
- **Models:** scikit-learn and pandas
- **Frontend:** React 18 and Recharts, built with Vite
- **Deployment:** Docker on Railway

## Limitations
- **No labelled failures in the data.** Detection rates come from fault injection, not confirmed field faults.
- **One turbine model.** The models are trained on a single Vestas V52 and need retraining for other turbines.
- **Models age.** After a component replacement, the model needs retraining.
- **Alerts are evidence, not diagnoses.** An engineer decides what a deviation means.
- **Single-process stream engine.** The live stream runs inside one server process, which matches the current single
  uvicorn worker.

Full list: [docs/MARKET.md](docs/MARKET.md#limitations-stated-plainly).

## Team
| Name | Role |
|---|---|
| Ahmed Reda Mohammed | Backend Engineer |
| Ahmed Adel Atta | AI Engineer |

## Data licence and citation
Byrne, R. and MacArtain, P. *Vestas V52 Wind Turbine, 10-minute SCADA Data, 2006-2020 - Dundalk Institute of Technology,
Ireland*. Mendeley Data, V2, 2022. https://doi.org/10.17632/tm988rs48k.2 (CC BY 4.0). Described in *Data in Brief* 48 (2023) 109227.
