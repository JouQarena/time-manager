"""Weekly limits: the schema change, the rolling window, and enforcement.

A weekly limit is a rolling seven days: the six stored days before today plus
today's live total. It is only shipped because it actually enforces: the
column, the migration, the engine's window, the state machine's verdict and
the rule editor are all covered here.
"""

from datetime import datetime

import pytest

from app.core.enforcement import state_machine as sm
from app.core.rules.engine import ActivityInput, RuleEngine
from app.core.types import Action, LimitReason, Mode, RuleState, RuleType
from app.database.db import SCHEMA_VERSION, Database


def weekly_rule(limit: int | None = 10 * 3600, *, daily: int | None = None, **kw):
    from app.core.rules.models import Rule

    rule = Rule(
        name="YouTube", type=RuleType.WEBSITE, target="youtube.com",
        domain="youtube.com", daily_limit_seconds=daily,
        weekly_limit_seconds=limit, warning_seconds=(600,),
        action=Action.BLOCK, mode=Mode.NORMAL, **kw,
    )
    return rule


# ------------------------------------------------------------------- model
def test_a_weekly_limit_alone_is_a_valid_rule():
    rule = weekly_rule(daily=None)
    assert rule.weekly_limit_seconds == 10 * 3600
    assert rule.to_row()["weekly_limit_seconds"] == 10 * 3600


def test_a_weekly_limit_must_fit_in_a_week():
    with pytest.raises(ValueError):
        weekly_rule(limit=7 * 24 * 3600 + 1)
    with pytest.raises(ValueError):
        weekly_rule(limit=0)


def test_a_rule_still_needs_some_limit():
    with pytest.raises(ValueError, match="weekly"):
        weekly_rule(limit=None, daily=None)


# --------------------------------------------------------------- migration
def test_the_rules_table_migrates_from_v3_without_losing_rows(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
        INSERT INTO schema_version VALUES (3, '2026-09-01T00:00:00+00:00');
        CREATE TABLE rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, type TEXT NOT NULL,
            target TEXT NOT NULL, executable TEXT NULL,
            extra_executables TEXT NOT NULL DEFAULT '[]', domain TEXT NULL,
            daily_limit_seconds INTEGER NULL, session_limit_seconds INTEGER NULL,
            warning_seconds TEXT NOT NULL DEFAULT '[600,300,60]', action TEXT NOT NULL,
            mode TEXT NOT NULL, schedule TEXT NULL, enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            CHECK (daily_limit_seconds IS NOT NULL OR session_limit_seconds IS NOT NULL)
        );
        INSERT INTO rules (name, type, target, domain, daily_limit_seconds, warning_seconds,
                           action, mode, enabled, created_at, updated_at)
        VALUES ('YouTube', 'WEBSITE', 'youtube.com', 'youtube.com', 1800, '[300]',
                'BLOCK', 'NORMAL', 1, '2026-09-01', '2026-09-01');
        """
    )
    conn.commit()
    conn.close()

    db = Database(path).connect()
    try:
        rows = db.list_rules()
        assert len(rows) == 1 and rows[0].name == "YouTube"
        assert rows[0].weekly_limit_seconds is None
        assert db.conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == SCHEMA_VERSION
        # The relaxed CHECK is the point of the rebuild: a weekly-only rule fits.
        rule = weekly_rule(daily=None)
        rule_id = db.add_rule(rule)
        assert db.get_rule(rule_id).weekly_limit_seconds == 10 * 3600
    finally:
        db.close()


def test_a_fresh_database_needs_no_migration(tmp_path):
    db = Database(tmp_path / "new.db").connect()
    try:
        columns = {row["name"] for row in db.conn.execute("PRAGMA table_info(rules)")}
        assert "weekly_limit_seconds" in columns
        rule_id = db.add_rule(weekly_rule(daily=None))
        assert db.get_rule(rule_id).weekly_limit_seconds == 10 * 3600
    finally:
        db.close()


# ------------------------------------------------------------ state machine
def _tick(rule, **kw):
    base = dict(rule=rule, today_used_seconds=0, session_used_seconds=0,
                target_active_now=True, in_game_session=None)
    base.update(kw)
    return sm.tick(sm.TickInput(**base))


def test_the_week_limit_is_a_reason_of_its_own():
    rule = weekly_rule(daily=None)
    decision = _tick(rule, week_used_seconds=10 * 3600)
    assert decision.new_state == RuleState.ENFORCED
    assert decision.reason == LimitReason.WEEKLY_LIMIT_REACHED
    assert decision.action_to_execute == "BLOCK_WEBSITE"
    assert "weekly" in decision.user_message.lower()
    assert decision.remaining_week == 0


def test_the_week_limit_counts_the_whole_window_not_just_today():
    rule = weekly_rule(daily=3600)
    # Today is light; the week is spent. That still blocks.
    decision = _tick(rule, today_used_seconds=60, week_used_seconds=10 * 3600)
    assert decision.reason == LimitReason.WEEKLY_LIMIT_REACHED
    assert decision.remaining_today == 3600 - 60
    assert decision.remaining_week == 0


def test_a_weekly_rule_warns_before_it_blocks():
    rule = weekly_rule(daily=None)
    decision = _tick(rule, week_used_seconds=10 * 3600 - 300)
    assert decision.new_state == RuleState.WARNING
    assert decision.warnings_to_fire == (600,)
    assert decision.remaining_week == 300


def test_a_rule_without_a_weekly_limit_ignores_the_window():
    rule = weekly_rule(limit=None, daily=3600)
    decision = _tick(rule, today_used_seconds=0, week_used_seconds=99 * 3600)
    assert decision.reason == LimitReason.NONE
    assert decision.remaining_week is None


# ------------------------------------------------------------------ engine
class FakeTracker:
    """The engine's view of the tracker: today's exact total, nothing else."""

    def __init__(self, db):
        self.db = db
        self.today = 0

    def poll(self, effective):
        from app.core.tracking.tracker import TrackInfo

        return {rule_id: TrackInfo(rule_id=rule_id,
                                   tracked_active=effective[rule_id].active,
                                   session_id=None, session_seconds=0, day="",
                                   attributed_seconds=0)
                for rule_id in effective}

    def today_total(self, rule_id, day):
        return self.today

    def session_seconds(self, rule_id):
        return 0

    def close_rule(self, rule_id):
        return False


@pytest.fixture()
def engine_env(tmp_path):
    from app.core.clock import FakeClock

    db = Database(tmp_path / "w.db").connect()
    rule = weekly_rule(daily=None)
    rule_id = db.add_rule(rule)
    tracker = FakeTracker(db)
    clock = FakeClock()
    clock.set_wall(datetime(2026, 9, 21, 15, 0))
    engine = RuleEngine(db, tracker, clock)
    yield db, rule_id, engine, tracker
    db.close()


def test_the_engine_adds_six_stored_days_to_today(engine_env):
    db, rule_id, engine, tracker = engine_env
    for day, seconds in (("2026-09-15", 3600), ("2026-09-18", 3600),
                         ("2026-09-20", 3600)):
        db.add_daily(rule_id, day, seconds)
    db.add_daily(rule_id, "2026-09-14", 99 * 3600)  # outside the window
    tracker.today = 3600

    outcomes = engine.tick({rule_id: ActivityInput(active=True)})
    assert outcomes[0].week_used_seconds == 4 * 3600


def test_a_spent_week_blocks_even_on_a_fresh_day(engine_env):
    db, rule_id, engine, tracker = engine_env
    db.add_daily(rule_id, "2026-09-20", 10 * 3600)
    tracker.today = 0

    outcomes = engine.tick({rule_id: ActivityInput(active=True)})
    assert outcomes[0].decision.reason == LimitReason.WEEKLY_LIMIT_REACHED
    assert outcomes[0].decision.new_state == RuleState.ENFORCED
    assert db.get_state(rule_id)[1] == RuleState.ENFORCED


def test_the_window_rolls_forward_with_the_calendar(engine_env):
    db, rule_id, engine, tracker = engine_env
    tracker.today = 0
    # 2026-09-15 is the first day of the window on 09-21, and drops out of it
    # once the clock reaches 09-22: the limit follows the calendar, not a reset.
    db.add_daily(rule_id, "2026-09-15", 10 * 3600)
    first = engine.tick({rule_id: ActivityInput(active=True)})
    assert first[0].week_used_seconds == 10 * 3600
    assert first[0].decision.reason == LimitReason.WEEKLY_LIMIT_REACHED

    engine._clock.set_wall(datetime(2026, 9, 22, 15, 0))  # noqa: SLF001
    later = engine.tick({rule_id: ActivityInput(active=True)})
    assert later[0].week_used_seconds == 0
    assert later[0].decision.reason == LimitReason.NONE


# ----------------------------------------------------------------- the UI
def test_the_card_and_the_report_show_the_week_when_there_is_one(qapp):
    from app.service import RuleStatus, Snapshot
    from app.ui import viewmodel as vm

    rule = weekly_rule(daily=3600)
    rule.id = 7
    snapshot = Snapshot(
        day="2026-09-21",
        rules=[RuleStatus(rule=rule, used_seconds=600, session_seconds=0,
                          state=RuleState.NORMAL, remaining_today=3000,
                          remaining_session=None, remaining_week=10 * 3600 - 7200)],
        usage_week={7: 7200},
    )
    row = vm.rule_rows(snapshot)[0]
    assert row.week_text == "2h of 10h this week"
    report = vm.report_rows(snapshot)[0]
    assert report.week_text == "2h of 10h"


def test_a_rule_without_a_weekly_limit_has_no_week_line(qapp):
    from app.service import RuleStatus, Snapshot
    from app.ui import viewmodel as vm

    rule = weekly_rule(limit=None, daily=3600)
    rule.id = 8
    snapshot = Snapshot(day="2026-09-21",
                        rules=[RuleStatus(rule=rule, used_seconds=60, session_seconds=0,
                                          state=RuleState.NORMAL, remaining_today=3540,
                                          remaining_session=None)])
    assert vm.rule_rows(snapshot)[0].week_text == ""


def test_the_rule_editor_round_trips_a_weekly_limit(qapp):
    from app.ui.qt.rule_editor import RuleDialog

    dialog = RuleDialog(None)
    dialog.name.setText("YouTube")
    dialog.type_combo.setCurrentIndex(
        [dialog.type_combo.itemData(i) for i in range(dialog.type_combo.count())].index(
            RuleType.WEBSITE
        )
    )
    dialog.target.setText("youtube.com")
    dialog.daily_enabled.setChecked(False)
    dialog.weekly_enabled.setChecked(True)
    dialog.weekly_hours.setValue(12)
    rule = dialog.rule()
    assert rule.weekly_limit_seconds == 12 * 3600
    assert rule.daily_limit_seconds is None

    dialog.weekly_enabled.setChecked(False)
    with pytest.raises(ValueError):
        dialog.rule()  # no limit at all is refused
    dialog.close()


def test_the_browser_payload_carries_the_week(qapp, tmp_path):
    from app.core.clock import FakeClock
    from app.ipc.bridge import AgentBridge

    db = Database(tmp_path / "bridge.db").connect()
    try:
        rule_id = db.add_rule(weekly_rule(daily=None))
        db.add_daily(rule_id, "2026-09-20", 9 * 3600)
        clock = FakeClock()
        clock.set_wall(datetime(2026, 9, 21, 15, 0))
        bridge = AgentBridge(db=db, clock=clock, token="t" * 64)
        payload = bridge.rule_status(db.get_rule(rule_id))
        assert payload["weekly_limit_seconds"] == 10 * 3600
        assert payload["weekly_used_seconds"] == 9 * 3600
        assert payload["weekly_remaining_seconds"] == 3600
        assert payload["blocked"] is False

        # A spent week blocks the site even though today is untouched.
        db.add_daily(rule_id, "2026-09-19", 2 * 3600)
        spent = bridge.rule_status(db.get_rule(rule_id))
        assert spent["blocked"] is True
        assert spent["reason"] == "WEEKLY_LIMIT_REACHED"
    finally:
        db.close()
