# Results

All figures come from the DkIT Vestas V52 record (2006-2020) and are reproduced by `python -m backend.ml.train`
(`data/metrics.json`, `data/alerts.json`). Split: train 2006-2011, validation 2012-2013, test 2014-2015.

## 1. How well the models describe a healthy turbine (test years)

| Signal | Test error (MAE) | Test bias | Alert threshold | Smoothing | False alerts / month |
|---|---|---|---|---|---|
| Active power | 12.9 kW (1.5% of rated) | +6.0 kW | 2.75 sd | 72 h | 0.04 |
| Gearbox oil temperature | 1.05 degC | +0.15 degC | 4.0 sd | 6 h | 0.29 |
| Gearbox bearing temperature | 1.02 degC | -0.27 degC | 3.0 sd | 6 h | 0.25 |
| Generator winding temperature | 2.45 degC | +0.59 degC | 2.75 sd | 6 h | 0.08 |
| Generator bearing temperature | 4.93 degC | +1.33 degC | 1.75 sd | 24 h | 0.88 |

Validation and test errors are close (for example 1.13 vs 1.05 degC for gearbox oil), so the models generalise to
years they never saw. Most important inputs (permutation importance): air-density-corrected wind speed for power;
wind speed and the last hour of power for the gearbox temperatures; recent power and nacelle temperature for the generator.

## 2. Fault-injection evaluation (20 faults per type, test years)

Realistic faults were added to the 2014-2015 records and each detector was asked to find them.

| Injected fault | Healthy-turbine models: found / median delay | Isolation Forest | Fixed temperature limit |
|---|---|---|---|
| Gearbox oil drift +12 degC over 14 days | **100%** / 129 h | 30% / 241 h | 45% / 224 h |
| Generator winding drift +10 degC over 14 days | **85%** / 279 h | 15% / 197 h | 0% |
| Generator bearing step +8 degC for 7 days | **30%** / 29 h | 0% | 0% |
| Power derate -10% for 7 days | **55%** / 50 h | 5% / 19 h | cannot detect |

The healthy-turbine models detect more injected faults than both baselines for every fault type. False alerts on the
un-injected test years: 0.04-0.88 per month per signal for the healthy-turbine models (about 1.5 per month across all
five), 0.21 per month for the turbine-level Isolation Forest, none for the fixed limits, which in exchange miss most
faults. The weakest case is the generator bearing step, whose
model has the largest normal error (4.9 degC), so an 8 degC step is only about 1.6 typical errors.

## 3. Retrospective case study: the 2018-2019 gearbox changeout

The dataset publishers document a gearbox changeout between 4 October 2018 and 27 July 2019 (no positive power output
in that period). The reason for the changeout is not stated. Counting alerts whose primary signal is a gearbox
temperature, in 12-month windows starting each 4 October:

| Window | 2007 | 2008 | 2009 | 2010 | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | **2017 (last before changeout)** |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Gearbox alerts | 3 | 2 | 3 | 1 | 5 | 5 | 7 | 3 | 12 | 13 | **15** (9 high) |

Out-of-sample windows (2012-2014) average 5 gearbox alerts a year; the three windows before the changeout average 13.
The rate of gearbox alerts rose about three years before the documented changeout and stayed high until it.

What this shows and what it does not: it is consistent with a progressive change in gearbox thermal behaviour that the
models flagged well before the replacement. It does not prove the alerts predicted a failure: the reason for the
changeout is unknown, early windows overlap the training years (fewer alerts are expected there), and other causes
(ageing, control or sensor changes) can raise the same signals. Confirming it would need the maintenance log.

After the changeout (from August 2019) gearbox alerts rise again because the new gearbox behaves differently from the
one the models learned. This is expected and shows why models must be retrained after a major component replacement
(see the roadmap in [MARKET.md](MARKET.md)).

## 4. Alert volume over the whole record

224 turbine-level alerts from 2006 to March 2020 (about 1.3 per month). By year: 2006 15, 2007 19, 2008 6, 2009 3,
2010 3, 2011 9, 2012 19, 2013 14, 2014 8, 2015 21, 2016 35, 2017 22, 2018 15, 2019 23, 2020 (to March) 12.

## Reproduce

```bash
python -m backend.ml.prepare_data path/to/VestasV52_....xlsx
python -m backend.ml.train
python - <<'EOF'
import json, pandas as pd
a = pd.DataFrame(json.load(open("data/alerts.json"))); a["start"] = pd.to_datetime(a.start)
g = a[a.primary_channel.isin(["GearOilTemp", "GearBearTemp"])]
for y in range(2007, 2018):
    w = g[(g.start >= f"{y}-10-04") & (g.start < f"{y+1}-10-04")]
    print(y, len(w), (w.severity == "high").sum())
EOF
```
