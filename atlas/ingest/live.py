"""Live mode: today's real river gauge and rainfall, fed through A1 as they arrive.  (Owner: Dinuka)

Every ``interval_s`` the feed fetches

* the Irrigation Department gauge for the area (``atlas/datasets/lk_irrigation.py``), which the
  department publishes about hourly; and
* hourly rain for the area from the Open-Meteo forecast API (``atlas/datasets/open_meteo.py``). Past hours
  are the weather models' best estimate, not a rain gauge, and are labelled that way.

New readings go to the bus exactly like a sensor's, marked ``_live``, so A1 checks them with the same
rules. Hourly feeds would fail the tabletop freshness limit, so ``config/sentinel.yaml`` gives these two
sources a longer one (``source_freshness_seconds``).

Soil moisture is left out on purpose: the forecast API's soil layers are not the ERA5 layer the
Sentinel's soil threshold was set against, so a live soil value could raise a landslide alarm the rule was
never calibrated for.

Nothing here makes up data. When a source cannot be reached, the status says so and how old the last
good reading is; the console shows that instead of a number. A cached response is used when the network
is down, and its age is reported, so "the last reading we have is 9 hours old" is visible on the page.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from atlas.datasets.areas import AREAS
from atlas.datasets.http import DatasetError
from atlas.datasets.lk_irrigation import LkIrrigation, slug, to_sensor_cm
from atlas.datasets.open_meteo import OpenMeteo
from atlas.ingest.sensors import SensorReading, to_event

log = logging.getLogger(__name__)

DEFAULT_AREA = "ratnapura-demo-river"
HISTORY_HOURS = 72
GAUGE_STALE_AFTER_S = 2 * 3600  # the department publishes about hourly
RAIN_NODE = "open-meteo/forecast-api"
LIVE_SUFFIX = "-live"  # live gauge nodes: lk-irrigation/<station>-live

Forecaster = Callable[[list[tuple[datetime, float]], list[tuple[datetime, float]], datetime], dict]


def _iso(when: datetime | None) -> str | None:
    return when.isoformat() if when else None


class LiveFeed:
    """Polls the real feeds for one area and publishes new readings into the live runtime."""

    def __init__(
        self,
        runtime,
        *,
        area_id: str = DEFAULT_AREA,
        interval_s: float = 600,
        gauge: LkIrrigation | None = None,
        weather: OpenMeteo | None = None,
        forecaster: Forecaster | None = None,
        now: Callable[[], datetime] | None = None,
        offline: bool = False,
    ):
        if area_id not in AREAS or not AREAS[area_id].gauge_station:
            raise ValueError(f"area {area_id!r} has no registered gauge (atlas/datasets/areas.py)")
        self.runtime = runtime
        self.area = AREAS[area_id]
        self.interval_s = interval_s
        self.gauge = gauge or LkIrrigation()
        self.weather = weather or OpenMeteo()
        self.forecaster = forecaster
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.offline = offline
        self.task: asyncio.Task | None = None
        self.sent: set[str] = set()
        runtime.db.connection.execute(
            "CREATE TABLE IF NOT EXISTS console_live (id INTEGER PRIMARY KEY, body TEXT)"
        )
        row = runtime.db.connection.execute("SELECT body FROM console_live WHERE id=1").fetchone()
        self.state: dict[str, Any] = json.loads(row[0]) if row else {"state": "idle"}
        if self.state.get("state") == "running":
            self.state["state"] = "interrupted"
            self._save()

    # ----------------------------------------------------------------------------- control

    def running(self) -> bool:
        return bool(self.task and not self.task.done())

    def status(self) -> dict[str, Any]:
        state = dict(self.state)
        state["running"] = self.running()
        gauge = state.get("gauge") or {}
        if gauge.get("latest_at"):
            age = (self.now() - datetime.fromisoformat(gauge["latest_at"])).total_seconds()
            gauge = {**gauge, "age_minutes": round(age / 60), "stale": age > GAUGE_STALE_AFTER_S}
            state["gauge"] = gauge
        return state

    def start(self, interval_s: float | None = None) -> dict[str, Any]:
        if self.running():
            raise RuntimeError("live mode is already running")
        if interval_s is not None:
            if not 60 <= interval_s <= 3600:
                raise ValueError("interval must be between 60 and 3600 seconds")
            self.interval_s = interval_s
        self.state = {
            "state": "running",
            "area_id": self.area.area_id,
            "interval_s": self.interval_s,
            "started": _iso(self.now()),
            "polls": 0,
            "sent": 0,
        }
        self._save()
        self.task = asyncio.get_running_loop().create_task(self._run())
        return self.status()

    def stop(self) -> dict[str, Any]:
        if self.running():
            self.task.cancel()
        if self.state.get("state") == "running":
            self.state["state"] = "stopped"
            self._save()
        return self.status()

    def _save(self) -> None:
        self.runtime.db.connection.execute(
            "INSERT OR REPLACE INTO console_live VALUES (1,?)", (json.dumps(self.state),)
        )

    async def _run(self) -> None:
        try:
            while True:
                await self.poll_once()
                self.state["next_poll"] = _iso(self.now() + timedelta(seconds=self.interval_s))
                self._save()
                await asyncio.sleep(self.interval_s)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # report it; never take the API down
            log.exception("live feed failed")
            self.state.update(state="error", error=f"{type(exc).__name__}: {exc}")
            self._save()

    # ----------------------------------------------------------------------------- one poll

    async def poll_once(self) -> dict[str, Any]:
        now = self.now()
        collected = await asyncio.to_thread(self._collect, now)
        published = 0
        for reading, kind in collected.pop("readings"):
            if reading.measurement_id in self.sent:
                continue
            event = to_event(reading)
            event.payload["_live"] = {"source": reading.node_id, "kind": kind}
            await self.runtime.bus.publish(event)
            self.sent.add(reading.measurement_id)
            published += 1
        self.state.update(collected)
        self.state["last_poll"] = _iso(now)
        self.state["polls"] = self.state.get("polls", 0) + 1
        self.state["sent"] = self.state.get("sent", 0) + published
        self._save()
        return self.status()

    def _collect(self, now: datetime) -> dict[str, Any]:
        """Fetch both feeds (blocking; runs in a thread). Returns readings and the status fields."""
        area = self.area
        location = {"lat": area.lat, "lon": area.lon, "area_id": area.area_id}
        readings: list[tuple[SensorReading, str]] = []
        out: dict[str, Any] = {}

        # Gauge: the last HISTORY_HOURS for the chart and the forecast; only recent ones go to A1.
        history: list[tuple[datetime, float]] = []
        try:
            stations = self.gauge.stations(offline=self.offline)
            station = stations[area.gauge_station]
            history = self.gauge.levels(
                station,
                now - timedelta(hours=HISTORY_HOURS),
                now,
                offline=self.offline,
                listing_max_age_s=300,
            )
            out["station"] = {
                "name": station.name,
                "river": station.river,
                "alert_m": station.alert_m,
                "minor_flood_m": station.minor_flood_m,
                "major_flood_m": station.major_flood_m,
            }
            latest = history[-1] if history else None
            out["gauge"] = {
                "ok": True,
                "error": None,
                "source": "Irrigation Department, via nuuuwan/lk_irrigation",
                "latest_at": _iso(latest[0]) if latest else None,
                "level_m": latest[1] if latest else None,
                "stage": station.stage(latest[1]) if latest else None,
                "change_3h_m": _change(history, hours=3),
            }
            out["history"] = [{"t": _iso(t), "level_m": v} for t, v in history]
            for when, level in history[-3:]:
                readings.append(
                    (
                        SensorReading(
                            # its own node, so a replay of the same gauge (lk-irrigation/<station>)
                            # never mixes its readings into the live history
                            node_id=f"lk-irrigation/{slug(station.name)}{LIVE_SUFFIX}",
                            sensor_id="water-level",
                            type="water_level",
                            value=to_sensor_cm(level),
                            unit="cm",
                            timestamp=when,
                            measurement_id=f"lkirr-live-{slug(station.name)}-{int(when.timestamp())}",
                            location=location,
                        ),
                        "observation",
                    )
                )
        except (DatasetError, KeyError, OSError) as exc:
            previous = self.state.get("gauge") or {}
            out["gauge"] = {**previous, "ok": False, "error": str(exc)}

        # Rain: past hours go to A1 (labelled a model estimate), future hours are shown only.
        rain: list[tuple[datetime, float]] = []
        try:
            hours = self.weather.recent_rain(area.lat, area.lon, offline=self.offline)
            rain = [(t, mm) for t, mm in hours if mm is not None]
            past = [(t, mm) for t, mm in rain if t <= now]
            future = [(t, mm) for t, mm in rain if t > now]
            out["rain"] = {
                "ok": True,
                "error": None,
                "source": "Open-Meteo forecast API (model estimate, not a rain gauge)",
                "latest_at": _iso(past[-1][0]) if past else None,
                "last_hour_mm": past[-1][1] if past else None,
                "past_24h_mm": round(sum(mm for t, mm in past if t > now - timedelta(hours=24)), 1),
                "next_24h_mm": round(
                    sum(mm for t, mm in future if t <= now + timedelta(hours=24)), 1
                ),
            }
            out["rain_hours"] = [
                {"t": _iso(t), "mm": mm, "forecast": t > now}
                for t, mm in rain
                if now - timedelta(hours=24) < t <= now + timedelta(hours=24)
            ]
            for when, mm in past[-2:]:
                readings.append(
                    (
                        SensorReading(
                            node_id=RAIN_NODE,
                            sensor_id="rain",
                            type="rainfall",
                            value=max(0.0, mm),
                            unit="mm",
                            timestamp=when,
                            measurement_id=f"om-live-rain-{area.area_id}-{int(when.timestamp())}",
                            location=location,
                        ),
                        "model estimate",
                    )
                )
        except (DatasetError, OSError) as exc:
            previous = self.state.get("rain") or {}
            out["rain"] = {**previous, "ok": False, "error": str(exc)}

        out["forecast"] = self._forecast(history, rain, now)
        out["readings"] = readings
        return out

    def _forecast(self, history, rain, now) -> dict[str, Any] | None:
        if self.forecaster is None:
            return {"available": False, "reason": "no forecast model is loaded"}
        try:
            return self.forecaster(history, rain, now)
        except Exception as exc:  # a broken model must not stop live data
            log.exception("river forecast failed")
            return {"available": False, "reason": f"the forecast failed: {type(exc).__name__}"}


def _change(history: list[tuple[datetime, float]], *, hours: int) -> float | None:
    """Level now minus the level about ``hours`` ago, or None without a reading near then."""
    if not history:
        return None
    latest_t, latest_v = history[-1]
    target = latest_t - timedelta(hours=hours)
    earlier = [(abs((t - target).total_seconds()), v) for t, v in history if t <= latest_t]
    gap, value = min(earlier)
    return round(latest_v - value, 2) if gap <= 1800 else None
