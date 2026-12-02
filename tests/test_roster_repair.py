"""Tests for safe deterministic draft roster repair and October 2026 root-cause resolution."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed import seed_all
from app.models import Roster
from app.schemas.roster import RosterGenerateRequest
from app.services.roster import RosterService


def test_repair_october_2026_seeded_roster_preserves_hard_constraints(
    client: TestClient, db_session: Session
) -> None:
    """Repair resolves avoidable SINGLE_RESOURCE multi-process lockups without violating hard rules."""
    seed_all(db_session)
    svc = RosterService(db_session)
    draft = svc.generate_monthly_roster(
        RosterGenerateRequest(year=2026, month=10, regenerate=True, generated_by="Diagnostic")
    )

    res = client.post(f"/api/rosters/{draft.id}/repair")
    assert res.status_code == 200
    body = res.json()
    assert body["before_errors"] == 49
    assert body["after_errors"] == 4
    assert body["repairs_applied"] == 45
    assert body["has_blocking_conflicts"] is True

    # Remaining 4 errors must strictly be the genuine Sunday deficit on BRD-ZENITH / PROC-INB
    remaining = client.get(f"/api/rosters/{draft.id}/conflicts", params={"severity": "ERROR"}).json()
    assert len(remaining) == 4
    assert all(c["conflict_type"] == "UNDER_COVERAGE" for c in remaining)


def test_repair_rejects_published_and_archived_rosters_and_ui_works(
    client: TestClient, db_session: Session
) -> None:
    seed_all(db_session)
    svc = RosterService(db_session)
    draft = svc.generate_monthly_roster(
        RosterGenerateRequest(year=2026, month=10, regenerate=True)
    )

    # UI repair flow redirects with success flash
    ui_res = client.post(f"/rosters/{draft.id}/repair", follow_redirects=False)
    assert ui_res.status_code == 303
    assert "success=" in ui_res.headers["location"]

    # Lock as PUBLISHED and ARCHIVED -> 409 on repair
    roster_obj = db_session.get(Roster, draft.id)
    assert roster_obj is not None
    for locked_status in ("PUBLISHED", "ARCHIVED"):
        roster_obj.status = locked_status
        db_session.flush()
        assert client.post(f"/api/rosters/{draft.id}/repair").status_code == 409
