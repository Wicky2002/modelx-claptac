# Road reports from the field

A field officer with a phone can tell ATLAS that a road is blocked (or open again) by sending a photo.
A person at the district confirms it before anything changes.

## The flow

1. **Send.** On the field page (`#/field`, field officer code), the officer picks "Road blocked" or
   "Road open again", takes a photo, adds where they are (the phone's location, or the demo spot in
   Ratnapura town), picks the road from the nearest ones and adds a note.
2. **Store and place.** `POST /field/reports` re-encodes the photo as JPEG (longest side 1600 px),
   which drops all its metadata, and keeps the camera's time if there was one. The report is placed on
   the nearest road on ATLAS's road map (within 150 m) and filed under the nearest area.
3. **Check.** ATLAS records what it can check: whether the report is on a road it knows, and whether the
   river and rain readings already suggest that road is flooded. The checks advise; they decide nothing.
4. **Confirm or reject.** On **Field reports**, a district officer or evacuation lead looks at the
   photo and confirms or rejects it. Their name is recorded. A report not on a mapped road cannot be
   confirmed.
5. **Act.** A confirmed report is published as a `RISK_UPDATE` (`kind: road_field_report`). The
   evacuation agent (A4) treats it as strong evidence about that road (reliability 0.95), so routes avoid
   a blocked road and the map shows it closed. A rejected report changes nothing.

Every step is written to the ledger (kind `field_report`), and the report is kept in the evidence store.

## Access

| Permission | Who has it |
|---|---|
| `fieldreport:create` | field officer, admin |
| `fieldreport:read` | every role that reads |
| `fieldreport:verify` | district officer, evacuation lead, admin |

## API

| Route | What it does |
|---|---|
| `POST /field/reports` | Send a report: `kind`, `lat`, `lon`, `accuracy_m`, `note`, `photo` (a data URL), `road_id`. |
| `GET /field/reports?mine=1` | List reports, newest first; `mine` keeps only the caller's. |
| `GET /field/reports/{id}` | One report. |
| `GET /field/reports/{id}/photo` | Its photo (JPEG). |
| `POST /field/reports/{id}/decide` | `decision` (`confirm` or `reject`), `reviewer`, `note`. |
| `GET /field/roads?lat=&lon=` | The nearest roads, for the officer to pick from. |

Code: `atlas/ingest/field_reports.py`, `atlas/api/field_routes.py`, `frontend/src/pages/views/Field.tsx`
and `FieldReports.tsx`. Tests: `tests/ingest/test_field_reports.py`.
