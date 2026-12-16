# Architecture

AASEF is a single deployable service: a FastAPI backend that also serves the built React frontend, an offline training
pipeline that produces the models and scored data, and a SQLite database for users and workflow state.

## System overview

```mermaid
flowchart LR
  subgraph Offline["Offline pipeline (python -m backend.ml.*)"]
    X[DkIT SCADA .xlsx / .csv] --> P[prepare_data] --> R[(scada.parquet)]
    R --> T[train]
    T --> M[(aasef_models.joblib)]
    T --> F[(features.parquet<br/>scored.parquet)]
    T --> J[(alerts.json<br/>metrics.json)]
  end
  subgraph Service["Service (uvicorn backend.app.main:app)"]
    API[FastAPI routers] --> S[store: cached data and models]
    API --> DB[(SQLite: users, alerts, investigations,<br/>notes, runs, imports, exports)]
    API --> RAG[rag: TF-IDF retrieval over approved documents]
    API --> IO[imports / exports]
    UI[React app<br/>frontend/dist] -. same origin .-> API
  end
  M --> S
  F --> S
  J -- seeds alerts on first start --> DB
  RAG -- optional --> LLM[Claude API]
  User((Engineer / viewer / admin)) --> UI
```

## Components

| Layer | Module | Responsibility |
|---|---|---|
| ML core | `backend/ml/aasef_ml.py` | Cleaning, feature engineering, normal-behaviour models (one gradient-boosting regressor per signal), robust z-scores, event grouping, threshold calibration, Isolation Forest and fixed-limit baselines, fault-injection evaluation, permutation importance |
| Training | `backend/ml/train.py` | Runs the full pipeline and writes artifacts, scored data, `alerts.json` and `metrics.json` |
| Data prep | `backend/ml/prepare_data.py` | Reads the DkIT `.xlsx`/`.csv`, checks columns, writes `data/scada.parquet` |
| Dev data | `backend/ml/demo_data.py` | Stand-in SCADA file for CI and machines without the DkIT file |
| Core | `backend/app/core.py` | Settings, SQLAlchemy models, password hashing (bcrypt), JWT tokens, role dependencies |
| Store | `backend/app/store.py` | Lazy, cached access to parquet data and models; downsampling for charts |
| Routers | `routes_data.py` | Auth, users, overview, signals, alerts (with plain-language explanation), dataset quality |
| | `routes_work.py` | Investigations, notes, PDF reports, analysis runs, model card, maintenance assistant |
| | `routes_io.py` | CSV imports (preview, mapping, dry run, commit) and background exports |
| Services | `imports.py` | Delimiter/decimal detection, mapping suggestions, unit conversion, validation, quality report, scoring |
| | `exports.py` | Background export jobs (CSV/PDF), retention, error handling |
| | `rag.py` | Approved-document index, retrieval, optional LLM answer with citations |
| | `streaming.py` + `routes_stream.py` | Live monitoring: scores one 10-minute record at a time over an 84 h rolling buffer with the same features, models, smoothing and event rule as training; fans results out to browsers over Server-Sent Events; sources are replay (history or imported dataset) or readings pushed over HTTP |
| Frontend | `frontend/src` | React 18 + React Router + Recharts. `api.js` (fetch wrapper with token), `auth.jsx` (session), `ui.jsx` (shared components), `pages/p1-p6.jsx` (screens) |
| Deployment | `Dockerfile`, `docker-compose.yml`, `deploy/entrypoint.sh` | Multi-stage image, build-time or first-start training, health check, volumes |

## How an alert is produced

```mermaid
flowchart TB
  A[10-minute record] --> B{Valid and operating?<br/>wind > 4 m/s, power > 0}
  B -- no --> X[not scored]
  B -- yes --> C[Model predicts expected value<br/>from wind, power history, temperatures]
  C --> D[residual = measured - expected]
  D --> E[robust z = residual - median / MAD<br/>median and MAD from validation years]
  E --> F[rolling mean over the signal's window<br/>6 h, 24 h or 72 h, chosen on validation]
  F --> G{beyond threshold for 3 h or more?}
  G -- yes --> H[channel event]
  H --> I[events within 24 h merged<br/>into one turbine alert]
  I --> J[severity from peak / threshold and duration]
```

Data splits: train 2006-2011, validation 2012-2013 (number of trees, smoothing window, thresholds), test 2014-2015
(reported accuracy and fault-injection results). Thresholds are the lowest value giving at most 12 events in the two
validation years. Generator-temperature models start in April 2011 because of a sensor level shift across a 2011 data gap.

## Request flow (example: open an alert)

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant D as SQLite
  participant S as store (cached parquet)
  B->>A: GET /api/alerts/ALR-0187 (Bearer token)
  A->>A: decode JWT, load user, check role
  A->>D: alert row
  A->>S: features at the peak, model drivers
  A-->>B: alert + explanation + context window
  B->>A: GET /api/signals?names=GearOilTemp&with_model=true&start..end
  A->>S: measured, expected, deviation (downsampled)
  A-->>B: series for the charts
```

## Data model

```mermaid
erDiagram
  USER ||--o{ INVESTIGATION : owns
  USER ||--o{ NOTE : writes
  USER ||--o{ RUN : starts
  USER ||--o{ EXPORT : requests
  USER ||--o{ IMPORTED_DATASET : imports
  ALERT ||--o{ INVESTIGATION : "is investigated by"
  INVESTIGATION ||--o{ NOTE : has
  USER { int id string email string role }
  ALERT { string id string start string end string primary_channel string severity string status json payload }
  INVESTIGATION { int id string title string status string priority string outcome text summary }
  NOTE { int id text text datetime created }
  RUN { int id json params json summary string model_version }
  IMPORTED_DATASET { string id string name json mapping json quality json scoring int rows }
  EXPORT { int id string kind json params string status string filename int size_bytes }
```

Large time series stay in parquet files (main record in `data/`, imported datasets in `$AASEF_VAR_DIR/imports/`);
the database holds only workflow state and summaries.

## Security

- Passwords hashed with bcrypt; JWT (HS256, 12 h) signed with `AASEF_SECRET`. In production the service refuses to
  start without a 32+ character secret.
- Three roles enforced on every endpoint: viewer (read, export), engineer (change alerts, investigations, runs, imports),
  admin (users, assistant documents). New sign-ups are viewers; the last admin cannot be demoted.
- Uploads: size limits (25 MB documents, 100 MB CSV), extension and content checks, file names sanitised, staging files
  expire after 24 h. Exports are visible only to their owner (and admins) and expire after 7 days.
- The static file handler resolves paths inside the frontend folder only (path traversal returns the app shell).
- Container runs as a non-root user with a health check.

## Design decisions

| Decision | Why |
|---|---|
| Normal-behaviour models instead of a fault classifier | No labelled failures exist for this turbine; NBM needs only healthy data and is the standard SCADA approach |
| Gradient boosting per signal | Strong on tabular data, fast to train on 600k rows, supports permutation importance for explanations |
| Robust z (median/MAD) and smoothing | Model error is not Gaussian; smoothing turns noisy residuals into sustained-deviation evidence |
| Thresholds calibrated to a false-alert budget | Maintenance teams ignore noisy systems; about 0.5 false alerts per month per signal was the design target |
| SQLite + parquet | Zero-administration deployment for a single site; parquet keeps 14 years of 10-minute data fast to slice |
| Retrieval-first assistant | Answers must be traceable to approved documents; without documents it answers nothing |
| One container | Simplest reproducible deployment; scale-out would move to PostgreSQL and a job queue |

## Live monitoring (streaming)

```mermaid
flowchart LR
  G[SCADA gateway<br/>POST /api/stream/readings] --> E
  H[(stored history /<br/>imported dataset)] -- replay --> E
  E[LiveEngine<br/>84 h buffer -> features -> 5 models<br/>-> z -> smoothed z -> event rule] --> Q{{per-client queues}}
  E -- save_alerts --> DB[(alerts table)]
  Q -- text/event-stream --> B1[Browser: Live monitoring]
  Q --> B2[Other subscribers]
```

- One engine per server process (the container runs a single uvicorn worker). A record is processed under a lock, so
  replayed and pushed readings are scored strictly in time order; duplicate or older timestamps are skipped.
- A replay first loads the 84 h before its start in one vectorised pass, so the first live reading already has its
  power averages and smoothing window. Record-by-record scores match `scored.parquet` to within 0.01 standard
  deviations and live alerts open at the same timestamps as the offline alerts (`backend/tests/test_stream.py`).
- Alerts follow the training rule: flags at most 12 h apart, at least 12 flags over 3 h; channel events within 24 h
  join one turbine-level alert (`LIVE-YYYYMMDDHHMM`). Updates are sent when a channel joins, the peak grows by a whole
  standard deviation, the severity changes, or every 6 h of duration.
- The browser reads the stream with `fetch` so the token stays in the `Authorization` header (EventSource cannot set
  headers and a token in the URL ends up in logs); it reconnects after 3 s and receives a fresh snapshot.
- Behind Caddy the stream route is proxied without compression and with immediate flushing (`deploy/Caddyfile`).

