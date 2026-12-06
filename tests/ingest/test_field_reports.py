"""A field officer's road photo: kept, placed on a road, checked, and acted on only once a person confirms it."""

import base64
import io
import json
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from atlas.api.main import create_app
from atlas.core.config import Settings
from atlas.manager import rbac

TOKENS = [
    {"token": "field", "name": "Field Officer Nimal", "role": "field_officer"},
    {"token": "officer", "name": "District Officer", "role": "district_officer"},
    {"token": "reader", "name": "Reader", "role": "report_reader"},
    {"token": "evac", "name": "Evacuation Lead", "role": "evacuation_lead"},
]


def photo_url() -> str:
    image = Image.new("RGB", (2400, 1800), (90, 110, 130))
    out = io.BytesIO()
    image.save(out, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ATLAS_TOKENS", json.dumps(TOKENS))
    with TestClient(create_app(Settings(database_path=":memory:"))) as c:
        yield c


def as_(token):
    return {"X-Operator-Token": token}


def a_road(client):
    rg = client.app.state.system.routing.road_graph
    u, v = sorted(rg.graph.edges)[len(rg.graph.edges) // 2]
    (a1, o1), (a2, o2) = rg.pos(u), rg.pos(v)
    return (a1 + a2) / 2, (o1 + o2) / 2


def road_map(client, wait_for=None):
    """The map's edges; waits briefly for A4, which handles events in the background."""
    for _ in range(50):
        edges = {e["id"]: e for e in client.get("/dev/map", headers=as_("reader")).json()["edges"]}
        if wait_for is None or wait_for(edges):
            return edges
        time.sleep(0.1)
    return edges


def submit(client, token="field", **extra):
    lat, lon = a_road(client)
    body = {
        "kind": "road_blocked",
        "lat": lat,
        "lon": lon,
        "note": "Water over the road",
        "photo": photo_url(),
    }
    return client.post("/field/reports", json={**body, **extra}, headers=as_(token))


def test_the_roles_can_do_only_their_part():
    field, reader = rbac.ROLES["field_officer"], rbac.ROLES["report_reader"]
    assert rbac.FIELD_REPORT_CREATE in field and rbac.FIELD_REPORT_VERIFY not in field
    assert rbac.APPROVAL_DECIDE not in field | reader and rbac.MISSION_UPDATE not in reader
    assert (
        rbac.FIELD_REPORT_VERIFY in rbac.ROLES["district_officer"] & rbac.ROLES["evacuation_lead"]
    )
    assert rbac.ungranted() == set()


def test_a_report_is_stored_on_a_road_with_a_small_clean_photo(client):
    response = submit(client)
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "reported" and report["reporter"] == "Field Officer Nimal"
    assert report["road"]["distance_m"] <= 60 and report["road_ids"]
    assert {c["name"] for c in report["checks"]} >= {"On a known road", "River and rain data"}
    jpeg = client.get(f"/field/reports/{report['id']}/photo", headers=as_("reader"))
    assert jpeg.status_code == 200 and jpeg.headers["content-type"] == "image/jpeg"
    image = Image.open(io.BytesIO(jpeg.content))
    assert max(image.size) == 1600 and not image.getexif()


def test_only_a_verifier_can_confirm_and_nothing_changes_before(client):
    report = submit(client).json()
    verdict = {"decision": "confirm", "reviewer": "K. Perera"}
    assert (
        client.post(
            f"/field/reports/{report['id']}/decide", json=verdict, headers=as_("field")
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/field/reports/{report['id']}/decide", json=verdict, headers=as_("reader")
        ).status_code
        == 403
    )
    assert (
        client.post("/field/reports", json={"lat": 0, "lon": 0}, headers=as_("reader")).status_code
        == 403
    )
    road = report["road_ids"][0]
    beliefs = client.app.state.runtime.db.connection.execute(
        "SELECT body FROM beliefs WHERE subject=?", (f"edge:{road}",)
    ).fetchall()
    assert all(json.loads(b[0])["value"] != 0 for b in beliefs)


def test_a_confirmed_report_closes_the_road_for_routing(client):
    report = submit(client).json()
    verdict = {"decision": "confirm", "reviewer": "K. Perera", "note": "Photo is clear"}
    response = client.post(
        f"/field/reports/{report['id']}/decide", json=verdict, headers=as_("officer")
    )
    assert response.status_code == 200 and response.json()["status"] == "confirmed"

    def closed(edges):
        return all((edges[r]["belief_open"] or 1) < 0.5 for r in report["road_ids"])

    assert closed(road_map(client, closed))
    # decided once
    again = client.post(f"/field/reports/{report['id']}/decide", json=verdict, headers=as_("evac"))
    assert again.status_code == 409
    kinds = [
        r["payload"]["status"]
        for r in client.app.state.runtime.ledger.records("field_report")
        if "status" in r["payload"]
    ]
    assert kinds == ["confirmed"]


def test_a_rejected_report_changes_nothing(client):
    report = submit(client).json()
    response = client.post(
        f"/field/reports/{report['id']}/decide",
        json={"decision": "reject", "reviewer": "K. Perera"},
        headers=as_("evac"),
    )
    assert response.json()["status"] == "rejected"
    time.sleep(0.5)
    edges = road_map(client)
    assert all((edges[r]["belief_open"] or 1) >= 0.5 for r in report["road_ids"])


def test_bad_photos_and_far_reports_are_handled(client):
    assert submit(client, photo="data:image/jpeg;base64,notbase64!").status_code == 422
    far = submit(client, lat=7.5, lon=81.0).json()
    assert far["road"] is None and far["checks"][0]["result"] == "against"
    response = client.post(
        f"/field/reports/{far['id']}/decide",
        json={"decision": "confirm", "reviewer": "K"},
        headers=as_("officer"),
    )
    assert response.status_code == 409
    mine = client.get("/field/reports?mine=1", headers=as_("field")).json()
    assert {r["id"] for r in mine} == {far["id"]}


def test_nearby_roads_for_the_phone(client):
    lat, lon = a_road(client)
    roads = client.get(f"/field/roads?lat={lat}&lon={lon}", headers=as_("field")).json()
    assert roads and roads[0]["distance_m"] <= 60
