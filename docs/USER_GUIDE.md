# User guide

AASEF helps a maintenance team spot turbine behaviour that drifts away from what a healthy turbine would do, investigate
it and keep a record of the decision. The in-app page **How AASEF works** summarises this guide.

## Accounts and roles

| Role | Can do |
|---|---|
| Viewer | See every screen, ask the maintenance assistant, create and download exports |
| Engineer | Everything a viewer can, plus change alert status, run investigations and analyses, import CSV data |
| Admin | Everything an engineer can, plus manage users and roles and the assistant's approved documents |

Create an account on the sign-in page (**Create one**). New accounts are viewers; an admin raises the role on
**Users and roles**. Sessions last 12 hours.

## Typical workflow

```mermaid
flowchart LR
  O[Overview] --> A[Alerts list] --> D[Alert detail]
  D --> Q[Ask the maintenance assistant]
  D --> I[Start investigation] --> N[Notes and checks] --> C[Close with outcome] --> R[PDF report]
```

## Screens

### Overview
Open alerts by severity, capacity factor and operating share for the last 12 months of the record, alerts per month
and the high-severity alerts waiting for review. Click an alert to open it.

### Live monitoring
Each new 10-minute reading is scored by the healthy-turbine models the moment it arrives, and the screen updates
without reloading. One tile per modelled signal shows the measured value, the healthy expectation and how close the
smoothed deviation is to its alert threshold (**Normal**, **Watch** above 75% of the threshold, **Alert** once a live
alert is open). Click a tile to chart its last 6 h, 24 h or 3 days. **Live alerts** lists alerts as they open, grow and end.

Engineers and administrators control the stream:
- **Stored history (replay)** or **An imported dataset (replay)** play data back as if it were live, from the chosen
  date and at the chosen speed. Useful for demonstrations and to see when an alert would have been raised.
  Tick **Add alerts to the alert register** to keep the alerts for review and investigation.
- **An external system (live push)** waits for real readings sent to `POST /api/stream/readings` (see docs/API.md);
  its alerts always go to the alert register.

While an external system is sending readings, starting a replay asks for confirmation first, because it stops receiving them.

The models need recent history (up to 3 days) for their averages, so right after a push stream starts the tiles show
**Warming up** for the first hour. A replay loads that history before its start date automatically.

### Signal analysis
Pick up to four signals and a period. For modelled signals (power and four temperatures) the dashed line is what a
healthy turbine would show in the same conditions, and the red chart below is the deviation in standard deviations.
**Export CSV** sends the selected signals and period to Exports.

### Alerts
Filter by status, severity and signal. **Export CSV** exports the filtered list. On a phone the table becomes one card per alert.

### Alert detail
- The summary sentence states what was observed, in plain words, and that it is not a confirmed fault.
- The chart shows measured vs expected around the alert (three days either side) and the deviation.
- **Evidence**: measured and expected values at the peak, the operating context, and every signal that deviated.
- **What the healthy expectation depends on**: the model inputs that shape the expectation most, with their values.
- **Before you act**: limitations to keep in mind.
- Engineers can change the status or **Start investigation**; everyone can **Ask the maintenance assistant**.

### Investigations
List and detail. Set status (open, in review, closed), priority and outcome (unconfirmed, confirmed fault, false positive),
edit the summary and add notes. Closing as false positive dismisses the linked alert; any other closed outcome
acknowledges it. **Download PDF report** produces a record with the evidence, notes and disclaimer.

### Maintenance assistant
Ask a question, optionally with an alert ID for context. Answers come only from approved documents and list their
sources with document and page. With no documents it says so instead of guessing. Admins upload PDF, Markdown or text
files (up to 25 MB) on the same screen.

### Analysis history
Engineers run the models over any period; each run is kept with the model version and per-signal results.

### Datasets and quality
Record counts, gaps, duplicates, missing data per signal and known issues of the main dataset, and the list of
imported datasets.

### Import CSV (engineers)
1. **Choose file**: drop or pick a CSV/TSV/TXT (header row, up to 100 MB). Separators and decimal commas are detected.
2. **Map columns**: check the suggested column for each AASEF signal against the sample values. Timestamp, wind speed
   and active power are required. Set units (kW/W/MW, m/s, km/h, knots, mph, degC/degF/K) and, if dates are ambiguous,
   a timestamp format such as `%d/%m/%Y %H:%M` or the day-first switch. Problems are listed before you can continue.
3. **Review and import**: usable records, period, gaps, duplicates, out-of-range values per signal, and which models can
   run. Nothing is saved until **Import dataset**.

The imported dataset page shows each signal against the healthy expectation, the models that ran (or the inputs they
were missing), the column mapping and the deviation events. Events stay with the dataset and do not enter the main alert list.

### Exports
Every export you request, with its status (queued, running, completed, failed), size, row count and expiry (7 days).
The page refreshes itself while a job is in progress. Failed jobs explain why. Create alert or signal exports here too.

### Model performance
Accuracy of each healthy-turbine model, the smoothing and threshold chosen, the inputs each model relies on, and
fault-injection results compared with an Isolation Forest and fixed temperature limits.

### Users and roles (admins)
Change any user's role from the list.

## Reading results

| Term | Meaning |
|---|---|
| Expected when healthy | Model prediction of the signal for the same wind, power history and temperatures |
| Deviation (sd) | Smoothed difference between measured and expected, in standard deviations of normal model error |
| Threshold | Deviation level that starts an alert, set per signal to allow about 0.5 false alerts per month |
| Severity | High: peak at least 2x threshold or 72 h+. Medium: 1.4x threshold or 24 h+. Low: the rest |
| Capacity factor | Average power divided by rated power (850 kW) |
| Operating share | Share of time with wind above cut-in (4 m/s) and positive power |

## Phones and tablets
On narrow screens the menu moves behind the button at the top left, tables become cards and forms use the full width.
All features are available.

## Troubleshooting

| Message | What to do |
|---|---|
| Incorrect email or password | Check the address; ask an admin to confirm your account |
| Insufficient role | Your role cannot do this; ask an admin |
| Only N% of the timestamps could be read | Set the timestamp format in the import mapping step |
| ... only X% of the values are numbers | The mapped column is text or uses another format; pick another column |
| This upload has expired | Upload the CSV again (staged files are kept 24 hours) |
| No approved documents are indexed | An admin needs to upload maintenance documents |
