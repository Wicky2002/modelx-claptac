"""Train and score the Kalu Ganga (Ratnapura) river-level forecast.

    python -m training.rivers.forecast --out data/models/river_forecast.json.gz \
        --report data/model-review/river-forecast-test.json

Data:
* the Irrigation Department gauge at Ratnapura, through ``atlas/datasets/lk_irrigation.py`` (about hourly,
  from 23 November 2025, so Cyclone Ditwah is in it);
* hourly rain from Open-Meteo's historical *forecast* archive, which is the same weather-model product live
  mode reads (``OpenMeteo.recent_rain``), so the model is trained on the kind of rain it will see live.

Method: LightGBM predicts the change in level 1, 3, 6 and 12 hours ahead as three quantiles (10%, 50%,
90%). Features (``atlas/learning/river_forecast.py``) are the level, its rise over the last 1 to 24 hours,
and rain sums over the last 1 to 48 hours. Only past information is used: no future rain.

Split by time: the first 70% of forecast times for training, the next 15% for validation (early stopping),
the last 15% for test, scored once. A forecast whose target lies past the end of its split is dropped,
so nothing from a later split leaks into an earlier one. The baseline is persistence: "the level will
stay where it is", which is what an officer reading the gauge alone would assume.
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

from atlas.datasets.http import fetch_json
from atlas.datasets.lk_irrigation import LkIrrigation
from atlas.learning.river_forecast import FEATURES, HORIZONS, QUANTILES, _level_at, build_features

HISTORICAL_FORECAST = "https://historical-forecast-api.open-meteo.com/v1/forecast"
STATION = "Rathnapura"
START = datetime(2025, 11, 1, tzinfo=timezone.utc)
PARAMS = dict(
    learning_rate=0.03,
    num_leaves=15,
    min_data_in_leaf=40,
    feature_fraction=0.9,
    bagging_fraction=0.8,
    bagging_freq=1,
    lambda_l2=1.0,
    verbose=-1,
    seed=0,
)


def load_levels(offline: bool) -> tuple[list[tuple[datetime, float]], object]:
    src = LkIrrigation()
    station = src.stations(offline=offline)[STATION]
    end = datetime.now(timezone.utc)
    return src.levels(station, START, end, offline=offline), station


def load_rain(lat: float, lon: float, start: datetime, end: datetime) -> dict[datetime, float]:
    data = fetch_json(
        HISTORICAL_FORECAST,
        params={
            "latitude": lat,
            "longitude": lon,
            "timezone": "UTC",
            "hourly": "precipitation",
            "start_date": start.strftime("%Y-%m-%d"),
            "end_date": end.strftime("%Y-%m-%d"),
        },
        max_age_s=None,
    )
    out = {}
    for t, mm in zip(data["hourly"]["time"], data["hourly"]["precipitation"]):
        if mm is not None:
            out[datetime.fromisoformat(t).replace(tzinfo=timezone.utc)] = float(mm)
    return out


def build_rows(levels, rain):
    """One row per gauge reading: features and the change at each horizon (NaN if unknown)."""
    rows = []
    for t, level in levels:
        f = build_features(levels, rain, t)
        if f is None:
            continue
        targets = {}
        for h in HORIZONS:
            later = _level_at(levels, t + timedelta(hours=h))
            targets[h] = later - level if later is not None else math.nan
        rows.append((t, f, targets))
    return rows


def split_rows(rows):
    n = len(rows)
    cut1, cut2 = int(n * 0.70), int(n * 0.85)
    parts = {"train": rows[:cut1], "val": rows[cut1:cut2], "test": rows[cut2:]}
    bounds = {k: (v[0][0], v[-1][0]) for k, v in parts.items()}
    # Drop targets that land in a later split.
    for name, part in parts.items():
        end = bounds[name][1]
        for t, _, targets in part:
            for h in HORIZONS:
                if t + timedelta(hours=h) > end:
                    targets[h] = math.nan
    return parts, bounds


def matrix(part, h):
    keep = [(f, tg[h]) for _, f, tg in part if not math.isnan(tg[h])]
    x = np.array([[f[name] for name in FEATURES] for f, _ in keep], dtype=float)
    y = np.array([y for _, y in keep], dtype=float)
    return x, y


def evaluate(models, part, levels_now, thresholds):
    """Test metrics for each horizon, against persistence."""
    out = {}
    for h in HORIZONS:
        keep = [(t, f, tg[h]) for t, f, tg in part if not math.isnan(tg[h])]
        x = np.array([[f[name] for name in FEATURES] for _, f, _ in keep], dtype=float)
        y = np.array([y for _, _, y in keep])
        preds = {q: models[(h, q)].predict(x) for q in QUANTILES}
        lo, mid, hi = (
            np.minimum.reduce([preds[q] for q in QUANTILES]),
            preds[0.5],
            np.maximum.reduce([preds[q] for q in QUANTILES]),
        )
        level = np.array([f["level"] for _, f, _ in keep])
        big = np.abs(y) >= 0.5  # hours when the river moved at least half a metre
        rising = y >= 0.5
        res = {
            "n": int(len(y)),
            "mae_model_m": round(float(np.mean(np.abs(mid - y))), 3),
            "mae_persistence_m": round(float(np.mean(np.abs(y))), 3),
            "rmse_model_m": round(float(np.sqrt(np.mean((mid - y) ** 2))), 3),
            "rmse_persistence_m": round(float(np.sqrt(np.mean(y**2))), 3),
            "coverage_80": round(float(np.mean((y >= lo) & (y <= hi))), 3),
            "n_moves_0_5m": int(big.sum()),
            "mae_model_on_moves_m": round(float(np.mean(np.abs(mid - y)[big])), 3)
            if big.any()
            else None,
            "mae_persistence_on_moves_m": round(float(np.mean(np.abs(y)[big])), 3)
            if big.any()
            else None,
            "n_rises_0_5m": int(rising.sum()),
            "rises_flagged_by_high_end": int(((level + hi) >= (level + 0.5))[rising].sum())
            if rising.any()
            else 0,
        }
        # Crossing the alert level from below within h hours.
        alert = thresholds["alert"]
        crossed = (level < alert) & (level + y >= alert)
        warned = (level < alert) & (level + hi >= alert)
        res["alert_crossings"] = int(crossed.sum())
        res["alert_crossings_warned"] = int((crossed & warned).sum())
        res["alert_warnings_false"] = int((warned & ~crossed).sum())
        out[str(h)] = res
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--offline", action="store_true", help="use only cached gauge data")
    parser.add_argument(
        "--score-test", action="store_true", help="score the test split (do this once)"
    )
    args = parser.parse_args()

    levels, station = load_levels(args.offline)
    rain = load_rain(station.lat, station.lon, levels[0][0] - timedelta(days=3), levels[-1][0])
    rows = build_rows(levels, rain)
    parts, bounds = split_rows(rows)
    thresholds = {
        "alert": station.alert_m,
        "minor_flood": station.minor_flood_m,
        "major_flood": station.major_flood_m,
    }

    models, rounds = {}, {}
    for h in HORIZONS:
        xt, yt = matrix(parts["train"], h)
        xv, yv = matrix(parts["val"], h)
        # Early stopping on the median model decides the number of trees for all three quantiles.
        median = lgb.train(
            {**PARAMS, "objective": "quantile", "alpha": 0.5},
            lgb.Dataset(xt, yt, feature_name=list(FEATURES)),
            num_boost_round=2000,
            valid_sets=[lgb.Dataset(xv, yv, feature_name=list(FEATURES))],
            callbacks=[lgb.early_stopping(100, verbose=False)],
        )
        rounds[h] = max(50, median.best_iteration)
        for q in QUANTILES:
            models[(h, q)] = lgb.train(
                {**PARAMS, "objective": "quantile", "alpha": q},
                lgb.Dataset(xt, yt, feature_name=list(FEATURES)),
                num_boost_round=rounds[h],
            )

    val = evaluate(models, parts["val"], None, thresholds)
    if not args.score_test:
        print(
            json.dumps(
                {"splits": {k: len(v) for k, v in parts.items()}, "validation": val}, indent=2
            )
        )
        return
    test = evaluate(
        models, parts["test"], None, thresholds
    )  # scored once, after settings were fixed

    def span(name):
        a, b = bounds[name]
        part_levels = [f["level"] for _, f, _ in parts[name]]
        return {
            "from": a.isoformat(),
            "to": b.isoformat(),
            "rows": len(parts[name]),
            "max_level_m": round(max(part_levels), 2),
            "min_level_m": round(min(part_levels), 2),
        }

    report = {
        "model": "river_forecast",
        "station": STATION,
        "thresholds_m": thresholds,
        "features": list(FEATURES),
        "horizons_h": list(HORIZONS),
        "quantiles": list(QUANTILES),
        "params": PARAMS,
        "trees_per_horizon": {str(h): rounds[h] for h in HORIZONS},
        "splits": {k: span(k) for k in parts},
        "rain_source": "Open-Meteo historical forecast API, hourly precipitation (best-match models)",
        "gauge_source": "Irrigation Department via nuuuwan/lk_irrigation",
        "validation": val,
        "test": test,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    summary = {f"test_mae_{h}h_model_m": test[str(h)]["mae_model_m"] for h in HORIZONS}
    summary.update(
        {f"test_mae_{h}h_persistence_m": test[str(h)]["mae_persistence_m"] for h in HORIZONS}
    )
    summary["test_coverage_80_6h"] = test["6"]["coverage_80"]
    bundle = {
        "meta": {
            "version": "river-forecast-" + levels[-1][0].strftime("%Y%m%d"),
            "station": STATION,
            "trained_on": f"{bounds['train'][0]:%d %b %Y} to {bounds['train'][1]:%d %b %Y}",
            "thresholds": thresholds,
            "features": list(FEATURES),
            "horizons": list(HORIZONS),
            "quantiles": list(QUANTILES),
            "test_summary": summary,
        },
        "models": {
            f"{h}|{q}": models[(h, q)].model_to_string() for h in HORIZONS for q in QUANTILES
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(gzip.compress(json.dumps(bundle).encode("utf-8"), 9, mtime=0))
    print(json.dumps({"splits": report["splits"], "test": test}, indent=2))


if __name__ == "__main__":
    main()
