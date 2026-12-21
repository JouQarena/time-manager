"""The allow-list policy and the study-session state machine."""

from datetime import datetime

import pytest

from app.core.clock import FakeClock
from app.core.enforcement.adapters import RecordingNotifier
from app.core.enforcement.closer import ProcessCloser
from app.core.monitoring.processes import ProcessInfo, SystemSnapshot
from app.core.study.models import StudySession
from app.core.study.policy import AllowlistPolicy
from app.core.study.runner import (
    SessionPhase,
    StudySessionMachine,
    active_session,
    next_session,
)
from app.database.db import Database


class FakeController:
    """Records closes instead of touching a real process."""

    def __init__(self) -> None:
        self.alive_pids = {10, 11, 12, 20}
        self.close_requests: list[int] = []
        self.forced: list[int] = []

    def alive(self, pid: int) -> bool:
        return pid in self.alive_pids

    def name_of(self, pid: int) -> str:
        return f"pid{pid}"

    def request_close(self, pid: int) -> bool:
        self.close_requests.append(pid)
        self.alive_pids.discard(pid)
        return True

    def force_close(self, pid: int) -> bool:
        self.forced.append(pid)
        self.alive_pids.discard(pid)
        return True


def session(**overrides):
    values = dict(
        date="2026-12-21",
        start_time="16:00",
        duration_seconds=3600,
        subject="منطق",
        name="منطق · صفحة 1 لصفحة 21",
        pdf_path="المنطق.pdf",
        allowed_apps=("timemanagertray.exe",),
        counted_apps=("timemanagertray.exe",),
    )
    values.update(overrides)
    return StudySession(**values)


def snapshot(*exes_with_pids):
    return SystemSnapshot(
        processes=tuple(ProcessInfo(pid=pid, exe=exe) for pid, exe in exes_with_pids)
    )


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "t.db").connect()
    yield d
    d.close()


# ------------------------------------------------------------------- policy
def test_policy_closes_everything_outside_the_list():
    policy = AllowlistPolicy(self_pid=999)
    decision = policy.decide(
        snapshot((10, "discord.exe"), (11, "timemanagertray.exe"), (12, "chrome.exe")),
        allowed_apps=("TimeManagerTray.exe",),
    )
    assert sorted(decision.pids_to_close) == [10, 12]
    assert [p.exe for p in decision.allowed_running] == ["timemanagertray.exe"]


def test_policy_never_touches_system_or_itself():
    policy = AllowlistPolicy(self_pid=20)
    decision = policy.decide(
        snapshot((4, "system"), (10, "explorer.exe"), (20, "python.exe")),
        allowed_apps=(),
    )
    assert decision.pids_to_close == ()
    reasons = {p.pid: why for p, why in decision.protected}
    assert "system" in reasons[4]
    assert "protected" in reasons[10]
    assert "Time Manager" in reasons[20]


def test_policy_extra_protected_and_always_allowed():
    policy = AllowlistPolicy(extra_protected=frozenset({"notepad.exe"}),
                             always_allowed=("reader.exe",))
    decision = policy.decide(
        snapshot((10, "notepad.exe"), (11, "reader.exe")),
        allowed_apps=(),
    )
    assert decision.pids_to_close == ()
    assert [p.exe for p in decision.allowed_running] == ["reader.exe"]


# ------------------------------------------------------------------ schedule
def test_active_session_window():
    plan = [session()]
    assert active_session(plan, datetime(2026, 12, 21, 15, 59).astimezone()) is None
    at_start = active_session(plan, datetime(2026, 12, 21, 16, 0).astimezone())
    assert at_start is not None and at_start.remaining_seconds == 3600
    mid = active_session(plan, datetime(2026, 12, 21, 16, 30).astimezone())
    assert mid.elapsed_seconds == 1800 and mid.remaining_seconds == 1800
    assert active_session(plan, datetime(2026, 12, 21, 17, 0).astimezone()) is None
    assert active_session(plan, datetime(2026, 12, 22, 16, 30).astimezone()) is None


def test_active_session_prefers_the_earlier_start_when_two_overlap():
    plan = [
        session(name="later", start_time="16:30"),
        session(name="earlier", start_time="16:00"),
    ]
    current = active_session(plan, datetime(2026, 12, 21, 16, 45).astimezone())
    assert current is not None and current.session.name == "earlier"


def test_next_session_is_the_nearest_future_one():
    plan = [session(date="2026-12-22", start_time="09:00"),
            session(date="2026-12-21", start_time="18:00")]
    upcoming = next_session(plan, datetime(2026, 12, 21, 12, 0).astimezone())
    assert upcoming is not None and upcoming.session.start_time == "18:00"
    assert next_session(plan, datetime(2026, 12, 23, 12, 0).astimezone()) is None


def test_disabled_session_never_runs():
    plan = [session(enabled=False)]
    assert active_session(plan, datetime(2026, 12, 21, 16, 30).astimezone()) is None


# ------------------------------------------------------------------- machine
def machine(db, clock, notifier=None, controller=None):
    return StudySessionMachine(
        db, clock,
        policy=AllowlistPolicy(self_pid=999),
        closer=ProcessCloser(controller or FakeController(), graceful_timeout=6.0),
        notifier=notifier,
        # These tests cover the closing path, which study sessions no longer
        # use by default (they cover the app instead); see the block tests.
        block_instead_of_close=False,
    )


def test_machine_reminds_once_then_holds_the_allowlist(db):
    db.add_study_session(session())
    clock = FakeClock(datetime(2026, 12, 21, 15, 59))
    notifier = RecordingNotifier()
    controller = FakeController()
    runner = machine(db, clock, notifier, controller)

    assert runner.tick(snapshot((10, "discord.exe"))).phase is SessionPhase.IDLE
    assert notifier.messages == []

    clock.advance(60)  # 16:00, the session starts
    tick = runner.tick(snapshot((10, "discord.exe"), (11, "timemanagertray.exe")))
    assert tick.phase is SessionPhase.ACTIVE
    assert tick.started_now is True
    assert len(notifier.messages) == 1
    assert "منطق" in notifier.messages[0][1]
    assert controller.close_requests == [10]

    clock.advance(60)  # a second tick must not remind again
    tick = runner.tick(snapshot((11, "timemanagertray.exe")))
    assert tick.started_now is False
    assert len(notifier.messages) == 1


def test_machine_releases_at_the_end(db):
    db.add_study_session(session())
    clock = FakeClock(datetime(2026, 12, 21, 16, 30))
    runner = machine(db, clock)
    runner.tick(snapshot())
    clock.advance(1800)  # 17:00, the session is over
    tick = runner.tick(snapshot((10, "discord.exe")))
    assert tick.phase is SessionPhase.IDLE
    assert tick.ended_now is True
    assert tick.to_close == ()


def test_adopted_mid_session_enforces_without_reminding(db):
    """A restart inside a session enforces it, but does not re-announce it."""
    db.add_study_session(session())
    clock = FakeClock(datetime(2026, 12, 21, 16, 40))
    notifier = RecordingNotifier()
    controller = FakeController()
    runner = machine(db, clock, notifier, controller)
    tick = runner.tick(snapshot((10, "discord.exe")))
    assert tick.phase is SessionPhase.ACTIVE
    assert tick.started_now is False
    assert notifier.messages == []
    assert controller.close_requests == [10]


def test_machine_writes_an_audit_trail(db):
    db.add_study_session(session())
    clock = FakeClock(datetime(2026, 12, 21, 16, 0))
    runner = machine(db, clock)
    runner.tick(snapshot())
    kinds = [row["kind"] for row in db.list_audit(limit=10)]
    assert "STUDY_SESSION_STARTED" in kinds


def test_machine_ignores_a_missing_session(db):
    clock = FakeClock(datetime(2026, 12, 21, 16, 0))
    runner = machine(db, clock)
    tick = runner.tick(snapshot((10, "discord.exe")))
    assert tick.phase is SessionPhase.IDLE
    assert tick.to_close == ()
