"""Road reports from the field (atlas/ingest/field_reports.py).

POST /field/reports                 a field officer sends a photo, place and note   fieldreport:create
GET  /field/reports[?mine=1]        reports, newest first                           fieldreport:read
GET  /field/reports/{id}            one report                                      fieldreport:read
GET  /field/reports/{id}/photo      its photo (JPEG, metadata removed)              fieldreport:read
POST /field/reports/{id}/decide     confirm or reject, with the reviewer's name     fieldreport:verify
GET  /field/roads?lat=&lon=         roads near a point, for the phone to pick from  fieldreport:read
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from atlas.ingest.field_reports import FieldReports, FieldSubmission, Verdict
from atlas.manager import rbac
from atlas.manager.rbac import Principal
from atlas.tools import geo

router = APIRouter(prefix="/field", tags=["field reports"])


def reports(request: Request) -> FieldReports:
    store = getattr(request.app.state, "field_reports", None)
    if store is None:
        system = request.app.state.system
        store = request.app.state.field_reports = FieldReports(
            system.runtime,
            system.routing.road_graph,
            system.routing.evacuation.areas,
        )
    return store


@router.post("/reports", status_code=201)
async def submit(
    body: FieldSubmission,
    request: Request,
    principal: Principal = Depends(rbac.authz(rbac.FIELD_REPORT_CREATE)),
):
    store = reports(request)
    try:
        report = await asyncio.to_thread(store.submit, body, principal.name)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return report


@router.get("/reports")
async def list_reports(
    request: Request,
    mine: bool = False,
    principal: Principal = Depends(rbac.authz(rbac.FIELD_REPORT_READ)),
):
    return reports(request).list(reporter=principal.name if mine else None)


@router.get("/reports/{report_id}")
async def one(
    report_id: str, request: Request, _: Principal = Depends(rbac.authz(rbac.FIELD_REPORT_READ))
):
    report = reports(request).get(report_id)
    if report is None:
        raise HTTPException(404, "no such report")
    return report


@router.get("/reports/{report_id}/photo")
async def photo(
    report_id: str, request: Request, _: Principal = Depends(rbac.authz(rbac.FIELD_REPORT_READ))
):
    data = reports(request).photo(report_id)
    if data is None:
        raise HTTPException(404, "no photo")
    return Response(
        data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"}
    )


@router.post("/reports/{report_id}/decide")
async def decide(
    report_id: str,
    body: Verdict,
    request: Request,
    principal: Principal = Depends(rbac.authz(rbac.FIELD_REPORT_VERIFY)),
):
    store = reports(request)
    try:
        report, event = store.decide(report_id, body, principal.name)
    except KeyError as error:
        raise HTTPException(404, "no such report") from error
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    if event is not None:
        await request.app.state.runtime.bus.publish(event)
    return report


@router.get("/roads")
async def roads_near(
    lat: float,
    lon: float,
    request: Request,
    radius_m: float = 200,
    _: Principal = Depends(rbac.authz(rbac.FIELD_REPORT_READ)),
):
    rg = request.app.state.system.routing.road_graph
    seen, out = set(), []
    for u, v in rg.edges_within(lat, lon, min(radius_m, 500)):
        key = tuple(sorted((u, v)))
        if key in seen:
            continue
        seen.add(key)
        (a1, o1), (a2, o2) = rg.pos(u), rg.pos(v)
        name = rg.graph[u][v].get("name")
        if isinstance(name, list):
            name = name[0] if name else None
        out.append(
            {
                "id": geo.edge_id(u, v),
                "name": name,
                "distance_m": round(float(geo.haversine_m(lat, lon, (a1 + a2) / 2, (o1 + o2) / 2))),
                "from": [a1, o1],
                "to": [a2, o2],
            }
        )
    return sorted(out, key=lambda r: r["distance_m"])[:12]
