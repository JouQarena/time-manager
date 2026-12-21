"""Dated study sessions: one row per real sitting, not a weekly rule.

A study session is deliberately separate from a usage Rule. A Rule answers
"how much of this app is allowed today"; a session answers "on this date, at
this time, study this subject, with these apps allowed and nothing else".
Nothing here touches Qt or the database, so the model validates the same way
in the importer, the UI and the tests.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date as date_cls
from datetime import time as time_cls

from app.core.rules.matcher import normalize_executable

MIN_DURATION_SECONDS = 60
MAX_DURATION_SECONDS = 24 * 3600


def _parse_start_time(value: str) -> time_cls:
    """Accept ``H:MM`` or ``HH:MM`` and return a whole-minute time.

    Written out rather than handed to ``time.fromisoformat`` because that
    parser's tolerance differs between Python versions (3.11 accepts ``9:05``,
    3.10 does not), and a plan written by hand should not import on one machine
    and fail on another.
    """
    text = str(value).strip()
    parts = text.split(":")
    if len(parts) not in (2, 3):
        raise ValueError("Start time must be HH:MM.")
    try:
        hour, minute = int(parts[0]), int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
    except ValueError as exc:
        raise ValueError("Start time must be HH:MM.") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Start time must be HH:MM.")
    if second:
        raise ValueError("Start time must use whole minutes.")
    return time_cls(hour, minute)


def _parse_date(value: str) -> date_cls:
    try:
        return date_cls.fromisoformat(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("Session date must be YYYY-MM-DD.") from exc


def _normalize_apps(values) -> tuple[str, ...]:
    """Executable names, lowercased and de-duplicated, order kept."""
    out: list[str] = []
    for item in values or ():
        text = str(item).strip()
        if not text:
            continue
        name = normalize_executable(text)
        if name not in out:
            out.append(name)
    return tuple(out)


@dataclass
class StudySession:
    """One dated study sitting.

    `date` and `start_time` are local wall clock, like a rule's schedule
    window: the machine's own day and its own clock decide when a session
    starts, and a travel or DST change moves the session with the machine
    instead of silently firing an hour off.

    `allowed_apps` is the allow-list enforced during the session; every other
    user application is asked to close. `counted_apps` is the subset whose
    foreground time counts as studying, and must be inside the allow-list.
    """

    date: str
    start_time: str
    duration_seconds: int
    subject: str
    name: str
    pdf_path: str
    allowed_apps: tuple[str, ...] = ()
    counted_apps: tuple[str, ...] = ()
    enabled: bool = True
    id: int | None = None

    def __post_init__(self) -> None:
        self.date = _parse_date(self.date).isoformat()
        self.start_time = _parse_start_time(self.start_time).strftime("%H:%M")
        self.subject = str(self.subject).strip()
        self.name = str(self.name).strip()
        self.pdf_path = str(self.pdf_path).strip()
        if self.id is not None and self.id <= 0:
            raise ValueError("Study session id must be positive.")
        if not self.name or len(self.name) > 120:
            raise ValueError("Session name must contain 1-120 characters.")
        if not self.subject or len(self.subject) > 120:
            raise ValueError("Subject must contain 1-120 characters.")
        if not self.pdf_path:
            raise ValueError("Choose the PDF this session opens.")
        if not self.pdf_path.lower().endswith(".pdf"):
            raise ValueError("The session file must be a PDF.")
        if isinstance(self.duration_seconds, bool):
            raise ValueError("Session duration must be a whole number of seconds.")
        try:
            duration = int(self.duration_seconds)
        except (TypeError, ValueError) as exc:
            raise ValueError("Session duration must be a whole number of seconds.") from exc
        if not MIN_DURATION_SECONDS <= duration <= MAX_DURATION_SECONDS:
            raise ValueError("Session duration must be between 1 minute and 24 hours.")
        self.duration_seconds = duration

        allowed = _normalize_apps(self.allowed_apps)
        counted = _normalize_apps(self.counted_apps)
        extra = [app for app in counted if app not in allowed]
        if extra:
            raise ValueError(
                "Studying apps must also be allowed: " + ", ".join(extra)
            )
        self.allowed_apps = allowed
        self.counted_apps = counted
        self.enabled = bool(self.enabled)

    #: The plan entry this sitting came from, as a fingerprint of its own
    #: fields at import time. Editing the sitting keeps the fingerprint, so the
    #: screen can say it no longer matches the plan without storing a copy of
    #: the plan or inventing a second row.
    plan_fingerprint: str | None = None

    # ------------------------------------------------------------------ shape
    def fingerprint(self) -> str:
        """A stable digest of the fields a plan entry carries."""
        material = json.dumps({
            "date": self.date,
            "start_time": self.start_time,
            "duration_seconds": int(self.duration_seconds),
            "subject": self.subject,
            "name": self.name,
            "pdf_path": self.pdf_path,
            "allowed_apps": list(self.allowed_apps),
            "counted_apps": list(self.counted_apps),
        }, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    @property
    def edited(self) -> bool:
        """True when this sitting no longer matches the plan it came from."""
        return self.plan_fingerprint is not None and self.plan_fingerprint != self.fingerprint()

    @property
    def start(self) -> time_cls:
        return _parse_start_time(self.start_time)

    @property
    def day(self) -> date_cls:
        return _parse_date(self.date)

    def start_minute(self) -> int:
        """Minutes after local midnight, for sorting and overlap checks."""
        start = self.start
        return start.hour * 60 + start.minute

    def end_minute(self) -> int:
        return self.start_minute() + self.duration_seconds // 60

    def overlaps(self, other: "StudySession") -> bool:
        """True when two sessions on the same date share any minute."""
        if self.date != other.date:
            return False
        return self.start_minute() < other.end_minute() and other.start_minute() < self.end_minute()

    # ------------------------------------------------------------ ser/deser
    def to_db_values(self) -> dict:
        return {
            "id": self.id,
            "date": self.date,
            "start_time": self.start_time,
            "duration_seconds": self.duration_seconds,
            "subject": self.subject,
            "name": self.name,
            "pdf_path": self.pdf_path,
            "allowed_apps_json": json.dumps(list(self.allowed_apps)),
            "counted_apps_json": json.dumps(list(self.counted_apps)),
            "enabled": 1 if self.enabled else 0,
            "plan_fingerprint": self.plan_fingerprint,
        }

    @classmethod
    def from_row(cls, row) -> "StudySession":
        data = dict(row)
        return cls(
            id=data.get("id"),
            date=data["date"],
            start_time=data["start_time"],
            duration_seconds=data["duration_seconds"],
            subject=data["subject"],
            name=data["name"],
            pdf_path=data["pdf_path"],
            allowed_apps=tuple(json.loads(data.get("allowed_apps_json") or "[]")),
            counted_apps=tuple(json.loads(data.get("counted_apps_json") or "[]")),
            enabled=bool(data.get("enabled", 1)),
            plan_fingerprint=data.get("plan_fingerprint"),
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "date": self.date,
            "start_time": self.start_time,
            "duration_seconds": self.duration_seconds,
            "subject": self.subject,
            "name": self.name,
            "pdf_path": self.pdf_path,
            "allowed_apps": list(self.allowed_apps),
            "counted_apps": list(self.counted_apps),
            "enabled": self.enabled,
            "edited": self.edited,
        }


@dataclass(frozen=True)
class StudyPauseState:
    """One sitting's frozen time: absence pauses and the wait after a break.

    Both freeze the sitting's own clock, for the same reason: the time he is
    not studying is not spent study time. They differ in how they end.

    * `paused_since` is an absence pause: it ends by itself when he is back.
    * `break_ends_at` is the moment the break he is on finishes. Past that
      moment the session waits for him: it does not resume, and nothing is
      closed, until he presses continue. The wait time is not stored as it
      happens; it is derived from this moment, so a restart during the wait
      changes nothing.

    `paused_seconds` and `waited_seconds` are the totals already given back.
    """

    paused_seconds: int = 0
    paused_since: str | None = None
    waited_seconds: int = 0
    break_ends_at: str | None = None
