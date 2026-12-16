# AASEF Wind Intelligence

AI-assisted condition monitoring and maintenance decision support for wind turbines. AASEF learns how a healthy turbine
behaves from its own SCADA data, flags sustained deviations as explained alerts, and gives engineers one place to
investigate, consult approved maintenance documents and record the decision.

**Live demo:** https://YOUR-HOST (replace after deployment, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md))
· **Demo video:** _link_ · **Data:** DkIT Vestas V52, 10-minute SCADA 2006-2020 ([doi:10.17632/tm988rs48k.2](https://doi.org/10.17632/tm988rs48k.2), CC BY 4.0)

> Alerts are statistical deviations from a healthy-turbine model, to be reviewed by an engineer. They are not confirmed faults.

## Screenshots

| | |
|---|---|
| ![Overview](docs/screenshots/02-overview.png) Overview | ![Alert detail](docs/screenshots/04-alert-detail.png) Alert with explanation |
| ![Signal analysis](docs/screenshots/05-signal-analysis.png) Measured vs healthy expectation | ![Investigation](docs/screenshots/06-investigation.png) Investigation and PDF report |
| ![CSV import](docs/screenshots/08-import-csv.png) CSV import with column mapping | ![Model performance](docs/screenshots/10-model-performance.png) Model performance |
| ![How it works](docs/screenshots/11-how-it-works.png) In-app explanation | ![Phone](docs/screenshots/12-phone-alerts.png) Phone layout |

Regenerate them from a running instance: `python scripts/screenshots.py --password '<admin password>'`.

## What it does
- **Healthy-turbine models** for active power and four drivetrain temperatures; deviations become alerts with severity,
  plain-language explanation, operating context and the inputs the expectation depends on.
- **Live monitoring (streaming)**: each new 10-minute reading is scored as it arrives and pushed to the browser
  (Server-Sent Events); live alerts open, grow and close as the data comes in. Replay stored or imported data, or push
  real readings from a SCADA gateway to `POST /api/stream/readings`.
- **Investigations**: status, priority, outcome, notes, PDF report; closing an investigation updates its alert.
- **Maintenance assistant** that answers only from approved documents and cites document and page.
- **CSV import with column mapping** for data from any SCADA export (units, separators, date formats), scored with the trained models.
- **Exports** (alerts, signals, reports, imported data) produced in the background with a status screen.
- **Roles** (viewer, engineer, admin), responsive layouts for desktop, tablet and phone, in-app "How AASEF works".

## Results (DkIT data, test years 2014-2015)
- Model error: active power 12.9 kW (1.5% of rated), gearbox oil 1.05 degC, gearbox bearing 1.02 degC.
- Fault-injection testing: the models found 100% of gearbox oil drifts and 85% of generator winding drifts, against
  30% and 15% for an Isolation Forest and 45% and 0% for fixed temperature limits.
- Retrospective: gearbox alerts rose from about 5 to 13 a year in the three years before the documented 2018-2019
  gearbox changeout (correlation, not proof).

Details, method and limitations: [docs/RESULTS.md](docs/RESULTS.md).

## Quick start

### Docker (recommended)
```bash
cp .env.example .env                 # set AASEF_SECRET (32+ chars) and ADMIN_PASSWORD
cp path/to/VestasV52_10_min_raw_SCADA_DkIT_30_Jan2006-12_Mar2020.xlsx input/
docker compose up -d --build         # trains during the build (~2 min), then serves
```
Open http://localhost:8000 and sign in as `admin@aasef.local` with your `ADMIN_PASSWORD`.

### Without Docker
Requirements: Python 3.11+, Node.js 20+.
```bash
pip install -r requirements.txt
python -m backend.ml.prepare_data path/to/VestasV52_....xlsx     # or the .csv
python -m backend.ml.train                                       # ~2 min
export ADMIN_PASSWORD='choose-one' AASEF_SECRET='at-least-32-random-characters'   # Windows: set NAME=value
uvicorn backend.app.main:app --reload                           # API, docs at http://localhost:8000/docs
cd frontend && npm install && npm run dev                        # app at http://localhost:5173
```

### Tests
```bash
pytest backend/tests                                             # 10 tests, needs the trained artifacts
cd frontend && VITE_API_URL=http://127.0.0.1:8001 npm test       # against a fresh API on port 8001, admin password TestPass123!
```
No DkIT file at hand (CI, a new laptop)? `python -m backend.ml.demo_data` writes a stand-in file with the same columns
so the software runs; its outputs are not project results.

### Maintenance assistant documents
Admins upload approved documents (.pdf/.md/.txt, up to 25 MB) on the Maintenance assistant screen. Open-access
starting points (NREL, free of charge; check each file's terms): nrel.gov/docs/fy18osti/71166.pdf (gearbox diagnostics
from SCADA temperatures), fy13osti/58774.pdf (condition monitoring and O&M), fy16osti/66028.pdf (reliability database
and O&M update), fy23osti/85224.pdf (revised gearbox standard, incl. lubrication). These are general references, not
Vestas V52 manuals. Without documents the assistant answers nothing; without `ANTHROPIC_API_KEY` it returns the
matching passages with citations.

## Documentation
| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, alert pipeline, data model, security, design decisions (with diagrams) |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Roles, workflow, every screen, reading results, troubleshooting |
| [docs/API.md](docs/API.md) | Endpoints, roles, examples; [openapi.json](docs/openapi.json); live Swagger at `/docs` |
| [docs/RESULTS.md](docs/RESULTS.md) | Model accuracy, fault-injection evaluation, gearbox case study |
| [docs/MARKET.md](docs/MARKET.md) | Value proposition, competitors, business model, limitations, roadmap |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Docker, live URL with HTTPS on a VM, other platforms, checklist |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | Final demo plan, questions, fallback |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branches, commits, checks, code layout |

## Project structure
```
backend/ml/      training pipeline: prepare_data, train, aasef_ml (models and evaluation), demo_data
backend/app/     FastAPI app: core (auth, DB), routes_*, imports, exports, rag, store, streaming (live scoring)
backend/tests/   API, import/export, assistant and live-stream tests
frontend/src/    React app: pages/, ui.jsx, api.js, styles.css
data/            alerts.json, metrics.json (results); parquet files are generated
docs/            documentation and screenshots
deploy/          container entrypoint, Caddy (HTTPS)
scripts/         screenshot generator
```

## Method in one paragraph
One gradient-boosting model per signal learns healthy behaviour from 2006-2011 (wind, air density, turbulence, yaw,
recent power, ambient and nacelle temperature). Residuals are standardised with the median and MAD of validation
errors, smoothed (6-72 h, chosen on validation faults), and a deviation beyond a calibrated threshold for 3 hours or
more becomes an event; events within 24 hours merge into one alert. Thresholds allow about 0.5 false alerts per month
per signal on the 2012-2013 validation years. Generator-temperature models start in April 2011 because of a sensor
level shift; only operating periods are scored.

## Limitations
No labelled failures (evaluation by fault injection), one turbine model, models age after component replacements,
alerts are not diagnoses, file-based rather than live data. Full list: [docs/MARKET.md#limitations-stated-plainly](docs/MARKET.md#limitations-stated-plainly).

## Team
| Name | Role |
|---|---|
| _name_ | _role_ |

## Data licence and citation
Byrne, R. and MacArtain, P. *Vestas V52 Wind Turbine, 10-minute SCADA Data, 2006-2020 - Dundalk Institute of Technology,
Ireland*. Mendeley Data, V2, 2022. https://doi.org/10.17632/tm988rs48k.2 (CC BY 4.0). Described in *Data in Brief* 48 (2023) 109227.
