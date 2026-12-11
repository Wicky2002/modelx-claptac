"""Improve the Ratnapura river forecast, then test it on days it has never seen.

    python -m training.rivers.improve --select                 # choose on validation only
    python -m training.rivers.improve --fit --out data/models/river_forecast.json.gz \
        --report data/model-review/river-forecast-v2.json --v1 river_forecast_v1.json.gz
        # fit, calibrate, score the fresh days once (v1: git show 6dbcfe6:data/models/river_forecast.json.gz)

What changes from ``training/rivers/forecast.py`` (version 1, test report in
``data/model-review/river-forecast-test.json``):

1. **Rain over the catchment, not one point.** Version 1 read rain at the gauge. The Kalu Ganga above
   Ratnapura drains the Peak Wilderness and Sri Pada, where most of its rain falls. Version 2 adds the mean
   of four points across that catchment (``BASIN_POINTS``) as extra features. Same product (Open-Meteo
   historical forecast archive) as live mode reads, so training and live see the same kind of rain.
2. **A range that holds what it claims.** Version 1's 80% range held the truth 67% of the time on test.
   Version 2 widens it by split-conformal calibration (conformalised quantile regression, Romano et al.
   2019): on data the model was not trained on, take the (1 - 0.2)(1 + 1/n) quantile of
   max(low - y, y - high) and add it to both ends.

How the data is used, so no number is looked at twice:

* The split boundaries of version 1 are kept: train to 16 Aug 2026, validation to 11 Oct, version 1's
  test to 6 Dec 07:45 UTC.
* **Choosing** (``--select``): every candidate is trained on train and compared on validation. The
  conformal step is checked by calibrating on the first half of validation and measuring coverage on the
  second half.
* **Fitting** (``--fit``): the chosen design is retrained on train + validation (trees per horizon fixed
  in selection). The conformal widening is computed on version 1's test months, which were scored once
  for version 1 and are used here only as calibration data, never reported as a test again.
* **Testing:** the gauge readings after 6 Dec 2026 07:45 UTC did not exist when either version was
  designed. Both versions and persistence are scored on them once.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np

from atlas.learning.river_forecast import (
    BASIN_FEATURES,
    BASIN_POINTS,
    FEATURES,
    HORIZONS,
    MIN_WIDTH,
    QUANTILES,
    RiverForecaster,
    _level_at,
    build_features,
)
from training.rivers.forecast import PARAMS, STATION, load_levels, load_rain

TRAIN_END = datetime(
    2026, 8, 16, tzinfo=timezone.utc
)  # version 1's boundaries (river-forecast-test.json)
VAL_END = datetime(2026, 10, 11, tzinfo=timezone.utc)
V1_TEST_END = datetime(2026, 12, 6, 7, 46, tzinfo=timezone.utc)  # the last reading version 1 saw
ALPHA = 0.2  # an 80% range


def basin_rain(start: datetime, end: datetime) -> dict[datetime, float]:
    """Mean hourly rain over BASIN_POINTS; an hour counts only if every point reported it."""
    per_point = [load_rain(lat, lon, start, end) for lat, lon in BASIN_POINTS]
    hours = set.intersection(*(set(p) for p in per_point))
    return {h: sum(p[h] for p in per_point) / len(per_point) for h in hours}


def build_rows(levels, rain, basin):
    rows = []
    for t, level in levels:
        f = build_features(levels, rain, t, basin_rain=basin)
        if f is None:
            continue
        targets = {}
        for h in HORIZONS:
            later = _level_at(levels, t + timedelta(hours=h))
            targets[h] = later - level if later is not None else math.nan
        rows.append((t, f, targets))
    return rows


def part(rows, start, end):
    """Rows issued in [start, end); targets past ``end`` are dropped so nothing leaks backwards."""
    out = []
    for t, f, tg in rows:
        if start <= t < end:
            out.append(
                (
                    t,
                    f,
                    {h: (v if t + timedelta(hours=h) < end else math.nan) for h, v in tg.items()},
                )
            )
    return out


def xy(rows, h, features):
    keep = [(f, tg[h]) for _, f, tg in rows if not math.isnan(tg[h])]
    x = np.array([[f.get(n, math.nan) for n in features] for f, _ in keep], dtype=float)
    return x, np.array([y for _, y in keep], dtype=float), np.array([f["level"] for f, _ in keep])


def fit(rows, features, rounds=None, val_rows=None):
    """Three quantile models per horizon. Trees per horizon from early stopping on ``val_rows``, or given."""
    models, chosen = {}, {}
    for h in HORIZONS:
        x, y, _ = xy(rows, h, features)
        n = (rounds or {}).get(h)
        if n is None:
            xv, yv, _ = xy(val_rows, h, features)
            median = lgb.train(
                {**PARAMS, "objective": "quantile", "alpha": 0.5},
                lgb.Dataset(x, y, feature_name=list(features)),
                num_boost_round=2000,
                valid_sets=[lgb.Dataset(xv, yv, feature_name=list(features))],
                callbacks=[lgb.early_stopping(100, verbose=False)],
            )
            n = max(50, median.best_iteration)
        chosen[h] = n
        for q in QUANTILES:
            models[(h, q)] = lgb.train(
                {**PARAMS, "objective": "quantile", "alpha": q},
                lgb.Dataset(x, y, feature_name=list(features)),
                num_boost_round=n,
            )
    return models, chosen


def predict(models, x, h):
    qs = np.sort(np.stack([models[(h, q)].predict(x) for q in QUANTILES]), axis=0)
    return qs[0], qs[1], qs[2]


def conformal(models, rows, features, scaled=False) -> dict[int, float]:
    """Split-conformal widening per horizon from rows the models were not trained on.

    Additive: metres added to both ends. Scaled: a fraction of the model's own range added to both ends,
    so a wide (uncertain) forecast widens more than a narrow one; suits errors that are tiny when the river
    is quiet and large when it moves.
    """
    out = {}
    for h in HORIZONS:
        x, y, _ = xy(rows, h, features)
        lo, _, hi = predict(models, x, h)
        scores = np.maximum(lo - y, y - hi)
        if scaled:
            scores = scores / np.maximum(hi - lo, MIN_WIDTH)
        n = len(scores)
        level = min(1.0, math.ceil((n + 1) * (1 - ALPHA)) / n)
        out[h] = float(np.quantile(scores, level, method="higher"))
    return out


def widen_range(lo, hi, h, widen, scaled):
    if not widen:
        return lo, hi
    if scaled:
        width = np.maximum(hi - lo, MIN_WIDTH)
        return lo - widen[h] * width, hi + widen[h] * width
    return lo - widen[h], hi + widen[h]


def score(models, rows, features, widen=None, thresholds=None, scaled=False):
    out = {}
    for h in HORIZONS:
        x, y, level = xy(rows, h, features)
        if not len(y):
            out[str(h)] = {"n": 0}
            continue
        lo, mid, hi = predict(models, x, h)
        lo, hi = widen_range(lo, hi, h, widen, scaled)
        res = {
            "n": int(len(y)),
            "mae_model_m": round(float(np.mean(np.abs(mid - y))), 3),
            "mae_persistence_m": round(float(np.mean(np.abs(y))), 3),
            "coverage_80": round(float(np.mean((y >= lo) & (y <= hi))), 3),
            "mean_range_width_m": round(float(np.mean(hi - lo)), 3),
        }
        big = np.abs(y) >= 0.5
        res["n_moves_0_5m"] = int(big.sum())
        if big.any():
            res["mae_model_on_moves_m"] = round(float(np.mean(np.abs(mid - y)[big])), 3)
            res["mae_persistence_on_moves_m"] = round(float(np.mean(np.abs(y)[big])), 3)
        if thresholds:
            alert = thresholds["alert"]
            crossed = (level < alert) & (level + y >= alert)
            warned = (level < alert) & (level + hi >= alert)
            res["alert_crossings"] = int(crossed.sum())
            res["alert_crossings_warned"] = int((crossed & warned).sum())
            res["alert_warnings_false"] = int((warned & ~crossed).sum())
        out[str(h)] = res
    return out


def load_data():
    levels, station = load_levels(offline=False)
    start, end = levels[0][0] - timedelta(days=3), levels[-1][0]
    rain = load_rain(station.lat, station.lon, start, end)
    basin = basin_rain(start, end)
    thresholds = {
        "alert": station.alert_m,
        "minor_flood": station.minor_flood_m,
        "major_flood": station.major_flood_m,
    }
    return levels, rain, basin, thresholds


def select(levels, rain, basin, thresholds) -> dict:
    rows = build_rows(levels, rain, basin)
    t0 = rows[0][0]
    train, val = part(rows, t0, TRAIN_END), part(rows, TRAIN_END, VAL_END)
    mid = TRAIN_END + (VAL_END - TRAIN_END) / 2
    cal, check = part(rows, TRAIN_END, mid), part(rows, mid, VAL_END)
    report = {}
    for name, features in (
        ("v1_station_rain", FEATURES),
        ("v2_station_and_basin_rain", FEATURES + BASIN_FEATURES),
    ):
        models, rounds = fit(train, features, val_rows=val)
        widen = conformal(models, cal, features)
        scaled = conformal(models, cal, features, scaled=True)
        report[name] = {
            "trees_per_horizon": {str(h): n for h, n in rounds.items()},
            "validation": score(models, val, features, thresholds=thresholds),
            "conformal_check": {
                "widen_m_from_first_half": {str(h): round(w, 3) for h, w in widen.items()},
                "second_half_raw": score(models, check, features),
                "second_half_widened": score(models, check, features, widen=widen),
                "scaled_factor_from_first_half": {str(h): round(w, 3) for h, w in scaled.items()},
                "second_half_scaled": score(models, check, features, widen=scaled, scaled=True),
            },
        }
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--select", action="store_true")
    p.add_argument("--fit", action="store_true")
    p.add_argument(
        "--basin", action="store_true", help="use the catchment rain features (chosen in --select)"
    )
    p.add_argument("--out", type=Path)
    p.add_argument("--report", type=Path)
    p.add_argument(
        "--v1", type=Path, help="version 1's model file, to score it on the same fresh days"
    )
    a = p.parse_args()

    levels, rain, basin, thresholds = load_data()
    if a.select:
        print(json.dumps(select(levels, rain, basin, thresholds), indent=2))
        return

    features = FEATURES + BASIN_FEATURES if a.basin else FEATURES
    rows = build_rows(levels, rain, basin)
    t0 = rows[0][0]
    fresh_end = levels[-1][0] + timedelta(seconds=1)
    train = part(rows, t0, VAL_END)  # train + validation
    calib = part(rows, VAL_END, V1_TEST_END)  # version 1's test months, now calibration only
    fresh = part(rows, V1_TEST_END, fresh_end)

    # Trees per horizon: early stopping as in selection (train -> validation), then refit on train + val.
    _, rounds = fit(part(rows, t0, TRAIN_END), features, val_rows=part(rows, TRAIN_END, VAL_END))
    models, _ = fit(train, features, rounds=rounds)
    # Scaled widening, chosen in selection; never allowed to narrow the model's own range.
    widen = {h: max(0.0, w) for h, w in conformal(models, calib, features, scaled=True).items()}

    # Version 1 on the same fresh days, as shipped (no widening).
    v1 = RiverForecaster.load(a.v1)
    fresh_v1 = score({k: v for k, v in v1.models.items()}, fresh, FEATURES, thresholds=thresholds)
    fresh_v2_raw = score(models, fresh, features, thresholds=thresholds)
    fresh_v2 = score(models, fresh, features, widen=widen, thresholds=thresholds, scaled=True)
    fresh_levels = [lv for t, lv in levels if t >= V1_TEST_END]

    version = "river-forecast-" + levels[-1][0].strftime("%Y%m%d")
    report = {
        "model": "river_forecast",
        "version": version,
        "station": STATION,
        "features": list(features),
        "basin_points": [list(pt) for pt in BASIN_POINTS],
        "trees_per_horizon": {str(h): n for h, n in rounds.items()},
        "trained_on": f"{t0:%d %b %Y} to {VAL_END:%d %b %Y}",
        "conformal_scaled_factor": {str(h): round(w, 3) for h, w in widen.items()},
        "conformal_calibrated_on": f"{VAL_END:%d %b %Y} to {V1_TEST_END:%d %b %Y} ({len(calib)} readings)",
        "fresh_test": {
            "from": V1_TEST_END.isoformat(),
            "to": levels[-1][0].isoformat(),
            "readings": len(fresh),
            "level_range_m": [min(fresh_levels), max(fresh_levels)] if fresh_levels else None,
            "v2": fresh_v2,
            "v2_without_widening": fresh_v2_raw,
            "v1_as_shipped": fresh_v1,
        },
    }
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    summary = {f"fresh_mae_{h}h_m": fresh_v2[str(h)].get("mae_model_m") for h in HORIZONS}
    summary.update(
        {
            f"fresh_mae_{h}h_persistence_m": fresh_v2[str(h)].get("mae_persistence_m")
            for h in HORIZONS
        }
    )
    summary["fresh_coverage_80_6h"] = fresh_v2["6"].get("coverage_80")
    bundle = {
        "meta": {
            "version": version,
            "station": STATION,
            "trained_on": report["trained_on"],
            "thresholds": thresholds,
            "features": list(features),
            "basin_points": report["basin_points"],
            "horizons": list(HORIZONS),
            "quantiles": list(QUANTILES),
            "conformal_scaled_factor": {str(h): w for h, w in widen.items()},
            "test_summary": summary,
        },
        "models": {
            f"{h}|{q}": models[(h, q)].model_to_string() for h in HORIZONS for q in QUANTILES
        },
    }
    a.out.write_bytes(gzip.compress(json.dumps(bundle).encode("utf-8"), 9, mtime=0))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
