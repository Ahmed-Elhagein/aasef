# API reference

Base path `/api`. Interactive documentation: `/docs` (Swagger UI) and `/redoc` on any running instance.
The machine-readable specification is in [`openapi.json`](openapi.json) (regenerate with
`python -c "import json; from backend.app.main import app; json.dump(app.openapi(), open('docs/openapi.json','w'), indent=1)"`).

## Authentication

```bash
# 1. log in (form fields, OAuth2 password flow)
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -d "username=admin@aasef.local&password=$ADMIN_PASSWORD" | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
# 2. send the token
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/overview
```

Tokens last 12 hours. Errors use FastAPI's format: `{"detail": "message"}` or, for validation errors,
`{"detail": [{"loc": [...], "msg": "..."}]}`.

| Status | Meaning |
|---|---|
| 401 | Missing, invalid or expired token; wrong credentials |
| 403 | Role not allowed |
| 404 | Not found (also for other users' exports) |
| 409 | Conflict (email registered, export not ready, last admin) |
| 422 | Invalid input, with a message that can be shown to the user |

## Endpoints

Roles: **V** viewer, **E** engineer, **A** admin (each includes the ones before it). **-** no login.

### Auth and users
| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/auth/register` | - | `{email, name, password}` (8-72 chars). Creates a viewer. 409 if registered |
| POST | `/auth/login` | - | Form `username`, `password` → `{access_token, token_type, user}` |
| GET | `/auth/me` | V | Current user |
| GET | `/users` | E | All users |
| PATCH | `/users/{id}/role` | A | `{role: admin|engineer|viewer}`. 409 when demoting the last admin |

### Monitoring
| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/overview` | V | KPIs, alerts by severity/status/month, monthly capacity factor, model version and test error |
| GET | `/signals/catalog` | V | Signals with unit and whether a model exists |
| GET | `/signals` | V | `names` (comma separated), `start`, `end`, `points` (50-5000), `with_model` → downsampled series; with a model also `{name}.expected` and `{name}.z_smooth` |
| GET | `/alerts` | V | Filters `status`, `severity`, `channel`, `start`, `end`; `page`, `page_size` (≤200) |
| GET | `/alerts/{id}` | V | Alert with channel details, plain-language explanation, model drivers, context window, linked investigations |
| PATCH | `/alerts/{id}` | E | `{status: open|acknowledged|dismissed|investigating}` |
| GET | `/datasets` | V | Quality report of the main dataset |
| GET | `/models/metrics` | V | Model card: accuracy, thresholds, smoothing, importance, fault-injection results |

### Live monitoring (streaming)
| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/stream/start` | E | `{source: replay|import|ingest, start, end, dataset_id, interval_s (0.05-600 s per 10-minute record), save_alerts, replace}`. Replaces a running replay. While an `ingest` stream is running it returns 409 unless `replace` is true. `save_alerts` defaults to true for `ingest` only |
| POST | `/stream/stop` | E | Stop the stream |
| GET | `/stream/status` | V | State (`idle`, `warming_up`, `running`, `finished`, `stopped`, `failed`), configuration, readings scored, latest timestamp, thresholds |
| GET | `/stream/latest` | V | `limit` (≤432) most recent scored readings and the live alerts, for clients that poll |
| POST | `/stream/readings` | E | `{readings: [{timestamp, values: {WindSpeed, Power, GearOilTemp, ...}}]}` (≤5000, oldest first, kW / m/s / degC). Needs a running `ingest` stream (409 otherwise). Duplicate or older timestamps are skipped, and so are timestamps in the future (over 1 h ahead, or 15 h if the timestamp has no UTC offset); `skipped_future` counts those |
| GET | `/stream/events` | V | Server-Sent Events (`text/event-stream`, send the token in the `Authorization` header): `snapshot` on connect, `reading` per scored record (per channel: actual, expected, residual, z, z_smooth, threshold, status `ok|watch|alert|warming_up|not_scored`), `alert` (`event: new|updated|closed`), `status`. A `: ping` comment every 15 s |

```bash
curl -N -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/stream/events
```

### Investigations, runs, reports
| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/investigations` | E | `{title, alert_id?, priority}`; marks the alert investigating |
| GET | `/investigations` | V | `status`, `page`, `page_size` |
| GET | `/investigations/{id}` | V | With notes and linked alert explanation |
| PATCH | `/investigations/{id}` | E | Any of `status`, `priority`, `outcome`, `summary`, `owner_id`. Closing updates the alert |
| POST | `/investigations/{id}/notes` | E | `{text}` |
| GET | `/investigations/{id}/report.pdf` | V | PDF report |
| POST | `/runs` | E | `{start, end}` → per-signal events, rows scored, error, largest deviation |
| GET | `/runs`, `/runs/{id}` | V | Run history |

### Maintenance assistant
| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/assistant/query` | V | `{question, alert_id?}` → `mode` (`llm`, `extractive`, `no_documents`, `no_match`), `answer`, `sources[{doc, page, text, score}]` |
| GET | `/assistant/documents` | V | Indexed documents |
| POST | `/assistant/documents` | A | Multipart `file` (.pdf/.md/.txt, ≤25 MB) |
| DELETE | `/assistant/documents/{name}` | A | Remove a document |
| POST | `/assistant/reindex` | A | Rebuild the index from the documents folder |

### CSV imports
| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/imports/preview` | E | Multipart `file` (.csv/.tsv/.txt ≤100 MB) → `token`, delimiter, decimal, columns, profiles, sample, `suggested_mapping`, fields, unit options |
| POST | `/imports` | E | `{token, name, filename?, mapping{field: column}, units{power, wind, temp}, timestamp_format?, dayfirst, dry_run}`. Dry run returns `{quality, scoring}`; otherwise saves and returns the dataset |
| GET | `/imports` | V | Imported datasets |
| GET | `/imports/{id}` | V | Mapping, quality report, model results and events |
| GET | `/imports/{id}/series` | V | `name`, `start`, `end`, `points` → measured (and expected/deviation when modelled) |
| DELETE | `/imports/{id}` | E | Delete dataset and files |

Example:
```bash
P=$(curl -s -H "Authorization: Bearer $TOKEN" -F file=@export.csv http://localhost:8000/api/imports/preview)
TOK=$(echo "$P" | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" http://localhost:8000/api/imports -d '{
  "token": "'$TOK'", "name": "May export", "dry_run": true,
  "mapping": {"Timestamps": "Date/Time", "WindSpeed": "Wind Speed (m/s)", "Power": "Active Power [W]"},
  "units": {"power": "W"}, "timestamp_format": "%d/%m/%Y %H:%M"}'
```

### Exports
| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/exports` | V | `{kind, params}` → 202 with the queued job. Kinds: `alerts_csv` (`status`, `severity`, `channel`, `start`, `end`), `signals_csv` (`names[]`, `start`, `end`, `with_model`; ≤400 days), `investigation_pdf` (`investigation_id`), `import_csv` (`dataset_id`) |
| GET | `/exports` | V | Your jobs (admins: all). Expired jobs are removed |
| GET | `/exports/{id}` | V | Status: `queued`, `running`, `completed`, `failed` (with `error`) |
| GET | `/exports/{id}/download` | V | The file. 409 if not completed |
| DELETE | `/exports/{id}` | V | Delete job and file |

### Meta
| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/health` | - | `{"status": "ok"}` (used by the container health check) |
