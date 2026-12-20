"""The study-session state machine: remind, then hold the allow-list.

One dated sitting at a time. The machine is driven by the monitor loop, once
per tick, and its state is derived from the clock and the sessions table
rather than from a row written at start-up. That is deliberate: a machine that
is restarted mid-session must still enforce the session it is standing in the
middle of, and a session that was missed because the machine was off must not
invent a run that never happened.

States are two, and the transition between them is the only place side effects
happen:

    IDLE --(a session's start time arrives)--> ACTIVE   reminder, allow-list on
    ACTIVE --(its duration ends)--> IDLE                allow-list released

While ACTIVE every tick asks `AllowlistPolicy` who is outside the list and
asks `ProcessCloser` to close them, politely first. Nothing is killed at the
instant a session starts: the same graceful-then-force path the rules use.

A run adopted after a restart does not re-remind: the reminder belongs to the
moment the session starts, not to the moment the agent notices it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from app.core.clock import Clock
from app.core.enforcement.closer import ProcessCloser
from app.core.monitoring.processes import ProcessInfo, SystemSnapshot
from app.core.study.activity import (
    ActivityTotals,
    StudyActivity,
    StudyActivityProbe,
    StudyUiState,
    classify,
)
from app.core.study.models import StudySession
from app.core.study.policy import AllowlistPolicy
from app.core.timeutils import local_day_str
from app.database.db import Database

log = logging.getLogger(__name__)


class SessionPhase(str, Enum):
    IDLE = "IDLE"
    ACTIVE = "ACTIVE"


@dataclass(frozen=True)
class ActiveSession:
    """One sitting, with the clock already worked out for the caller."""

    session: StudySession
    started: datetime
    ends: datetime
    elapsed_seconds: int
    remaining_seconds: int

    @property
    def key(self) -> str:
        return (
            f"{self.session.date}|{self.session.start_time}|"
            f"{self.session.subject}|{self.session.name}"
        )


@dataclass(frozen=True)
class StudyTick:
    """What one tick decided. Empty when no session is running."""

    phase: SessionPhase = SessionPhase.IDLE
    active: ActiveSession | None = None
    started_now: bool = False
    ended_now: bool = False
    to_close: tuple[ProcessInfo, ...] = ()
    protected: tuple[tuple[ProcessInfo, str], ...] = ()
    closed: tuple[int, ...] = ()
    activity: StudyActivity | None = None
    totals: ActivityTotals | None = None

    @property
    def running(self) -> bool:
        return self.active is not None


# ------------------------------------------------------------------ schedule
def _start_moment(session: StudySession) -> datetime:
    """The session's local start as an aware datetime."""
    hour, minute = (int(part) for part in session.start_time.split(":"))
    day = datetime.fromisoformat(session.date)
    return day.replace(hour=hour, minute=minute).astimezone()


def active_session(sessions: list[StudySession], now: datetime) -> ActiveSession | None:
    """The session running at `now`, or None.

    Sessions are local wall clock. When two sittings overlap (a plan can
    contain that; the importer reports it rather than dropping it) the earlier
    start wins, so the answer is stable from tick to tick instead of
    alternating between two allow-lists.
    """
    today = local_day_str(now)
    running: list[ActiveSession] = []
    for session in sessions:
        if not session.enabled or session.date != today:
            continue
        started = _start_moment(session)
        ends = started + timedelta(seconds=session.duration_seconds)
        if started <= now < ends:
            elapsed = int((now - started).total_seconds())
            running.append(ActiveSession(
                session=session,
                started=started,
                ends=ends,
                elapsed_seconds=max(0, elapsed),
                remaining_seconds=max(0, int((ends - now).total_seconds())),
            ))
    if not running:
        return None
    running.sort(key=lambda item: (item.started, item.session.id or 0))
    return running[0]


def next_session(sessions: list[StudySession], now: datetime) -> ActiveSession | None:
    """The next sitting that has not started yet, or None."""
    best: ActiveSession | None = None
    for session in sessions:
        if not session.enabled:
            continue
        started = _start_moment(session)
        if started <= now:
            continue
        if best is None or started < best.started:
            best = ActiveSession(
                session=session,
                started=started,
                ends=started + timedelta(seconds=session.duration_seconds),
                elapsed_seconds=0,
                remaining_seconds=session.duration_seconds,
            )
    return best


# ------------------------------------------------------------------- machine
class StudySessionMachine:
    """Reminds at the start, then holds the allow-list for the duration."""

    def __init__(
        self,
        db: Database,
        clock: Clock,
        *,
        policy: AllowlistPolicy | None = None,
        closer: ProcessCloser | None = None,
        notifier=None,
        probe: StudyActivityProbe | None = None,
        presence_seconds: int = 300,
        activity_flush_seconds: int = 15,
    ) -> None:
        self._db = db
        self._clock = clock
        self._policy = policy or AllowlistPolicy()
        self._closer = closer
        self._notifier = notifier
        self._probe = probe or StudyActivityProbe()
        self._presence = max(30, int(presence_seconds))
        self._flush_every = max(1, int(activity_flush_seconds))
        self._phase: SessionPhase | None = None  # None = nothing observed yet
        self._key: str | None = None
        self._totals = ActivityTotals()
        self._last_tick_mono: float | None = None
        self._last_flush_mono: float | None = None
        self._activity: StudyActivity | None = None
        self.last_error = ""

    def set_probe(self, probe: StudyActivityProbe) -> None:
        """Hand in the reader's probe once the Qt layer owns one."""
        self._probe = probe

    # ------------------------------------------------------------------ reads
    def sessions(self) -> list[StudySession]:
        return self._db.list_study_sessions(enabled_only=True)

    def current(self) -> ActiveSession | None:
        return active_session(self.sessions(), self._clock.local_now().astimezone())

    def upcoming(self) -> ActiveSession | None:
        return next_session(self.sessions(), self._clock.local_now().astimezone())

    # ------------------------------------------------------------------- tick
    def tick(self, snapshot: SystemSnapshot) -> StudyTick:
        now = self._clock.local_now().astimezone()
        active = active_session(self.sessions(), now)
        previous_phase = self._phase
        previous_key = self._key

        started_now = False
        ended_now = False
        if active is None:
            if previous_phase == SessionPhase.ACTIVE:
                ended_now = True
                self._flush_activity(force=True)
                self._audit("STUDY_SESSION_ENDED", "info",
                            f"{previous_key or 'session'} released")
                if self._closer is not None:
                    for pid in self._closer.pending():
                        self._closer.cancel(pid)
            self._phase = SessionPhase.IDLE
            self._key = None
            self._last_tick_mono = self._clock.mono()
            return StudyTick(phase=SessionPhase.IDLE, ended_now=ended_now)

        if previous_key != active.key:
            # A new sitting starts its own accounting; the previous one's
            # totals were flushed when it ended.
            self._totals = ActivityTotals()
            self._last_tick_mono = None
            self._last_flush_mono = None
        if previous_phase == SessionPhase.ACTIVE and previous_key != active.key:
            # One sitting gave way to another without a gap: release the first
            # before arming the second, so its reminder still belongs to it.
            ended_now = True
            self._audit("STUDY_SESSION_ENDED", "info",
                        f"{previous_key} replaced by {active.key}")
        if previous_phase != SessionPhase.ACTIVE:
            started_now = True
            self._audit(
                "STUDY_SESSION_STARTED", "info",
                f"{active.key} for {active.session.duration_seconds}s, "
                f"allowed: {', '.join(active.session.allowed_apps) or 'nothing'}",
            )
            # Adopted mid-session (agent restarted) means no reminder: the
            # moment it started has passed.
            if previous_phase is None and active.elapsed_seconds > 60:
                started_now = False
            if started_now:
                self._remind(active)

        self._phase = SessionPhase.ACTIVE
        self._key = active.key

        decision = self._policy.decide(snapshot, allowed_apps=active.session.allowed_apps)
        closed: list[int] = []
        if self._closer is not None and decision.pids_to_close:
            self._closer.request(0, active.session.subject, decision.pids_to_close,
                                 self._clock.mono())
        if self._closer is not None:
            for result in self._closer.poll(self._clock.mono()):
                if result.ok:
                    closed.append(result.pid)
                self._audit(
                    "STUDY_SESSION_CLOSE", "info" if result.ok else "warning",
                    f"{result.rule_name} pid={result.pid} {result.method}",
                )

        activity = self._classify(active, snapshot)
        self._account(active, activity)

        return StudyTick(
            phase=SessionPhase.ACTIVE,
            active=active,
            started_now=started_now,
            ended_now=ended_now,
            to_close=decision.to_close,
            protected=decision.protected,
            closed=tuple(closed),
            activity=activity,
            totals=self._totals,
        )

    # --------------------------------------------------------------- helpers
    def _classify(self, active: ActiveSession, snapshot: SystemSnapshot) -> StudyActivity:
        return classify(
            state=self._probe.snapshot(),
            expected_pdf=active.session.pdf_path,
            foreground_exe=snapshot.foreground_exe(),
            counted_apps=active.session.counted_apps,
            now_mono=self._clock.mono(),
            idle_seconds=snapshot.idle_seconds,
            presence_seconds=self._presence,
        )

    def _account(self, active: ActiveSession, activity: StudyActivity) -> None:
        """Add the elapsed tick to the sitting's totals, flushing now and then."""
        now = self._clock.mono()
        if self._last_tick_mono is not None:
            delta = int(max(0.0, now - self._last_tick_mono))
            if delta:
                self._totals = self._totals.add(activity, delta)
        self._last_tick_mono = now
        self._activity = activity
        if self._last_flush_mono is None:
            self._last_flush_mono = now
        if now - self._last_flush_mono >= self._flush_every:
            self._flush_activity()

    def _flush_activity(self, *, force: bool = False) -> None:
        if self._key is None:
            return
        try:
            self._db.set_study_activity(self._key, {
                "active_seconds": self._totals.active_seconds,
                "passive_seconds": self._totals.passive_seconds,
                "away_seconds": self._totals.away_seconds,
            })
            self._last_flush_mono = self._clock.mono()
        except Exception:  # noqa: BLE001 - accounting must not stop enforcement
            log.warning("Could not store the study activity totals.", exc_info=True)

    def _remind(self, active: ActiveSession) -> None:
        if self._notifier is None:
            return
        from app.i18n import tr
        from app.ui.viewmodel import format_duration

        try:
            self._notifier.notify(
                tr("study.reminder_title"),
                tr(
                    "study.reminder_body",
                    subject=active.session.subject,
                    duration=format_duration(active.session.duration_seconds),
                ),
                urgent=True,
            )
        except Exception:  # noqa: BLE001 - a failed toast must not stop the session
            log.warning("Could not deliver the study reminder.", exc_info=True)

    def _audit(self, kind: str, severity: str, detail: str) -> None:
        try:
            self._db.log_audit(kind, severity, detail)
        except Exception:  # noqa: BLE001 - audit must never break enforcement
            log.warning("Could not write the study audit row.", exc_info=True)
