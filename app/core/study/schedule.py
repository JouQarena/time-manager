"""Turning a repeating schedule into dated sittings.

A `StudySchedule` is the rule ("Tuesday and Thursday at 18:00"); a
`StudySession` is one real sitting on one date. The runner, the history and the
reader all work on dated sittings, so a schedule is *materialised*: the dates it
falls on inside a horizon become rows, each remembering the schedule it came
from (`schedule_id`).

That choice is what keeps his data safe. Editing one Tuesday's sitting does not
rewrite the rule, deleting the rule does not touch sittings that already
happened, and the history tables keep pointing at keys that never move.

Pure module: dates and models in, dates and models out, no database and no Qt.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date as date_cls
from datetime import timedelta

from app.core.study.models import RECURRENCE_ONCE, StudySchedule, StudySession


def dates_for(schedule: StudySchedule, *, start_day: date_cls, end_day: date_cls) -> list[date_cls]:
    """Every date in `[start_day, end_day]` this schedule falls on."""
    if end_day < start_day:
        return []
    out: list[date_cls] = []
    day = start_day
    while day <= end_day:
        if schedule.occurs_on(day):
            out.append(day)
        day += timedelta(days=1)
    return out


def sessions_for(
    schedule: StudySchedule,
    *,
    start_day: date_cls,
    end_day: date_cls,
    pdf_path: str,
) -> list[StudySession]:
    """The sittings this schedule produces inside the horizon.

    `pdf_path` is the library copy the schedule's subject resolves to; a
    schedule is about a subject, and the subject's document lives in one place.
    """
    out: list[StudySession] = []
    for day in dates_for(schedule, start_day=start_day, end_day=end_day):
        out.append(StudySession(
            date=day.isoformat(),
            start_time=schedule.start_time,
            duration_seconds=schedule.duration_seconds,
            subject=schedule.subject,
            name=schedule.name,
            pdf_path=pdf_path,
            allowed_apps=schedule.allowed_apps,
            counted_apps=schedule.counted_apps,
            allowed_domains=schedule.allowed_domains,
            counted_domains=schedule.counted_domains,
            enabled=schedule.enabled,
            # A generated sitting is the rule's sitting, website setting and
            # all: without this it fell back to the default and a weekly rule
            # that named its sites produced sittings that blocked every one.
            website_policy=schedule.website_policy,
            schedule_id=schedule.id,
        ))
    return out


def first_overlap(
    candidate: StudySession, others: list[StudySession]
) -> StudySession | None:
    """The first enabled sitting `candidate` shares a minute with, or None."""
    for other in others:
        if other.id is not None and candidate.id is not None and other.id == candidate.id:
            continue
        if not other.enabled:
            continue
        if candidate.overlaps(other):
            return other
    return None


def describe_overlap(candidate: StudySession, other: StudySession) -> str:
    """One plain sentence naming the sitting that is already in the way."""
    return (
        f"{candidate.start_time} {candidate.subject} runs into "
        f"{other.start_time} {other.subject} ({other.duration_seconds // 60} min)"
    )


def without_overlaps(
    candidates: list[StudySession], existing: list[StudySession]
) -> tuple[list[StudySession], list[str]]:
    """Split generated sittings into the free ones and the clashes.

    A weekly rule that lands on top of a one-off sitting must not silently
    swallow it: the free dates are generated, the clashes are reported so the
    screen can say what happened.
    """
    kept: list[StudySession] = []
    notes: list[str] = []
    taken = list(existing)
    for candidate in candidates:
        clash = first_overlap(candidate, taken)
        if clash is not None:
            notes.append(f"{candidate.date}: " + describe_overlap(candidate, clash))
            continue
        kept.append(candidate)
        taken.append(candidate)
    return kept, notes


def reschedule(
    schedule: StudySchedule, *, start_day: date_cls, weekdays: tuple[int, ...]
) -> StudySchedule:
    """A copy of `schedule` with a different repeat rule (used by the editor)."""
    return replace(schedule, weekdays=weekdays, recurrence=schedule.recurrence)


def is_one_time(schedule: StudySchedule) -> bool:
    return schedule.recurrence == RECURRENCE_ONCE
