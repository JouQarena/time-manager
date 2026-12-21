"""The instinct-study-plan/1 importer: read everything, write only if it all reads."""

import json

import pytest

from app.core.study.importer import FORMAT, import_study_plan, parse_study_plan
from app.database.db import Database


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "t.db").connect()
    yield d
    d.close()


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

# ------------------------------------------------------------------ importer
def test_import_reads_every_entry(db):
    text = plan(
        entry(),
        entry(name="فقه · صفحة 1 لصفحة 15", subject="فقه", pdf_path="فقه-المعاملات.pdf",
              start_time="17:34", duration_seconds=2700),
    )
    result = import_study_plan(db, text)
    assert result.ok and result.imported == 2 and result.total == 2
    assert [s.subject for s in db.list_study_sessions()] == ["فقه", "منطق"]


def test_second_import_skips_instead_of_doubling(db):
    text = plan(entry())
    import_study_plan(db, text)
    again = import_study_plan(db, text)
    assert again.imported == 0 and again.skipped_existing == 1
    assert db.count_study_sessions() == 1


def test_one_unreadable_entry_imports_nothing(db):
    text = plan(entry(), entry(name="bad", duration_seconds=5))
    result = import_study_plan(db, text)
    assert not result.ok
    assert result.imported == 0
    assert db.count_study_sessions() == 0
    assert result.problems[0].index == 2
    assert "24 hours" in result.problems[0].describe()


def test_a_weekly_entry_becomes_a_schedule(db):
    """WEEKLY used to be refused; it is now the rule behind the sittings."""
    result = import_study_plan(db, plan(entry(recurrence="WEEKLY", weekdays=[2, 4])))
    assert result.ok, [p.describe() for p in result.problems]
    assert result.schedules_imported == 1
    schedules = db.list_study_schedules()
    assert len(schedules) == 1
    assert schedules[0].weekdays == (2, 4)
    # The anchor date's sitting plus the next eight weeks of them.
    days = [s.date for s in db.list_study_sessions()]
    assert "2026-12-21" in days and len(days) >= 4


def test_a_weekly_entry_without_weekdays_is_refused(db):
    result = import_study_plan(db, plan(entry(recurrence="WEEKLY")))
    assert not result.ok
    assert "weekdays" in result.problems[0].reason


def test_website_lists_are_imported_with_the_sitting(db):
    """The list used to be refused for want of a column; the column exists."""
    result = import_study_plan(db, plan(entry(
        allowed_domains=["https://www.KhanAcademy.org/math"], counted_domains=[],
    )))
    assert result.ok, [p.describe() for p in result.problems]
    stored = db.list_study_sessions()[0]
    # Same normalisation as a website rule: the host as written, lowercased.
    assert stored.allowed_domains == ("www.khanacademy.org",)


def test_an_entry_that_lists_websites_imports_as_the_allowlist_policy(db):
    """The plan says which sites a sitting allows, so the sitting must be set
    to "Only the allowed websites".

    The list used to be stored with the sitting left on the default "Block all
    websites", so a plan that named the sites he needs imported with every site
    blocked and the list sitting there unused.
    """
    result = import_study_plan(db, plan(entry(
        allowed_domains=["khanacademy.org"], counted_domains=["khanacademy.org"],
    )))
    assert result.ok, [p.describe() for p in result.problems]
    stored = db.list_study_sessions()[0]
    assert stored.website_policy == "allowlist"
    assert stored.allowed_domains == ("khanacademy.org",)


def test_an_entry_that_lists_no_websites_keeps_block_all(db):
    """No sites in the entry means the default every new sitting gets, not a
    third setting invented for the importer."""
    result = import_study_plan(db, plan(entry()))
    assert result.ok, [p.describe() for p in result.problems]
    assert db.list_study_sessions()[0].website_policy == "block_all"


def test_a_weekly_entry_with_websites_carries_the_policy_to_its_sittings(db):
    """The rule takes the entry's setting, and the sittings it generates
    inherit it, so a weekly plan does not lose the websites it named."""
    result = import_study_plan(db, plan(entry(
        recurrence="WEEKLY", weekdays=[2, 4], allowed_domains=["khanacademy.org"],
    )))
    assert result.ok, [p.describe() for p in result.problems]
    assert result.schedules_imported == 1
    schedule = db.list_study_schedules()[0]
    assert schedule.website_policy == "allowlist"
    sittings = db.list_study_sessions()
    assert sittings, "the rule must have generated its sittings"
    assert {s.website_policy for s in sittings} == {"allowlist"}


def test_the_website_policy_reads_back_from_the_database(db):
    """Round trip: what the importer decided is what the stored row says."""
    import_study_plan(db, plan(
        entry(name="منطق · مراجعة", allowed_domains=["khanacademy.org"]),
        entry(name="منطق · تسميع", start_time="20:00"),
    ))
    rows = db.conn.execute(
        "SELECT name, website_policy FROM study_sessions ORDER BY start_time"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("منطق · مراجعة", "allowlist"),
        ("منطق · تسميع", "block_all"),
    ]


def test_unknown_field_is_reported(db):
    result = import_study_plan(db, plan(entry(color="blue")))
    assert not result.ok
    assert "color" in result.problems[0].reason


def test_duplicate_entry_in_document_is_reported(db):
    result = import_study_plan(db, plan(entry(), entry()))
    assert not result.ok
    assert "already appears at entry 1" in result.problems[0].reason


def test_wrong_format_is_refused(db):
    text = json.dumps({"format": "something-else/2", "sessions": [entry()]})
    result = import_study_plan(db, text)
    assert not result.ok
    assert "instinct-study-plan/1" in result.problems[0].reason
    assert db.count_study_sessions() == 0


def test_overlaps_are_reported_but_imported(db):
    text = plan(
        entry(start_time="16:00", duration_seconds=3600, name="first"),
        entry(start_time="16:30", duration_seconds=3600, name="second"),
    )
    result = import_study_plan(db, text)
    assert result.ok and result.imported == 2
    assert len(result.overlaps) == 1


def test_parse_does_not_touch_the_database(db):
    plan_text = plan(entry())
    parsed = parse_study_plan(plan_text)
    assert parsed.ok and parsed.count == 1
    assert db.count_study_sessions() == 0


def test_broken_json_names_the_line():
    result = parse_study_plan('{"format": "instinct-study-plan/1", "sessions": [}')
    assert not result.ok
    assert "line" in result.problems[0].reason
