"""Editing a sitting in place: same row, marked as changed from the plan."""

import json
from datetime import datetime

import pytest

from app.core.study.models import StudySession
from app.database.db import Database, StudySessionDuplicate

PLAN = {
    "format": "instinct-study-plan/1",
    "sessions": [
        {
            "name": "منطق · صفحة 1 لصفحة 21",
            "subject": "منطق",
            "pdf_path": "المنطق.pdf",
            "start_time": "16:00",
            "duration_seconds": 3600,
            "recurrence": "ONCE",
            "one_time_date": "2026-12-21",
            "allowed_apps": ["TimeManagerTray.exe"],
            "allowed_domains": [],
            "counted_apps": ["TimeManagerTray.exe"],
            "counted_domains": [],
        }
    ],
}


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "t.db").connect()
    yield d
    d.close()


def imported(db) -> StudySession:
    from app.core.study.importer import import_study_plan

    result = import_study_plan(db, json.dumps(PLAN, ensure_ascii=False))
    assert result.ok, [p.describe() for p in result.problems]
    return db.list_study_sessions()[0]


def service_for(tmp_path, db):
    """A real AgentService over the same database file."""
    from app.service import AgentService

    svc = AgentService(db.path, concurrency_guard=False, bind_ipc=False)
    svc.start()
    return svc


def test_an_imported_sitting_is_not_marked_changed(db):
    session = imported(db)
    assert session.plan_fingerprint is not None
    assert session.edited is False


def test_editing_keeps_the_row_and_marks_it_changed(db):
    from app.core.study.importer import import_study_plan  # noqa: F401  (imported above)
    session = imported(db)
    session_id = session.id
    session.start_time = "17:00"
    session.name = "منطق · صفحة 1 لصفحة 12"
    db.update_study_session(session)

    rows = db.list_study_sessions()
    assert len(rows) == 1  # the same sitting, not a second one
    assert rows[0].id == session_id
    assert rows[0].start_time == "17:00"
    assert rows[0].edited is True


def test_the_plan_fingerprint_survives_a_reload(db):
    session = imported(db)
    session.duration_seconds = 2700
    db.update_study_session(session)
    again = db.list_study_sessions()[0]
    assert again.plan_fingerprint == session.plan_fingerprint
    assert again.edited is True
    # Undoing the edit makes it match the plan again.
    again.duration_seconds = 3600
    db.update_study_session(again)
    assert db.list_study_sessions()[0].edited is False


def test_editing_through_the_service_refuses_nonsense(tmp_path, db):
    session = imported(db)
    svc = service_for(tmp_path, db)
    try:
        assert svc.update_study_session(session.id, start_time="25:99") == [
            "study.problem.bad_time"]
        assert svc.update_study_session(session.id, duration_minutes=0) == [
            "study.problem.bad_duration"]
        assert svc.update_study_session(session.id, name="   ") == [
            "study.problem.bad_name"]
        # Nothing was stored by a refused edit.
        assert db.list_study_sessions()[0].edited is False
    finally:
        svc.stop(backup=False)


def test_editing_through_the_service_saves_a_real_change(tmp_path, db):
    session = imported(db)
    svc = service_for(tmp_path, db)
    try:
        problems = svc.update_study_session(
            session.id, start_time="17:15", duration_minutes=45,
            name="منطق · صفحة 1 لصفحة 30",
            allowed_apps=["TimeManagerTray.exe", "SumatraPDF.exe"],
        )
        assert problems == []
        saved = db.list_study_sessions()[0]
        assert saved.id == session.id
        assert saved.start_time == "17:15"
        assert saved.duration_seconds == 45 * 60
        assert saved.allowed_apps == ("timemanagertray.exe", "sumatrapdf.exe")
        assert saved.edited is True
    finally:
        svc.stop(backup=False)


def test_removing_an_app_from_the_list_drops_it_from_the_studying_apps(tmp_path, db):
    session = imported(db)
    svc = service_for(tmp_path, db)
    try:
        assert svc.update_study_session(session.id, allowed_apps=["SumatraPDF.exe"]) == []
        saved = db.list_study_sessions()[0]
        assert saved.allowed_apps == ("sumatrapdf.exe",)
        assert saved.counted_apps == ()  # it can no longer count as studying
    finally:
        svc.stop(backup=False)


def test_a_second_identical_sitting_is_refused_not_created(tmp_path, db):
    first = imported(db)
    # The same subject and name at another time: editing the first onto that
    # time would produce two identical rows, so it is refused instead.
    db.add_study_session(StudySession(
        date="2026-12-21", start_time="18:00", duration_seconds=1800,
        subject=first.subject, name=first.name, pdf_path=first.pdf_path,
        allowed_apps=("timemanagertray.exe",), counted_apps=(),
    ))
    svc = service_for(tmp_path, db)
    try:
        problems = svc.update_study_session(first.id, start_time="18:00")
        assert problems == ["study.edit_duplicate"]
        assert len(db.list_study_sessions()) == 2
    finally:
        svc.stop(backup=False)


def test_an_edit_that_changes_nothing_is_not_a_change(tmp_path, db):
    session = imported(db)
    svc = service_for(tmp_path, db)
    try:
        assert svc.update_study_session(session.id, name=session.name) == []
        assert db.list_study_sessions()[0].edited is False
    finally:
        svc.stop(backup=False)


def test_the_screen_shows_the_changed_mark(db):
    from types import SimpleNamespace

    from app.ui.viewmodel import sessions_view

    session = imported(db)
    session.name = "منطق · صفحة 1 لصفحة 9"
    db.update_study_session(session)
    rows = db.list_study_sessions()
    view = sessions_view(
        SimpleNamespace(study_sessions=[item.to_dict() for item in rows],
                        study_activity={}, study_active=None, study_next=None),
        datetime(2026, 12, 21, 12, 0).astimezone(),
    )
    assert view.today[0].edited is True


def test_moving_a_sitting_carries_its_focus_totals(tmp_path, db):
    session = imported(db)
    from app.core.study.runner import session_key

    old_key = session_key(session)
    db.set_study_activity(old_key, {"active_seconds": 900, "passive_seconds": 120,
                                    "away_seconds": 60})
    svc = service_for(tmp_path, db)
    try:
        assert svc.update_study_session(session.id, start_time="16:20") == []
    finally:
        svc.stop(backup=False)
    moved = db.list_study_sessions()[0]
    new_key = session_key(moved)
    assert new_key != old_key
    totals = db.list_study_activity()
    assert old_key not in totals
    assert totals[new_key] == {"active_seconds": 900, "passive_seconds": 120,
                               "away_seconds": 60}
    assert "STUDY_SESSION_MOVED" in [row["kind"] for row in db.list_audit(limit=20)]


def test_moving_a_sitting_carries_a_live_pause(tmp_path, db):
    from app.core.study.models import StudyPauseState
    from app.core.study.runner import session_key

    session = imported(db)
    old_key = session_key(session)
    db.set_study_state(old_key, StudyPauseState(
        paused_seconds=60, paused_since="2026-12-21T16:10:00+02:00"))
    svc = service_for(tmp_path, db)
    try:
        assert svc.update_study_session(session.id, start_time="16:20") == []
    finally:
        svc.stop(backup=False)
    moved = db.list_study_sessions()[0]
    new_key = session_key(moved)
    state = db.get_study_state(new_key)
    assert state.paused_seconds == 60
    assert state.paused_since == "2026-12-21T16:10:00+02:00"
    assert db.get_study_state(old_key) == StudyPauseState()
