"""Live mode feeds real gauge and rain readings through A1, says how old they are, and never invents one."""

import math
from datetime import datetime, timedelta, timezone

import pytest

from atlas.core.config import SentinelConfig, Settings
from atlas.datasets.http import DatasetError
from atlas.datasets.lk_irrigation import Station
from atlas.ingest.live import LiveFeed
from atlas.ingest.simulator import ReplayClock
from atlas.learning.river_forecast import MODEL_PATH, RiverForecaster, build_features
from atlas.runtime import Runtime
from tests.conftest import events

NOW = datetime(2026, 12, 6, 13, 0, tzinfo=timezone.utc)
STATION = Station(
    name="Rathnapura",
    river="Kalu Ganga",
    basin="Kalu Ganga",
    lat=6.69,
    lon=80.38,
    alert_m=5.2,
    minor_flood_m=7.5,
    major_flood_m=9.5,
)


class Gauge:
    def __init__(self, levels, fail=False):
        self.levels_, self.fail = levels, fail

    def stations(self, *, offline=False):
        if self.fail:
            raise DatasetError("network down")
        return {"Rathnapura": STATION}

    def levels(self, station, start, end, *, offline=False, listing_max_age_s=0):
        return [(t, v) for t, v in self.levels_ if start <= t <= end]


class Weather:
    def recent_rain(self, lat, lon, *, offline=False, max_age_s=0):
        return [(NOW - timedelta(hours=h), 2.0) for h in range(72, -24, -1)]


def hourly(last_age_h=0.5, hours=30, start=2.0, step=0.05):
    newest = NOW - timedelta(hours=last_age_h)
    return [
        (newest - timedelta(hours=hours - 1 - i), round(start + step * i, 2)) for i in range(hours)
    ]


@pytest.fixture
def live_runtime():
    clock = ReplayClock(NOW)
    sentinel = SentinelConfig(
        source_freshness_seconds={"sensor:lk-irrigation/": 7200, "sensor:open-meteo/": 7200}
    )
    runtime = Runtime(Settings(database_path=":memory:", sentinel=sentinel), clock=clock)
    yield runtime
    runtime.db.close()


async def test_fresh_readings_pass_a1_and_are_sent_once(live_runtime):
    from atlas.system import attach_all

    attach_all(live_runtime)
    await live_runtime.start()
    feed = LiveFeed(live_runtime, gauge=Gauge(hourly()), weather=Weather(), now=lambda: NOW)
    status = await feed.poll_once()
    assert status["gauge"]["level_m"] == 3.45 and status["gauge"]["stage"] == "normal"
    assert status["gauge"]["stale"] is False and status["gauge"]["age_minutes"] == 30
    assert status["rain"]["past_24h_mm"] == 48.0
    validated = events(live_runtime, "observation_validated")
    assert {e["payload"]["attribute"] for e in validated} == {"water_level", "rainfall"}
    sent = status["sent"]
    again = await feed.poll_once()
    assert again["sent"] == sent  # nothing new, nothing re-sent
    await live_runtime.close()


async def test_an_old_reading_is_marked_stale_and_rejected_by_a1(live_runtime):
    from atlas.system import attach_all

    attach_all(live_runtime)
    await live_runtime.start()
    feed = LiveFeed(
        live_runtime, gauge=Gauge(hourly(last_age_h=5)), weather=Weather(), now=lambda: NOW
    )
    status = await feed.poll_once()
    assert status["gauge"]["stale"] is True
    rejected = [e["payload"]["reason"] for e in events(live_runtime, "observation_rejected")]
    assert "stale_or_future" in rejected
    await live_runtime.close()


async def test_a_failed_source_keeps_its_last_value_and_says_so(live_runtime):
    feed = LiveFeed(live_runtime, gauge=Gauge(hourly()), weather=Weather(), now=lambda: NOW)
    await feed.poll_once()
    feed.gauge = Gauge([], fail=True)
    status = await feed.poll_once()
    assert status["gauge"]["ok"] is False and "network down" in status["gauge"]["error"]
    assert status["gauge"]["level_m"] == 3.45  # the last good reading, with its own time


async def test_the_live_gauge_has_its_own_node_so_a_replay_never_mixes_in(live_runtime):
    from atlas.dashboard.panel import sensor_panel
    from atlas.system import attach_all

    attach_all(live_runtime)
    await live_runtime.start()
    feed = LiveFeed(live_runtime, gauge=Gauge(hourly()), weather=Weather(), now=lambda: NOW)
    await feed.poll_once()
    gauges = [s["node_id"] for s in sensor_panel(live_runtime) if s["sensor_type"] == "water_level"]
    # a replay of the same gauge uses lk-irrigation/rathnapura (atlas/datasets/lk_irrigation.py)
    assert gauges == ["lk-irrigation/rathnapura-live"]
    await live_runtime.close()


def test_freshness_is_per_source():
    cfg = SentinelConfig(source_freshness_seconds={"sensor:lk-irrigation/": 7200})
    assert cfg.freshness_for("sensor:lk-irrigation/rathnapura") == 7200
    assert cfg.freshness_for("sensor:bench-river-01") == cfg.freshness_seconds


def test_features_never_guess_missing_history():
    levels = hourly(hours=3)
    f = build_features(levels, {}, levels[-1][0])
    assert f["level"] == levels[-1][1]
    assert math.isnan(f["rise_24h"]) and math.isnan(f["rain_6h"])
    assert build_features(levels, {}, levels[-1][0] + timedelta(hours=5)) is None


@pytest.mark.skipif(not MODEL_PATH.exists(), reason="the model file is not present")
def test_the_saved_model_gives_ordered_ranges_and_refuses_old_data():
    model = RiverForecaster.load()
    levels = hourly(hours=60)
    rain = Weather().recent_rain(0, 0)
    out = model(levels, rain, NOW)
    assert out["available"] and [h["hours"] for h in out["horizons"]] == [1, 3, 6, 12]
    assert all(h["low_m"] <= h["mid_m"] <= h["high_m"] for h in out["horizons"])
    assert set(out["crossings"]) == {"alert", "minor_flood", "major_flood"}
    old = model(hourly(last_age_h=5, hours=60), rain, NOW)
    assert old["available"] is False and "too old" in old["reason"]


def test_catchment_rain_features_are_the_same_sums_over_the_basin():
    levels = hourly(hours=60)
    at = levels[-1][0]
    hour = at.replace(minute=0, second=0, microsecond=0)
    basin = {hour - timedelta(hours=i): 1.0 for i in range(48)}
    f = build_features(levels, {}, at, basin_rain=basin)
    assert f["basin_rain_6h"] == 6.0 and f["basin_rain_48h"] == 48.0
    assert f["basin_rain_max_1h_24h"] == 1.0
    assert "basin_rain_6h" not in build_features(levels, {}, at)  # only when asked for


@pytest.mark.skipif(not MODEL_PATH.exists(), reason="the model file is not present")
def test_the_conformal_widening_only_ever_widens_the_range():
    model = RiverForecaster.load()
    levels, rain = hourly(hours=60), Weather().recent_rain(0, 0)
    features = build_features(levels, {t: mm for t, mm in rain if t <= NOW}, levels[-1][0])
    widened = model.predict(features)
    model.widen = {}
    raw = model.predict(features)
    for h in raw:
        assert widened[h][0] <= raw[h][0] and widened[h][2] >= raw[h][2]
        assert widened[h][1] == raw[h][1]  # the middle estimate is untouched
