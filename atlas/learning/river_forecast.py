"""River-level forecast for the Kalu Ganga at Ratnapura: features, the saved model, and live use.

Training is ``training/rivers/forecast.py``; results and limits are in ``docs/river-forecast.md``.

The model predicts how much the level will change 1, 3, 6 and 12 hours ahead, as three quantiles (10%, 50%
and 90%), from the gauge's own recent levels and the rain of the last two days. The features are built
here, so training and live use cannot drift apart.

What it is for: telling the officer how the river is likely to move in the next hours, with a range. It
never raises or holds back an alarm; A1's rules on the gauge still decide that. If the newest reading is
too old, or the model file is missing, it says so and returns no numbers.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parents[2] / "data" / "models" / "river_forecast.json.gz"
HORIZONS = (1, 3, 6, 12)
QUANTILES = (0.1, 0.5, 0.9)
LAGS = (1, 2, 3, 6, 12, 24)
RAIN_WINDOWS = (1, 3, 6, 12, 24, 48)
MATCH_TOLERANCE = timedelta(minutes=45)  # a reading counts for an hour if this close to it
MAX_INPUT_AGE = timedelta(hours=3)  # refuse to forecast from older gauge data
MIN_WIDTH = 0.02  # metres; the narrowest range the conformal widening scales from

FEATURES = (
    ["level"]
    + [f"rise_{h}h" for h in LAGS]
    + [f"rain_{h}h" for h in RAIN_WINDOWS]
    + ["rain_max_1h_24h"]
)

# The catchment above the gauge: the Peak Wilderness and Sri Pada, where the Kalu Ganga rises, and the
# tributaries joining above Ratnapura. Version 2 adds the mean rain over these points (lat, lon).
BASIN_POINTS = (
    (6.81, 80.50),  # Sri Pada, the headwaters
    (6.80, 80.40),  # upper Kuru Ganga
    (6.76, 80.46),  # Gilimale, Peak Wilderness edge
    (6.66, 80.50),  # Denawaka Ganga
)
BASIN_FEATURES = [f"basin_rain_{h}h" for h in RAIN_WINDOWS] + ["basin_rain_max_1h_24h"]


def _level_at(levels: list[tuple[datetime, float]], when: datetime) -> float | None:
    """The reading nearest ``when`` within MATCH_TOLERANCE, or None. ``levels`` is sorted."""
    best, gap = None, MATCH_TOLERANCE
    lo, hi = 0, len(levels)
    while lo < hi:  # binary search for the first reading at or after ``when``
        mid = (lo + hi) // 2
        if levels[mid][0] < when:
            lo = mid + 1
        else:
            hi = mid
    for i in (lo - 1, lo):
        if 0 <= i < len(levels):
            d = abs(levels[i][0] - when)
            if d <= gap:
                best, gap = levels[i][1], d
    return best


def build_features(
    levels: list[tuple[datetime, float]],
    rain: dict[datetime, float],
    at: datetime,
    *,
    basin_rain: dict[datetime, float] | None = None,
) -> dict[str, float] | None:
    """Features for a forecast issued at ``at`` (a reading time), or None without a level then.

    ``levels`` is (time, metres), sorted. ``rain`` maps the hour (UTC, on the hour) to mm in the hour
    ending then. Missing lags or rain hours are NaN, which LightGBM handles; it never sees a guess.
    """
    now_level = _level_at(levels, at)
    if now_level is None:
        return None
    out: dict[str, float] = {"level": now_level}
    for h in LAGS:
        then = _level_at(levels, at - timedelta(hours=h))
        out[f"rise_{h}h"] = now_level - then if then is not None else math.nan
    hour = at.replace(minute=0, second=0, microsecond=0)
    past = [rain.get(hour - timedelta(hours=i)) for i in range(48)]
    for w in RAIN_WINDOWS:
        window = past[:w]
        known = [x for x in window if x is not None]
        out[f"rain_{w}h"] = sum(known) if len(known) >= 0.8 * w else math.nan
    known24 = [x for x in past[:24] if x is not None]
    out["rain_max_1h_24h"] = max(known24) if known24 else math.nan
    if basin_rain is not None:  # the same sums over the catchment's mean rain
        basin = build_features([(at, now_level)], basin_rain, at)
        for key in [f"rain_{w}h" for w in RAIN_WINDOWS] + ["rain_max_1h_24h"]:
            out[f"basin_{key}"] = basin[key]
    return out


class RiverForecaster:
    """Loads the saved quantile models and turns live data into a forecast for the console."""

    def __init__(self, bundle: dict[str, Any]):
        import lightgbm as lgb

        self.meta = bundle["meta"]
        self.features = list(self.meta.get("features", FEATURES))
        self.needs_basin = any(f.startswith("basin_") for f in self.features)
        # Split-conformal widening per horizon (version 2): each end moves out by this fraction of the
        # model's own range, so an uncertain forecast widens more than a confident one.
        self.widen = {
            int(h): float(w) for h, w in self.meta.get("conformal_scaled_factor", {}).items()
        }
        self.models = {
            (int(h), float(q)): lgb.Booster(model_str=text)
            for key, text in bundle["models"].items()
            for h, q in [key.split("|")]
        }

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> RiverForecaster:
        return cls(json.loads(gzip.decompress(path.read_bytes()).decode("utf-8")))

    def predict(self, features: dict[str, float]) -> dict[int, tuple[float, float, float]]:
        row = [[features.get(name, math.nan) for name in self.features]]
        out = {}
        for h in HORIZONS:
            qs = sorted(float(self.models[(h, q)].predict(row)[0]) for q in QUANTILES)
            pad = self.widen.get(h, 0.0) * max(qs[2] - qs[0], MIN_WIDTH)
            out[h] = (qs[0] - pad, qs[1], qs[2] + pad)  # sorted, so the range never crosses itself
        return out

    def __call__(
        self,
        levels: list[tuple[datetime, float]],
        rain_hours: list[tuple[datetime, float]],
        now: datetime,
        thresholds: dict[str, float] | None = None,
        basin_rain_hours: list[tuple[datetime, float]] | None = None,
    ) -> dict[str, Any]:
        if not levels:
            return {"available": False, "reason": "no gauge readings to forecast from"}
        issued, level = levels[-1]
        if now - issued > MAX_INPUT_AGE:
            return {
                "available": False,
                "reason": f"the newest gauge reading is {int((now - issued).total_seconds() // 3600)} "
                "hours old, too old to forecast from",
            }
        rain = {
            t.replace(minute=0, second=0, microsecond=0): mm for t, mm in rain_hours if t <= now
        }
        basin = None
        if self.needs_basin:
            basin = {
                t.replace(minute=0, second=0, microsecond=0): mm
                for t, mm in (basin_rain_hours or [])
                if t <= now
            }
        features = build_features(levels, rain, issued, basin_rain=basin)
        if features is None:
            return {"available": False, "reason": "no gauge reading at the forecast time"}
        missing = [k for k, v in features.items() if isinstance(v, float) and math.isnan(v)]
        deltas = self.predict(features)
        thresholds = thresholds or self.meta.get("thresholds", {})
        horizons = [
            {
                "hours": h,
                "at": (issued + timedelta(hours=h)).isoformat(),
                "low_m": round(level + lo, 2),
                "mid_m": round(level + mid, 2),
                "high_m": round(level + hi, 2),
            }
            for h, (lo, mid, hi) in sorted(deltas.items())
        ]
        crossings = {}
        for name, value in sorted(thresholds.items(), key=lambda kv: kv[1]):
            likely = next((x["hours"] for x in horizons if x["mid_m"] >= value), None)
            possible = next((x["hours"] for x in horizons if x["high_m"] >= value), None)
            crossings[name] = {
                "level_m": value,
                "likely_within_h": likely,
                "possible_within_h": possible,
            }
        return {
            "available": True,
            "issued_at": issued.isoformat(),
            "level_m": level,
            "horizons": horizons,
            "crossings": crossings,
            "missing_inputs": missing,
            "model": {
                "version": self.meta.get("version"),
                "trained_on": self.meta.get("trained_on"),
                "test": self.meta.get("test_summary"),
            },
            "range_widening": {str(h): round(w, 3) for h, w in sorted(self.widen.items())} or None,
            "note": "A forecast from the model, not a measurement. It never raises or holds back an alarm.",
        }


def load_river_forecaster(path: Path = MODEL_PATH):
    """The forecaster, or None when the model file or LightGBM is missing (live data still works)."""
    if not path.exists():
        return None
    try:
        forecaster = RiverForecaster.load(path)
    except Exception:  # an unreadable file must not stop the app
        log.exception("could not load the river forecast model at %s", path)
        return None
    station_thresholds = forecaster.meta.get("thresholds", {})

    def run(levels, rain, now, basin_rain=None):
        return forecaster(levels, rain, now, station_thresholds, basin_rain_hours=basin_rain)

    run.needs_basin = forecaster.needs_basin  # live mode fetches catchment rain only when used
    return run
