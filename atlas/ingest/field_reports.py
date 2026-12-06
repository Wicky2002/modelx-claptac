"""Road reports from the field: a photo, a place and a note from a field officer's phone.

A report goes through three stages:

1. **Reported.** The phone sends the photo (resized and stripped of its metadata here), where it was
   taken and what the officer saw. ATLAS snaps it to the nearest road on its map and keeps it. Nothing
   changes in the response yet: one person's photo is not enough to close a road.
2. **Checked.** ATLAS runs the checks it can: is the report on a road it knows, and do the river
   readings already suggest that road is flooded. Each check says what it found, including "could not
   check". The checks advise; they decide nothing. A person looks at the photo.
3. **Confirmed or rejected** by a person allowed to (district officer or evacuation lead), whose name is
   recorded. A confirmed report goes to A4 as strong evidence about that road, so routes avoid it and
   the map shows it like any road ATLAS believes is closed. A rejected one changes nothing.

Every stage is written to the ledger.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from atlas.core.events import Event, EventType
from atlas.memory.evidence_store import EvidenceStore
from atlas.tools import geo

MAX_PHOTO_BYTES = 8 * 1024 * 1024  # what a phone sends; stored much smaller
STORED_PHOTO_PX = 1600  # longest side kept
SNAP_DISTANCE_M = 150  # a report further than this from any road is kept but not placed on one
ON_ROAD_M = 60
CONFIRMED_RELIABILITY = 0.95  # a person checked the photo; the most a report may carry (sensor_map)

Kind = Literal["road_blocked", "road_open"]
KIND_TEXT = {"road_blocked": "Road blocked", "road_open": "Road open again"}


class FieldSubmission(BaseModel):
    kind: Kind = "road_blocked"
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0)
    note: str = Field(default="", max_length=280)
    photo: str | None = None  # data URL: data:image/jpeg;base64,...
    road_id: str | None = None  # the road the officer picked, if any

    @field_validator("photo")
    @classmethod
    def _data_url(cls, value):
        if value is not None and not value.startswith("data:image/"):
            raise ValueError("photo must be an image data URL")
        return value


class Verdict(BaseModel):
    decision: Literal["confirm", "reject"]
    reviewer: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=280)


def _decode_photo(data_url: str) -> tuple[bytes, str | None]:
    """(stored JPEG, time the camera recorded or None)."""
    from PIL import Image, ImageOps

    try:
        raw = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except (IndexError, binascii.Error) as error:
        raise ValueError("the photo is not valid base64") from error
    if len(raw) > MAX_PHOTO_BYTES:
        raise ValueError("the photo is larger than 8 MB")
    try:
        image = Image.open(io.BytesIO(raw))
        exif = image.getexif()
        taken = exif.get(36867) or exif.get(306)  # DateTimeOriginal, else DateTime
        image = ImageOps.exif_transpose(image).convert("RGB")
    except Exception as error:  # Pillow raises many types for a bad file
        raise ValueError("the photo could not be read as an image") from error

    image.thumbnail((STORED_PHOTO_PX, STORED_PHOTO_PX))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=82, optimize=True)  # re-encoding drops all metadata
    return out.getvalue(), str(taken) if taken else None


class FieldReports:
    """Stores road reports, runs their checks and turns a confirmed one into evidence for A4."""

    def __init__(self, runtime, road_graph, areas: dict):
        self.runtime = runtime
        self.rg = road_graph
        self.areas = (
            areas  # area_id -> AreaMapping (gauge position), to file a report under an area
        )
        self.evidence = EvidenceStore(runtime.db)
        self._index = road_graph.edge_index()
        runtime.db.connection.execute(
            "CREATE TABLE IF NOT EXISTS field_reports "
            "(id TEXT PRIMARY KEY, created_at TEXT, body TEXT NOT NULL, photo BLOB)"
        )

    # ------------------------------------------------------------------ storage

    def _save(self, report: dict, photo: bytes | None = None) -> None:
        conn = self.runtime.db.connection
        if photo is not None:
            conn.execute(
                "INSERT INTO field_reports (id, created_at, body, photo) VALUES (?,?,?,?)",
                (report["id"], report["created_at"], json.dumps(report), photo),
            )
        else:
            conn.execute(
                "UPDATE field_reports SET body=? WHERE id=?", (json.dumps(report), report["id"])
            )
        conn.commit()

    def get(self, report_id: str) -> dict | None:
        row = self.runtime.db.connection.execute(
            "SELECT body FROM field_reports WHERE id=?", (report_id,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def list(self, *, reporter: str | None = None, limit: int = 100) -> list[dict]:
        rows = self.runtime.db.connection.execute(
            "SELECT body FROM field_reports ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        out = [json.loads(r[0]) for r in rows]
        return [r for r in out if reporter is None or r["reporter"] == reporter]

    def photo(self, report_id: str) -> bytes | None:
        row = self.runtime.db.connection.execute(
            "SELECT photo FROM field_reports WHERE id=?", (report_id,)
        ).fetchone()
        return bytes(row[0]) if row and row[0] else None

    # ------------------------------------------------------------------ placing it on the map

    def _road(self, sub: FieldSubmission) -> tuple[list[str], dict | None]:
        """The report's road (both directions) and how far the report was from it."""
        if sub.road_id:
            if sub.road_id not in self._index:
                raise ValueError("unknown road")
            u, v = self._index[sub.road_id]
        else:
            best, best_d = None, SNAP_DISTANCE_M
            for u, v in self.rg.edges_within(sub.lat, sub.lon, SNAP_DISTANCE_M):
                (a1, o1), (a2, o2) = self.rg.pos(u), self.rg.pos(v)
                d = float(geo.haversine_m(sub.lat, sub.lon, (a1 + a2) / 2, (o1 + o2) / 2))
                if d < best_d:
                    best, best_d = (u, v), d
            if best is None:
                return [], None
            u, v = best
        ids = [geo.edge_id(u, v)] + ([geo.edge_id(v, u)] if self.rg.graph.has_edge(v, u) else [])
        (a1, o1), (a2, o2) = self.rg.pos(u), self.rg.pos(v)
        mid = ((a1 + a2) / 2, (o1 + o2) / 2)
        name = self.rg.graph[u][v].get("name")
        if isinstance(name, list):
            name = name[0] if name else None
        return ids, {
            "id": ids[0],
            "name": name,
            "distance_m": round(float(geo.haversine_m(sub.lat, sub.lon, *mid))),
            "from": list(self.rg.pos(u)),
            "to": list(self.rg.pos(v)),
        }

    def _area(self, lat: float, lon: float) -> str | None:
        if not self.areas:
            return None
        return min(
            self.areas.values(),
            key=lambda a: float(geo.haversine_m(lat, lon, a.gauge.lat, a.gauge.lon)),
        ).area_id

    def _belief_open(self, edge_ids: list[str]) -> float | None:
        values = []
        for eid in edge_ids:
            row = self.runtime.db.connection.execute(
                "SELECT body FROM beliefs WHERE subject=? AND attribute='belief_open'",
                (f"edge:{eid}",),
            ).fetchone()
            if row:
                values.append(json.loads(row[0])["value"])
        return min(values) if values else None

    # ------------------------------------------------------------------ submit

    def submit(self, sub: FieldSubmission, reporter: str) -> dict:
        now = self.runtime.clock()
        stored = taken = None
        if sub.photo:
            stored, taken = _decode_photo(sub.photo)
        road_ids, road = self._road(sub)
        report_id = "fr-" + uuid4().hex[:12]
        public = sub.model_dump(mode="json", exclude={"photo"})
        evidence_id = self.evidence.put(
            {
                "kind": "field_photo_report",
                "id": report_id,
                "reporter": reporter,
                **public,
                "photo_sha256": sha256(stored).hexdigest() if stored else None,
            }
        )
        report = {
            "id": report_id,
            "kind": sub.kind,
            "title": KIND_TEXT[sub.kind],
            "reporter": reporter,
            "created_at": now.isoformat(),
            "location": {"lat": sub.lat, "lon": sub.lon, "accuracy_m": sub.accuracy_m},
            "note": sub.note,
            "road": road,
            "road_ids": road_ids,
            "area_id": self._area(sub.lat, sub.lon),
            "has_photo": stored is not None,
            "photo_taken": taken,
            "status": "reported",
            "checks": self._first_checks(sub, road, road_ids, stored is not None),
            "evidence_id": evidence_id,
            "decision": None,
        }
        self._save(report, stored or b"")
        self.runtime.ledger.append(
            f"field_report:{report_id}:reported",
            "field_report",
            {
                k: report[k]
                for k in (
                    "id",
                    "kind",
                    "reporter",
                    "created_at",
                    "location",
                    "road_ids",
                    "evidence_id",
                )
            },
        )
        return report

    def _first_checks(self, sub, road, road_ids, has_photo) -> list[dict]:
        checks = []
        if road is None:
            checks.append(
                {
                    "name": "On a known road",
                    "result": "against",
                    "detail": f"No road on ATLAS's map within {SNAP_DISTANCE_M} m of where the photo was sent from.",
                }
            )
        else:
            near = road["distance_m"] <= ON_ROAD_M
            checks.append(
                {
                    "name": "On a known road",
                    "result": "supports" if near else "unknown",
                    "detail": f"{road['distance_m']} m from {road['name'] or 'an unnamed road'}.",
                }
            )
        if sub.accuracy_m is not None and sub.accuracy_m > 100:
            checks.append(
                {
                    "name": "Location accuracy",
                    "result": "unknown",
                    "detail": f"The phone gave its position to within {round(sub.accuracy_m)} m only.",
                }
            )
        belief = self._belief_open(road_ids) if road_ids else None
        if belief is None:
            checks.append(
                {
                    "name": "River and rain data",
                    "result": "unknown",
                    "detail": "ATLAS has no reading that covers this road.",
                }
            )
        elif belief < 0.5:
            checks.append(
                {
                    "name": "River and rain data",
                    "result": "supports" if sub.kind == "road_blocked" else "against",
                    "detail": f"The readings already suggest this road is flooded (chance open {belief:.0%}).",
                }
            )
        else:
            checks.append(
                {
                    "name": "River and rain data",
                    "result": "unknown" if sub.kind == "road_blocked" else "supports",
                    "detail": f"The readings do not show flooding here (chance open {belief:.0%}). "
                    "A road can still be blocked by a slip, a tree or debris.",
                }
            )
        if not has_photo:
            checks.append({"name": "Photo", "result": "unknown", "detail": "No photo was sent."})
        return checks

    # ------------------------------------------------------------------ a person decides

    def decide(self, report_id: str, verdict: Verdict, caller: str) -> tuple[dict, Event | None]:
        report = self.get(report_id)
        if report is None:
            raise KeyError(report_id)
        if report["status"] != "reported":
            raise ValueError(f"this report was already {report['status']}")
        now = self.runtime.clock()
        confirmed = verdict.decision == "confirm"
        if confirmed and not report["road_ids"]:
            raise ValueError("this report is not on a known road, so it cannot change a route")
        report["status"] = "confirmed" if confirmed else "rejected"
        report["decision"] = {
            "by": verdict.reviewer,
            "caller": caller,
            "at": now.isoformat(),
            "note": verdict.note,
        }
        self._save(report)
        self.runtime.ledger.append(
            f"field_report:{report_id}:{report['status']}",
            "field_report",
            {"id": report_id, "status": report["status"], **report["decision"]},
        )
        if not confirmed:
            return report, None
        event = Event(
            id=sha256(f"field_report:{report_id}:confirmed".encode()).hexdigest(),
            type=EventType.RISK_UPDATE,
            source="field_report",
            created_at=now,
            payload={
                "kind": "road_field_report",
                "report_id": report_id,
                "area_id": report["area_id"],
                "observed_at": report["created_at"],
                "open": report["kind"] == "road_open",
                "roads": report["road_ids"],
                "reliability": CONFIRMED_RELIABILITY,
                "evidence_ids": [report["evidence_id"]],
                "confirmed_by": verdict.reviewer,
            },
        )
        return report, event
