"""Actions from the agent manager: replay a real disaster, inject a reading, red-team, what-if.

Everything here that changes the live system needs the operator token when one is set
(``ATLAS_OPERATOR_TOKEN``). Red team and what-if run in throwaway sandboxes and never touch live state.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from atlas.dashboard.dev import playground
from atlas.ingest.sensors import SensorReading
from atlas.manager import rbac
from atlas.manager.rbac import requires

router = APIRouter(prefix="/play")


class StartReplay(BaseModel):
    scenario: str
    speed: float = Field(default=1.0, gt=0)


class WhatIf(BaseModel):
    scenario: str
    variant: playground.Variant


@router.get("/scenarios", dependencies=requires(rbac.SCENARIO_READ))
async def scenarios():
    return [s.model_dump(mode="json") for s in playground.list_scenarios()]


@router.get("/scenarios/status", dependencies=requires(rbac.SCENARIO_READ))
async def replay_status(request: Request):
    return request.app.state.replay.status()


@router.post("/scenarios/start", dependencies=requires(rbac.SCENARIO_RUN))
async def replay_start(body: StartReplay, request: Request):
    live = getattr(request.app.state, "live", None)
    if live is not None and live.running():
        raise HTTPException(409, "live mode is running; stop it before starting a drill")
    try:
        return request.app.state.replay.start(body.scenario, body.speed)
    except KeyError as exc:
        raise HTTPException(404, f"unknown scenario {body.scenario!r}") from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(409 if isinstance(exc, RuntimeError) else 422, str(exc)) from exc


@router.post("/scenarios/stop", dependencies=requires(rbac.SCENARIO_RUN))
async def replay_stop(request: Request):
    return request.app.state.replay.stop()


class StartLive(BaseModel):
    interval_s: float | None = Field(default=None, ge=60, le=3600)


@router.get("/live", dependencies=requires(rbac.SCENARIO_READ))
async def live_status(request: Request):
    """Today's real gauge and rain for the demo area, and the river forecast when one is loaded."""
    return request.app.state.live.status()


@router.post("/live/start", dependencies=requires(rbac.SCENARIO_RUN))
async def live_start(request: Request, body: StartLive | None = None):
    if request.app.state.replay.status().get("state") == "running":
        raise HTTPException(409, "a drill is running; stop it before switching to live mode")
    try:
        return request.app.state.live.start(body.interval_s if body else None)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(409 if isinstance(exc, RuntimeError) else 422, str(exc)) from exc


@router.post("/live/refresh", dependencies=requires(rbac.SCENARIO_RUN))
async def live_refresh(request: Request):
    """Fetch now instead of waiting for the next poll."""
    return await request.app.state.live.poll_once()


@router.post("/live/stop", dependencies=requires(rbac.SCENARIO_RUN))
async def live_stop(request: Request):
    return request.app.state.live.stop()


@router.post("/inject", dependencies=requires(rbac.INJECT_CREATE), status_code=202)
async def inject(reading: SensorReading, request: Request):
    """A single reading through the normal ingest path (its timestamp is used as given)."""
    return {"accepted": await playground.inject_reading(request.app.state.runtime, reading)}


@router.post("/inject/now", dependencies=requires(rbac.INJECT_CREATE), status_code=202)
async def inject_now(
    request: Request,
    node_id: str,
    sensor_id: str,
    type: str,
    value: float,
    unit: str,
    area_id: str,
    lat: float = 6.6828,
    lon: float = 80.3992,
):
    reading = SensorReading(
        node_id=node_id,
        sensor_id=sensor_id,
        type=type,
        value=value,
        unit=unit,
        timestamp=datetime.now(timezone.utc),
        measurement_id=f"play-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        location={"lat": lat, "lon": lon, "area_id": area_id},
    )
    return {"accepted": await playground.inject_reading(request.app.state.runtime, reading)}


@router.post("/redteam", dependencies=requires(rbac.REDTEAM_RUN))
async def redteam():
    return await asyncio.to_thread(playground.run_redteam)


@router.post("/whatif", dependencies=requires(rbac.WHATIF_RUN))
async def whatif(body: WhatIf):
    try:
        scenario = playground.load_scenario(body.scenario)
    except KeyError as exc:
        raise HTTPException(404, f"unknown scenario {body.scenario!r}") from exc
    return await asyncio.to_thread(playground.whatif, scenario, body.variant)
