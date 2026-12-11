# Market readiness

## The problem

Operations and maintenance is one of the largest costs of a wind turbine over its life, and a large share of it is
unplanned. EPRI puts global onshore wind O&M spend at around $15 billion a year, with unplanned failures and
unscheduled maintenance accounting for about half, driven mainly by major components such as gearboxes, generators,
bearings and blades ([EPRI](https://restservice.epri.com/publicdownload/000000003002019008/0/Product)).
For offshore wind, reducing unplanned downtime has been estimated to cut the cost of energy by roughly 10%
(Carroll et al. 2017, cited in [Donnelly et al., Wind Energy Science 2024](https://wes.copernicus.org/articles/9/1345/2024/wes-9-1345-2024.html)).

Every modern turbine already records 10-minute SCADA data. Most small and mid-size owners do not have the people or
the tools to turn that data into early warnings, and the enterprise platforms that do this are sold to large portfolios.

## Value proposition

**AASEF turns the SCADA data a turbine already produces into explained, reviewable early warnings and a documented
maintenance decision, without new sensors, an integration project or a data-science team.**

| For | Value |
|---|---|
| Asset owners (small portfolios, community and behind-the-meter wind, campuses) | Earlier warning of component drift; fewer surprise failures; a record of what was checked and decided |
| Maintenance engineers | Each alert shows measured vs expected, the operating context and what the model depends on, in plain words; investigation notes and PDF reports in the same place |
| Independent service providers | One tool for any OEM: import a CSV export, map columns, score it; no OEM data contract needed |
| Universities and training | Transparent, reproducible method on open data; teaches normal-behaviour monitoring end to end |

What makes it different:
1. **Explained evidence, not black-box scores**: every alert states what deviated, by how much, for how long and what
   the expectation depends on, and says plainly that it is not a confirmed fault.
2. **A false-alert budget by design**: thresholds are set so each signal raises about 0.5 false alerts per month on
   validation data, because noisy systems get ignored.
3. **Works from a CSV**: the import wizard maps any vendor's export (units, separators, date formats) onto the models.
4. **Document-grounded assistant**: answers only from the owner's approved manuals, cites document and page, and never
   authorises maintenance.
5. **Self-hostable in one container** with an open method and published evaluation ([RESULTS.md](RESULTS.md)).

## Competitor comparison

| | AASEF | Turbit | ONYX Insight | Clir Renewables | Power Factors (Greenbyte / Unity APM) |
|---|---|---|---|---|---|
| Focus | SCADA early warning and investigation record for small portfolios | AI monitoring of wind turbines, failure prediction, O&M assistant | Predictive maintenance and reliability; condition monitoring hardware and analytics | Portfolio performance, availability and financial reporting | Asset performance management for wind, solar and storage |
| Core method | Normal-behaviour models per signal, calibrated thresholds | Learns normal behaviour per site with neural networks and compares with live data | Physics-informed AI combined with SCADA and CMS data (Cortex platform) | AI on a standardised data model with benchmarks from 350+ GW | Monitoring, analytics and AI insights over centralised data |
| Data needed | 10-min SCADA (CSV import) | SCADA | SCADA and condition-monitoring (vibration, oil) | SCADA, events, contracts, budgets | SCADA and plant data |
| Explanations shown to engineers | Measured vs expected, deviation, model drivers, limitations | Alarms to technical management | Defect confirmation and work orders | Loss attribution and reports | Dashboards and AI insights |
| Maintenance assistant | Retrieval from approved documents with citations | Fine-tuned O&M assistant | - | MCP connector to Claude, Copilot and other assistants | - |
| Target customer | Single turbines to small portfolios, ISPs, universities | Owners and operators | Owners and operators | Owners, asset and investment managers | Owners, operators, asset managers |
| Deployment | Self-hosted container or hosted | SaaS | SaaS platform | SaaS | SaaS |
| Pricing | Open core, low per-turbine hosted tier (below) | Sold through demos; no public price list found | Sold through demos | Sold through demos | Sold through demos |

Sources: Turbit learns per-site normal behaviour with neural networks and alerts technical management on deviations
([renewable-energy-industry.com](https://www.renewable-energy-industry.com/countries/article-6275-ai-test-phase-completed-vsb-service-gmbh-relies-on-artificial-intelligence-for-wind-farm-monitoring));
Turbit product line includes monitoring, an O&M assistant and a data hub ([Turbit brochure](https://cdnc.heyzine.com/flip-book/pdf/086f93de9c7f267b7a0e242658520c9b40b16557.pdf));
ONYX Cortex launched at WindEnergy Hamburg 2026, combining physics-informed AI, SCADA and CMS data and maintenance workflows
([Ocean News](https://oceannews.com/news/energy/onyx-insight-launches-cortex-integrated-reliability-platform-for-wind-industry/));
Clir reports 350+ GW of wind, solar and storage on its platform and an MCP connector to corporate AI assistants
([clir.eco](https://www.clir.eco/wind));
Power Factors and Greenbyte combined in 2021 with more than 75 GW under management and launched Unity APM and AI Insights in 2024
([Power Factors](https://powerfactors.com/power-factors-greenbyte-combine-form-market-leader/),
[Power Factors news](https://www.powerfactors.com/news/power-factors-launches-next-generation-ai-powered-asset-performance-management-application-on-unity-platform)).
Competitor capabilities change quickly; check before presenting.

**Positioning**: the established platforms win on fleet scale, benchmark data and integrations. AASEF does not compete
there. It targets owners and service providers below that scale, who need trustworthy early warnings and an audit
trail from data they already have, at a price and setup effort that fits one to fifty turbines.

## Business and sustainability model

**Open core**
- Free, self-hosted core (this repository): monitoring, alerts, investigations, CSV import, exports.
- **Hosted plan**, priced per turbine per month: managed hosting, scheduled SCADA imports, model retraining after
  component replacements, backups and support.
- **Services**: onboarding a new turbine model (feature mapping, training, threshold calibration), document packs for
  the assistant, investigation reviews.
- **Education licence** for universities: hosted instance with the open DkIT dataset for teaching.

Pricing is a hypothesis to validate with customers: a per-turbine monthly fee low enough that avoiding one unplanned
major-component failure across a small portfolio covers several years of fees. The team should replace this with
interview evidence before launch.

**Cost to run**: one container (2 vCPU, 4-8 GB RAM) serves a site; training takes about two minutes per turbine on a
laptop-class CPU, so hosting cost per turbine is small.

**Sustainability**
- Environmental: fewer unplanned stops means more renewable energy delivered; planned repairs need fewer emergency
  crane and vessel mobilisations.
- Technical: open method, published evaluation, open data source (CC BY 4.0), reproducible Docker setup and CI.
- Financial: recurring hosted revenue per turbine plus services; low infrastructure cost per customer.

## Go-to-market steps
1. Pilot with two or three small owners or an independent service provider: import their SCADA history, review the
   alerts against their maintenance logs (this also gives real labelled events).
2. Publish the pilot results and the retrospective gearbox case study ([RESULTS.md](RESULTS.md)).
3. Offer the hosted plan to community-wind cooperatives and campuses; the university track builds awareness.

## Limitations (stated plainly)

1. **No labelled failures**: detection rates come from fault injection on held-out years, not from confirmed field
   failures. Field performance must be established with maintenance logs.
2. **One turbine model**: trained and evaluated on a single Vestas V52. Other turbines need retraining; imported data
   from a different turbine is scored by V52 models and should be treated as indicative only.
3. **Models age**: they describe the turbine as it was in 2006-2011. After the documented 2018-2019 gearbox changeout,
   alerts rise because the new gearbox behaves differently. Retraining after major replacements is not yet automated.
4. **Alerts are not diagnoses**: sensor changes, maintenance and control changes also cause deviations; an engineer must review.
5. **Generator bearing sensitivity is low**: an 8 degC step was found in 30% of injected cases, because that model's
   normal error is about 5 degC.
6. **Operating periods only**: standstill and curtailment are not scored.
7. **Single instance**: SQLite and in-process background jobs suit one site; multi-site scale needs PostgreSQL and a job queue.
8. **Assistant quality depends on documents**: the public documents suggested are general O&M references, not V52 manuals.
9. **Historical data, not live streaming**: data arrives by file import; a live SCADA connector is on the roadmap.

## Roadmap
- Automatic retraining when a component replacement is recorded; drift monitoring of model error.
- Live SCADA connectors (OPC UA, vendor APIs) and scheduled imports.
- Multi-turbine fleet view and per-turbine models; transfer learning for new sites.
- Feedback loop: investigation outcomes used to tune thresholds and to build a labelled dataset.
- Notifications (email, Teams/Slack) for new high-severity alerts.
