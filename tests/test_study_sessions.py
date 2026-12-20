"""Study sessions: the dated model, its table, the migration and the importer."""

import json
import sqlite3

import pytest

from app.core.study.importer import (
    FORMAT,
    import_study_plan,
    parse_study_plan,
)
from app.core.study.models import StudySession
from app.database.db import SCHEMA_VERSION, Database, DatabaseError, StudySessionDuplicate


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "t.db").connect()
    yield d
    d.close()


def session(**overrides):
    values = dict(
        date="2026-12-21",
        start_time="16:00",
        duration_seconds=5040,
        subject="فلسفة عامة",
        name="فلسفة عامة · صفحة 1 لصفحة 28",
        pdf_path="فلسفة-عامة.pdf",
        allowed_apps=("TimeManagerTray.exe",),
        counted_apps=("TimeManagerTray.exe",),
    )
    values.update(overrides)
    return StudySession(**values)


def entry(**overrides):
    values = {
        "name": "منطق · صفحة 1 لصفحة 21 — الاثنين 21 ديسمبر",
        "subject": "منطق",
        "pdf_path": "المنطق.pdf",
        "start_time": "18:29",
        "duration_seconds": 3780,
        "recurrence": "ONCE",
        "one_time_date": "2026-12-21",
        "allowed_apps": ["TimeManagerTray.exe"],
        "allowed_domains": [],
        "counted_apps": ["TimeManagerTray.exe"],
        "counted_domains": [],
        "enabled": True,
    }
    values.update(overrides)
    return values


def plan(*entries):
    return json.dumps(
        {"format": FORMAT, "app": "test", "sessions": list(entries)},
        ensure_ascii=False,
    )


# ----------------------------------------------------------------- the model
def test_model_normalizes_time_and_apps():
    s = session(start_time="9:05", allowed_apps=["TimeManagerTray.EXE"])
    assert s.start_time == "09:05"
    assert s.allowed_apps == ("timemanagertray.exe",)


def test_model_rejects_bad_values():
    with pytest.raises(ValueError, match="date"):
        session(date="21/12/2026")
    with pytest.raises(ValueError, match="Start time"):
        session(start_time="16:00:30")
    with pytest.raises(ValueError, match="between 1 minute and 24 hours"):
        session(duration_seconds=30)
    with pytest.raises(ValueError, match="PDF"):
        session(pdf_path="notes.docx")
    with pytest.raises(ValueError, match="also be allowed"):
        session(allowed_apps=("timemanagertray.exe",), counted_apps=("chrome.exe",))


def test_overlap_needs_same_day_and_shared_minute():
    first = session(start_time="16:00", duration_seconds=3600)
    assert first.overlaps(session(start_time="16:30", duration_seconds=600))
    assert not first.overlaps(session(start_time="17:00", duration_seconds=600))
    assert not first.overlaps(session(date="2026-12-22", start_time="16:30"))


# ------------------------------------------------------------------- the table
def test_roundtrip_and_order(db):
    later = db.add_study_session(session(date="2026-12-22", start_time="09:00"))
    earlier = db.add_study_session(session(start_time="08:00"))
    assert [s.id for s in db.list_study_sessions()] == [earlier, later]
    assert db.get_study_session(later).subject == "فلسفة عامة"
    assert db.count_study_sessions() == 2


def test_duplicate_sitting_is_refused_not_doubled(db):
    db.add_study_session(session())
    with pytest.raises(StudySessionDuplicate):
        db.add_study_session(session())
    assert db.count_study_sessions() == 1


def test_update_and_delete(db):
    sid = db.add_study_session(session())
    edited = db.get_study_session(sid)
    edited.start_time = "17:30"
    db.update_study_session(edited)
    assert db.get_study_session(sid).start_time == "17:30"
    assert db.delete_study_session(sid) is True
    assert db.get_study_session(sid) is None
    with pytest.raises(DatabaseError):
        db.update_study_session(edited)


def test_day_filter(db):
    db.add_study_session(session(date="2026-12-21"))
    db.add_study_session(session(date="2026-12-22"))
    assert len(db.study_sessions_on("2026-12-21")) == 1
    assert db.study_sessions_on("2026-12-25") == []


def test_migration_adds_the_table_and_keeps_existing_rows(tmp_path):
    """A v4 profile keeps its rules and gains the sessions table."""
    path = tmp_path / "old.db"
    old = Database(path).connect()
    from app.core.rules.models import Rule

    rule_id = old.add_rule(Rule(name="Discord", type="APPLICATION", target="discord.exe",
                                executable="discord.exe", daily_limit_seconds=3600,
                                action="CLOSE"))
    # Rewind the profile to a v4 database without the sessions table.
    old.conn.execute("DROP TABLE study_sessions")
    old.conn.execute("DELETE FROM schema_version")
    old.conn.execute("INSERT INTO schema_version(version, applied_at) VALUES(4, '2026-01-01')")
    old.conn.commit()
    old.close()

    fresh = Database(path).connect()
    try:
        assert fresh.conn.execute(
            "SELECT MAX(version) AS v FROM schema_version"
        ).fetchone()["v"] == SCHEMA_VERSION
        assert fresh.get_rule(rule_id).name == "Discord"
        assert fresh.count_study_sessions() == 0
        fresh.add_study_session(session())
        assert fresh.count_study_sessions() == 1
    finally:
        fresh.close()


def test_database_check_rejects_impossible_duration(tmp_path):
    """The CHECK constraint is the last line of defence, not the only one."""
    d = Database(tmp_path / "t.db").connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            d.conn.execute(
                "INSERT INTO study_sessions(date,start_time,duration_seconds,subject,"
                "name,pdf_path,created_at,updated_at) "
                "VALUES('2026-12-21','16:00',5,'x','y','z.pdf','now','now')"
            )
    finally:
        d.close()
