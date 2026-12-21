"""Weekly recurrence: the rule, the sittings it makes, and what it may not touch."""

from datetime import date

import pytest

from app.core.study.models import (
    RECURRENCE_ONCE,
    RECURRENCE_WEEKLY,
    StudySchedule,
    StudySession,
)
from app.core.study.schedule import dates_for, first_overlap, sessions_for, without_overlaps
from app.database.db import Database


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "t.db").connect()
    yield d
    d.close()


def schedule(**overrides) -> StudySchedule:
    values = dict(
        subject="منطق", name="منطق · صفحة 1", start_time="18:00",
        duration_seconds=3600, recurrence=RECURRENCE_WEEKLY, weekdays=(2, 4),
        start_date="2026-12-22",
    )
    values.update(overrides)
    return StudySchedule(**values)


def session(**overrides) -> StudySession:
    values = dict(
        date="2026-12-22", start_time="18:00", duration_seconds=3600,
        subject="منطق", name="A", pdf_path="logic.pdf",
    )
    values.update(overrides)
    return StudySession(**values)


# ------------------------------------------------------------------- the rule
def test_a_weekly_rule_falls_on_its_weekdays_only():
    rule = schedule()
    assert dates_for(rule, start_day=date(2026, 12, 21), end_day=date(2027, 1, 3)) == [
        date(2026, 12, 22), date(2026, 12, 24),
        date(2026, 12, 29), date(2026, 12, 31),
    ]


def test_a_one_time_rule_falls_once():
    rule = schedule(recurrence=RECURRENCE_ONCE, weekdays=(), start_date="2026-12-24")
    assert dates_for(rule, start_day=date(2026, 12, 21), end_day=date(2027, 1, 3)) == [
        date(2026, 12, 24)
    ]


def test_an_end_date_stops_the_rule():
    rule = schedule(end_date="2026-12-25")
    assert dates_for(rule, start_day=date(2026, 12, 21), end_day=date(2027, 1, 3)) == [
        date(2026, 12, 22), date(2026, 12, 24)
    ]


def test_a_weekly_rule_without_weekdays_is_refused():
    with pytest.raises(ValueError):
        schedule(weekdays=())


def test_weekdays_are_sorted_and_deduplicated():
    rule = schedule(weekdays=(4, 2, 4))
    assert rule.weekdays == (2, 4)
    assert rule.describe_repeat() == "weekly:Tue,Thu"


# --------------------------------------------------------------- the sittings
def test_generated_sittings_carry_the_rule_and_its_lists():
    rule = schedule(allowed_domains=("khanacademy.org",), allowed_apps=("timemanagertray.exe",))
    made = sessions_for(rule, start_day=date(2026, 12, 21), end_day=date(2026, 12, 31),
                        pdf_path="/library/logic.pdf")
    assert len(made) == 4
    assert all(item.schedule_id is None for item in made)  # id assigned on insert
    assert made[0].allowed_domains == ("khanacademy.org",)
    assert made[0].pdf_path == "/library/logic.pdf"


def test_a_clash_is_reported_rather_than_swallowed():
    existing = [session(date="2026-12-22", start_time="18:30", subject="فيزياء")]
    made = sessions_for(schedule(), start_day=date(2026, 12, 22), end_day=date(2026, 12, 22),
                        pdf_path="logic.pdf")
    kept, notes = without_overlaps(made, existing)
    assert kept == []
    assert notes and "فيزياء" in notes[0]


def test_the_same_sitting_is_not_an_overlap():
    a = session(id=1)
    b = session(id=1)
    assert first_overlap(a, [b]) is None


# ------------------------------------------------------------- the database
def test_sync_creates_the_horizon_once(db):
    rule = schedule()
    rule.id = db.add_study_schedule(rule)
    created, notes = db.sync_study_schedule(rule, today="2026-12-22", horizon_days=14,
                                            pdf_path="logic.pdf")
    assert notes == []
    assert created == 5  # 22, 24, 29, 31 Dec and 5 Jan
    again, _ = db.sync_study_schedule(rule, today="2026-12-22", horizon_days=14,
                                      pdf_path="logic.pdf")
    assert again == 0  # idempotent: no duplicates, no churn
    assert len(db.list_study_sessions()) == 5


def test_editing_the_rule_rewrites_only_the_future(db):
    rule = schedule()
    rule.id = db.add_study_schedule(rule)
    db.sync_study_schedule(rule, today="2026-12-22", horizon_days=14, pdf_path="logic.pdf")
    # A sitting that already happened, with history of its own.
    past = session(date="2026-12-20", start_time="09:00", subject="منطق", name="past")
    db.add_study_session(past)

    rule.start_time = "19:30"
    rule.weekdays = (2,)
    db.update_study_schedule(rule)
    db.sync_study_schedule(rule, today="2026-12-22", horizon_days=14, pdf_path="logic.pdf")

    days = {(item.date, item.start_time) for item in db.list_study_sessions()}
    assert ("2026-12-20", "09:00") in days      # history untouched
    assert ("2026-12-24", "18:00") not in days  # Thursday no longer in the rule
    assert ("2026-12-29", "19:30") in days      # Tuesday moved with the rule


def test_deleting_the_rule_keeps_history(db):
    """Deleting a rule takes its future sittings, never the ones already run.

    The day is passed in rather than read from the wall clock: the first version
    of this test asserted five removals and passed on 21 December, then failed
    from midnight on - the 22nd's sitting is "today" by then, and today's
    sitting is history that stays. A test that changes meaning at midnight is
    not a passing test.
    """
    rule = schedule()
    rule.id = db.add_study_schedule(rule)
    db.sync_study_schedule(rule, today="2026-12-22", horizon_days=14, pdf_path="logic.pdf")
    db.add_study_session(session(date="2026-12-01", start_time="09:00", name="old"))
    # The day before the rule starts: all five generated sittings are future.
    removed = db.delete_study_schedule(rule.id, today="2026-12-21")
    assert removed == 5
    left = [item.date for item in db.list_study_sessions()]
    assert left == ["2026-12-01"]
    assert db.list_study_schedules() == []


def test_deleting_the_rule_on_the_day_keeps_that_days_sitting(db):
    """On the day itself, that sitting has started: it stays, and only the
    later ones go with the rule."""
    rule = schedule()
    rule.id = db.add_study_schedule(rule)
    db.sync_study_schedule(rule, today="2026-12-22", horizon_days=14, pdf_path="logic.pdf")
    removed = db.delete_study_schedule(rule.id, today="2026-12-22")
    assert removed == 4
    left = [item.date for item in db.list_study_sessions()]
    assert left == ["2026-12-22"]
    assert db.list_study_schedules() == []


def test_a_generated_sitting_never_overlaps_an_existing_one(db):
    db.add_study_session(session(date="2026-12-24", start_time="18:30", subject="فيزياء",
                                 name="phys"))
    rule = schedule()
    rule.id = db.add_study_schedule(rule)
    created, notes = db.sync_study_schedule(rule, today="2026-12-22", horizon_days=7,
                                            pdf_path="logic.pdf")
    assert created == 2  # 22 and 29 Dec; the 24th clashes and is left out
    assert notes and "clashes" in notes[0]
    assert len(db.study_sessions_on("2026-12-24")) == 1


def test_two_sittings_over_the_same_minutes_are_refused(db):
    from app.database.db import StudyOverlap

    db.add_study_session(session())
    with pytest.raises(StudyOverlap):
        db.add_study_session_checked(session(start_time="18:30", name="B"))
    # ...and the same for an edit that would move a sitting onto another one.
    second = db.add_study_session(session(date="2026-12-23", start_time="18:00", name="C"))
    with pytest.raises(StudyOverlap):
        db.update_study_session_checked(
            StudySession(date="2026-12-22", start_time="18:00", duration_seconds=3600,
                         subject="منطق", name="C", pdf_path="logic.pdf", id=second)
        )
