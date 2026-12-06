# River-level forecast: Kalu Ganga at Ratnapura

A model that says how the river is likely to move over the next 1, 3, 6 and 12 hours, with a range.
It is shown in live mode next to the measured level. **It is advisory only.** It feeds no agent, and it
never raises or holds back an alarm: A1's rules on the measured level decide that. It is registered in
Model review as a `candidate` (`river_forecast`, version `river-forecast-20261206`).

| | |
|---|---|
| Code | `atlas/learning/river_forecast.py` (features, loading, live use), `training/rivers/forecast.py` (training) |
| Model file | `data/models/river_forecast.json.gz`, 1.7 MB, 12 LightGBM boosters (4 horizons x 3 quantiles) |
| Report | `data/model-review/river-forecast-test.json` (validation and test, every number below) |
| Dataset card | `atlas/datasets/cards/lk_irrigation.yaml`; split in `data/splits/lk-irrigation-ratnapura.json` |

## Data

- **River level:** the Irrigation Department gauge at Ratnapura, through the `nuuuwan/lk_irrigation`
  scrape (MIT). 9,022 readings, about hourly, 23 Nov 2025 05:38 to 6 Dec 2026 07:45 UTC. Cyclone Ditwah
  (peak 10.21 m on 28 Nov 2025) is in the training part.
- **Rain:** hourly precipitation for the station's coordinates from Open-Meteo's *historical forecast*
  archive. This is the same weather-model product live mode reads, so the model trains on the kind of
  rain it will see live. It is a model estimate, not a rain gauge.

**Data quality, not cleaned before training:** one reading of exactly 0.0 m (17 Dec 2025); 12 gaps over
3 hours (longest 22 h, 10 Mar 2026; a 7 h gap starts at the Ditwah peak, 16:33 UTC on 28 Nov 2025); 12
jumps of more than 1.5 m between consecutive readings, several of them one-reading spikes.

**Time zone.** The upstream files are *named* in Sri Lanka time (UTC+5:30), while each reading's
`time_ut` is true UTC. Training used `time_ut`, so it was not affected. The adapter used to read the file
names as UTC, which hid the newest 5.5 hours from live mode and shifted the Ditwah replay's gauge; both are
fixed (`atlas/datasets/lk_irrigation.py`, `docs/evaluation.md`).

## Method

- **Target:** the change in level from the latest reading to 1, 3, 6 and 12 hours later.
- **Model:** LightGBM quantile regression at 10%, 50% and 90%. The middle one is the estimate; the
  outer two make an 80% range. The three are sorted at prediction time so the range never crosses itself.
- **Features** (14, past information only, no future rain): the level; its rise over the last 1, 2, 3,
  6, 12 and 24 hours; rain summed over the last 1, 3, 6, 12, 24 and 48 hours; and the wettest hour in
  the last 24. A reading counts for an hour if it is within 45 minutes of it. A missing value stays
  missing (NaN) and LightGBM handles it; nothing is guessed. The same function builds features for
  training and live use.
- **Split by time:** first 70% of forecast times to train (23 Nov 2025 to 16 Aug 2026), next 15% to
  validate (to 11 Oct 2026), last 15% to test (11 Oct to 6 Dec 2026). A forecast whose target falls past
  the end of its own split is dropped, so no later data leaks backwards.
- **Settings fixed on validation:** learning rate 0.03, 15 leaves, at least 40 rows per leaf, seed 0.
  Early stopping on the median model chose the trees per horizon: 520 (1 h), 408 (3 h), 194 (6 h),
  82 (12 h).
- **Baseline:** persistence, "the level will stay where it is", which is what someone reading the gauge
  alone would assume.
- **The test split was scored once**, after the settings above were fixed.

## Results on the test months (11 Oct to 6 Dec 2026, levels 0.26 to 8.68 m)

| Horizon | Forecasts | MAE model | MAE persistence | RMSE model | RMSE persistence | 80% range held the truth |
|---|---|---|---|---|---|---|
| 1 h | 1,316 | **0.048 m** | 0.099 m | 0.157 m | 0.197 m | 67% |
| 3 h | 1,322 | **0.152 m** | 0.266 m | 0.322 m | 0.421 m | 65% |
| 6 h | 1,317 | **0.330 m** | 0.479 m | 0.602 m | 0.689 m | 67% |
| 12 h | 1,307 | **0.607 m** | 0.736 m | 0.940 m | 0.975 m | 67% |

When the river moved at least 0.5 m (the hours that matter), MAE at 6 h was 0.649 m against 0.963 m
for persistence (460 forecasts).

**Crossing the 5.2 m alert level from below**, counting a warning when the top of the range reached it:

| Within | Real crossings | Warned | Missed | False warnings |
|---|---|---|---|---|
| 1 h | 7 | 6 | 1 | 7 |
| 3 h | 20 | 16 | 4 | 22 |
| 6 h | 38 | 17 | 21 | 34 |
| 12 h | 56 | 15 | 41 | 77 |

Validation (16 Aug to 11 Oct 2026, peak 6.86 m) told the same story: 6 h MAE 0.195 m against 0.278 m,
80% range held 76%.

## What this does and does not show

- The model beats "no change" at every horizon, by about half at 1 and 3 hours and by about a third at
  6 hours. Beyond 6 hours most of the gain is gone.
- **The range is too narrow.** It was meant to hold the truth 80% of the time and held it about 67% on
  test. The console says this under the forecast rather than hiding it. It was not retuned on the test
  months, because that would make the test number meaningless.
- **It is not an alarm.** At 3 hours it caught 16 of 20 alert-level crossings with 22 false warnings; at
  6 hours it caught fewer than half. That is useful context for an officer, not a trigger.
- One station, about a year of data, one big flood (Ditwah) in training and none above 8.7 m in test. It
  has not been tested on a flood as large as Ditwah.
- Rain is a weather-model estimate at one point, not basin rainfall or a rain gauge. Upstream gauges
  (for example on the Kalu Ganga above Ratnapura) are not used yet.
- The gauge data are a scrape of the department's dashboard and were not cleaned.

## Live use

`atlas/ingest/live.py` reads the last 72 hours of the gauge and three days of rain every 10 minutes. It
calls the forecaster with the newest reading. The forecaster refuses to answer when:

- that reading is more than 3 hours old;
- or the model file or LightGBM is missing.

In either case the console says why instead of showing a number. Inputs it could not fill are listed in
`missing_inputs`.

## Reproduce

```
pip install -r requirements.txt
python -m training.rivers.forecast --out data/models/river_forecast.json.gz \
    --report data/model-review/river-forecast-test.json            # validation only
python -m training.rivers.forecast --out ... --report ... --score-test   # once, at the end
```

Training reads the gauge through the local cache (`--offline` to forbid network use) and fetches rain
from Open-Meteo. It runs on a CPU; no GPU is needed.
