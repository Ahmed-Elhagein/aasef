# Final demo script (about 8 minutes)

## Before the demo
- [ ] Live URL open and signed in once in the last 30 minutes (VM started, `https://<host>/api/health` returns ok)
- [ ] Three tabs ready: admin, `engineer@aasef.local`, `viewer@aasef.local` (set `AASEF_DEMO_PASSWORD`)
- [ ] Assistant documents uploaded (e.g. NREL gearbox and O&M reports)
- [ ] A small vendor CSV on the desktop for the import step (any 2-4 weeks of 10-minute data; see below)
- [ ] Backup: the same version running locally with `docker compose up -d`, and a screen recording of this script
- [ ] Phone on the same Wi-Fi with the live URL open (for the responsive part)

Make the CSV once: Signal analysis → pick Wind speed, Active power, Gearbox oil temperature, Ambient temperature,
Nacelle temperature for two weeks → **Export CSV** → download from Exports. Rename a few headers to look like another
vendor's export if you want to show the mapping suggestions.

## Script

| Time | Who speaks | Screen | Say / do |
|---|---|---|---|
| 0:00 | Speaker 1 | Sign-in page | Problem: unplanned failures drive about half of wind O&M cost; turbines already log SCADA data but small owners lack tools to use it. AASEF turns that data into explained early warnings and a decision record. |
| 0:45 | Speaker 1 | Overview | Live URL, real DkIT Vestas V52 data 2006-2020. Open alerts, capacity factor, alerts per month. |
| 1:30 | Speaker 2 | How AASEF works | Three steps: learn healthy behaviour, compare every 10 minutes, raise evidence not verdicts. Thresholds sized for about 0.5 false alerts per month per signal. |
| 2:15 | Speaker 2 | Alerts → a gearbox alert from 2017-2018 | Filter signal = gearbox oil temperature. Open one. Read the summary sentence aloud; show measured vs expected and the deviation chart, the evidence and "what the expectation depends on". |
| 3:15 | Speaker 3 | Same alert | Ask the maintenance assistant; show the cited document and page. Start investigation, add a note, set outcome, download the PDF report. |
| 4:15 | Speaker 3 | Model performance | Accuracy on unseen years, fault-injection results vs Isolation Forest and fixed limits. |
| 5:00 | Speaker 4 | Results case study (docs/RESULTS.md or a slide) | Gearbox alerts rose from about 5 to 13 a year in the three years before the documented 2018-2019 gearbox changeout; say clearly what it does not prove. |
| 5:45 | Speaker 4 | Datasets → Import CSV | Upload the CSV, show the suggested mapping, units, the review step with the models that can run, import, show the detail page. |
| 6:45 | Speaker 5 | Exports | Export alerts CSV, watch it complete, download. |
| 7:00 | Speaker 5 | Viewer tab, then phone | Viewer cannot change alerts (buttons hidden, API returns 403). Show the phone layout and menu. |
| 7:30 | Speaker 1 | Slide | Competitors and positioning, business model, limitations, roadmap. Questions. |

## Likely questions
- **How do you know it works without labelled faults?** Fault injection on held-out years, comparison with two baselines,
  and the retrospective gearbox case study; field validation needs maintenance logs (pilot plan in MARKET.md).
- **Why not deep learning?** Gradient boosting is accurate on tabular SCADA, fast to retrain and explainable with
  permutation importance; the method is swappable.
- **What happens after the gearbox replacement?** Alerts rise because the new gearbox behaves differently; retraining
  after major replacements is on the roadmap.
- **Is the assistant making things up?** It answers only from uploaded documents, cites them, and returns nothing without documents.
- **How is it deployed?** One Docker image, compose with automatic HTTPS, reproducible from the README; CI runs tests and builds the image.

## If something fails
- Live URL down: switch to the local Docker instance (same data and accounts).
- Assistant has no API key: it shows the matching passages with citations (extractive mode); say so.
- Slow first page: the service may have been idle; reload once.
