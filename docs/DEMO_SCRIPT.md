# Final demo script (about 8 minutes, two speakers)

**Speakers**
- **Reda:** Ahmed Reda Mohammed, backend and deployment
- **Adel:** Ahmed Adel Atta, models and results

Live URL: https://aasef-production.up.railway.app

## Before the demo (the day before, then again 30 minutes before)
- [ ] `https://aasef-production.up.railway.app/api/health` returns `{"status":"ok"}`. Sign in once so the first page is warm.
- [ ] On Railway, the latest deployment is **Success**. Do not deploy on the day: every deploy restarts the server and
      stops the live stream.
- [ ] `AASEF_DEMO_PASSWORD` is set on Railway, so `engineer@aasef.local` and `viewer@aasef.local` exist.
- [ ] Three browser windows are ready, signed in as admin, engineer and viewer.
- [ ] Assistant documents are uploaded on the Maintenance assistant screen (e.g. the NREL gearbox and O&M reports
      listed in the README). They live on the data volume and survive deploys.
- [ ] A small vendor CSV is on the desktop for the import step (see below).
- [ ] **Live monitoring** is open in the admin window. Start from **2020-02-22**, speed **2 records a second**, but do not
      press Start yet.
- [ ] Phone with the live URL open, for the responsive part.
- [ ] Backup: the same version running locally (`docker compose up -d`), and a screen recording of this script.

Make the CSV once: Signal analysis → pick Wind speed, Active power, Gearbox oil temperature, Ambient temperature and
Nacelle temperature for two weeks → **Export CSV** → download it from Exports. Rename a few headers to look like
another vendor's export, so the mapping suggestions have something to do.

## Script

| Time | Who | Screen | Say / do | Criterion |
|---|---|---|---|---|
| 0:00 | Reda | Sign-in page | The problem: unplanned failures drive about half of wind O&M cost. Turbines already log SCADA data, but small owners lack the tools to use it. AASEF turns that data into explained early warnings and a decision record. | Market: value proposition |
| 0:40 | Reda | Overview | This is the live URL, running on real DkIT Vestas V52 data from 2006 to 2020. Show open alerts, capacity factor and alerts per month. | Deployment: live URL |
| 1:10 | Adel | How AASEF works | Three steps: learn healthy behaviour, compare every 10 minutes, raise evidence rather than verdicts. Thresholds are sized for about 0.5 false alerts per month per signal. | UI/UX: explanation of results |
| 1:50 | Adel | **Live monitoring** → press **Start** | Every reading is scored by the five models the moment it arrives. Point at a tile: measured, expected, and the deviation bar against the threshold. Within about a minute the gearbox oil tile turns **Watch**, then **Alert**, and `LIVE-202002230530` appears in Live alerts. | UI/UX: clear flow |
| 3:00 | Adel | Alerts → **ALR-0221** | It is the same alert, raised by the offline pipeline at the same timestamp. Read the summary sentence aloud. Show measured vs expected, the deviation chart, the evidence and "what the expectation depends on". | UI/UX: explanation of results |
| 3:45 | Reda | Same alert | Ask the maintenance assistant and show the cited document and page. Start an investigation, add a note, set the outcome, download the PDF report. | UI/UX: clear flow |
| 4:45 | Adel | Model performance | Accuracy on years the models never saw, and fault-injection results against Isolation Forest and fixed limits: 100% vs 30% vs 45% for gearbox oil drifts. | Results |
| 5:30 | Adel | Slide or docs/RESULTS.md | Gearbox alerts rose from about 5 to 13 a year in the three years before the documented 2018-2019 gearbox changeout. Say clearly that this is a correlation, not proof. | Market: limitations |
| 6:00 | Reda | Datasets → Import CSV | Upload the CSV. Show the suggested mapping and units, then upload a broken file (wrong column) and show the error message. Import, then show the detail page. | UI/UX: validation and errors |
| 6:45 | Reda | Viewer window, then phone | The viewer cannot change alerts: the buttons are hidden and the API returns 403. Show the phone layout and the menu. | UI/UX: responsiveness |
| 7:15 | Reda | GitHub repo | Show the README, the docs (architecture, user guide, API), CI passing, the Dockerfile and `requirements.txt`. | GitHub and docs, reproducibility |
| 7:40 | Both | Slide | Competitors and positioning, business model, limitations, roadmap. Questions. | Market readiness |

## Likely questions
- **How do you know it works without labelled faults?** Fault injection on held-out years, comparison with two
  baselines, and the retrospective gearbox case study. Field validation needs maintenance logs (the pilot plan is in MARKET.md).
- **Is the live stream real?** It scores each record with the same code path as real-time data. The replay feeds stored
  history one record at a time. A SCADA gateway can push real readings to `POST /api/stream/readings` (README, "Live
  monitoring API"). Live scores match the offline scores to within 0.01 standard deviations, and an automated test checks this.
- **Why not deep learning?** Gradient boosting is accurate on tabular SCADA data, fast to retrain and explainable with
  permutation importance. The method is swappable.
- **What happens after the gearbox replacement?** Alerts rise because the new gearbox behaves differently. Retraining
  after major replacements is on the roadmap.
- **Is the assistant making things up?** It answers only from uploaded documents, cites them, and returns nothing
  without documents.
- **How is it deployed?** One Docker image on Railway, with a persistent volume for the database and documents. It is
  reproducible from the README. CI runs the tests and builds the image on every push.

## If something fails
- **Live URL down:** switch to the local Docker instance, which has the same data.
- **Live stream stopped** (for example after a restart): press **Start** again. The replay loads its history in under a second.
- **Assistant has no API key:** it shows the matching passages with citations (extractive mode). Say so.
- **Slow first page:** reload once.
