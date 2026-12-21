"""Phase 7: usage floors — DB rollback cannot buy free time for STRICT rules."""

import json
import logging
import os
import threading

import pytest

from app.core.clock import FakeClock
from app.core.rules.engine import ActivityInput, RuleEngine
from app.core.rules.models import Rule
from app.core.security.floor import UsageFloor, floor_path_for
from app.core.tracking.tracker import Tracker
from app.core.types import Action, Mode, RuleState, RuleType
from app.database.db import Database


@pytest.fixture()
def env(tmp_path):
    db = Database(tmp_path / "t.db").connect()
    clock = FakeClock()  # 2026-09-21 local
    floor = UsageFloor(tmp_path / "usage_floor.json", clock, db=db)
    yield db, clock, floor, tmp_path
    db.close()


def make_rule(db, mode=Mode.STRICT, **kw):
    base = dict(name="YouTube App", type=RuleType.APPLICATION, target="yt.exe",
                executable="yt.exe", daily_limit_seconds=120,
                warning_seconds=(60,), action=Action.CLOSE, mode=mode)
    base.update(kw)
    rid = db.add_rule(Rule(**base))
    return db.get_rule(rid)


DAY = "2026-09-21"


def test_strict_usage_is_clamped_to_the_floor(env):
    db, clock, floor, _ = env
    rule = make_rule(db, mode=Mode.STRICT)
    floor.observe(rule.id, DAY, 100)

    assert floor.raise_for(rule, DAY, 30) == 100   # rows erased -> floor wins
    assert floor.raise_for(rule, DAY, 100) == 100  # equal -> no finding
    assert floor.raise_for(rule, DAY, 150) == 150  # normal growth

    rows = db.list_audit(kind="USAGE_TAMPERED")
    assert len(rows) == 1  # deduped per rule/day despite repeated clamping
    assert rows[0]["severity"] == "critical"


def test_normal_rules_are_not_clamped(env):
    db, clock, floor, _ = env
    rule = make_rule(db, mode=Mode.NORMAL)
    floor.observe(rule.id, DAY, 100)
    assert floor.raise_for(rule, DAY, 5) == 5
    assert db.list_audit(kind="USAGE_TAMPERED") == []


def test_floor_is_per_day(env):
    db, clock, floor, _ = env
    rule = make_rule(db)
    floor.observe(rule.id, DAY, 100)
    assert floor.floor_for(rule.id, DAY) == 100
    assert floor.floor_for(rule.id, "2026-09-22") == 0  # midnight resets it
    floor.observe(rule.id, "2026-09-22", 7)
    assert floor.floor_for(rule.id, DAY) == 0  # old day dropped
    assert floor.floor_for(rule.id, "2026-09-22") == 7


def test_floor_survives_reload_and_never_lowers(env):
    db, clock, floor, tmp_path = env
    floor.observe(99, DAY, 42)
    clock.advance(10)
    floor.observe(99, DAY, 10)  # lower value must not lower the floor
    floor.flush()

    reloaded = UsageFloor(tmp_path / "usage_floor.json", clock, db=db)
    reloaded.load()
    assert reloaded.floor_for(99, DAY) == 42


def test_corrupt_floor_file_degrades_to_no_floors(env):
    db, clock, floor, tmp_path = env
    path = tmp_path / "usage_floor.json"
    path.write_text("{definitely not json", encoding="utf-8")
    fresh = UsageFloor(path, clock, db=db)
    fresh.load()  # must not raise
    assert fresh.floor_for(1, DAY) == 0


def test_floor_file_lives_outside_the_database(tmp_path):
    db_path = tmp_path / "timemanager.db"
    assert floor_path_for(db_path) == tmp_path / "timemanager.floor.json"
    assert floor_path_for(db_path) != db_path  # a sibling file, not the DB


def test_clock_regression_detection(tmp_path):
    clock = FakeClock()
    floor = UsageFloor(tmp_path / "f.json", clock)
    floor.observe(1, DAY, 10)
    floor.flush()

    assert floor.check_clock_regression() is None  # same instant
    clock.jump_wall(-30)  # small NTP-ish wobble inside tolerance (90 s)
    assert floor.check_clock_regression() is None
    clock.jump_wall(-3600)  # rolled back an hour: suspicious
    regressed = floor.check_clock_regression()
    assert regressed is not None and regressed > 3600


def test_engine_enforces_from_floor_after_db_rollback(env):
    """End-to-end: usage accrues, the DB is rolled back, the STRICT rule still
    sees its floor and stays enforced."""
    db, clock, floor, _ = env
    rule = make_rule(db, mode=Mode.STRICT, daily_limit_seconds=100)
    tracker = Tracker(db, clock)
    engine = RuleEngine(db, tracker, clock, floor=floor)

    on = {rule.id: ActivityInput(active=True)}
    engine.tick(on)
    for _ in range(30):  # 30 x 5s steps = 150s of real usage
        clock.advance(5)
        engine.tick(on)
    assert floor.floor_for(rule.id, DAY) == 150

    # The user stops the agent, zeroes today's usage in the DB, restarts.
    db.conn.execute("UPDATE daily_usage SET total_seconds=0 WHERE day=?", (DAY,))
    db.conn.commit()
    tracker2 = Tracker(db, clock)
    engine2 = RuleEngine(db, tracker2, clock, floor=floor)
    outcome = engine2.tick({rule.id: ActivityInput(active=False)})[0]

    assert outcome.today_used_seconds == 150  # floor, not the erased 0
    assert outcome.decision.new_state == RuleState.ENFORCED
    assert outcome.decision.reason.value == "DAILY_LIMIT_REACHED"
    assert db.list_audit(kind="USAGE_TAMPERED") != []


def test_tamper_check_is_non_mutating(env):
    db, clock, floor, _ = env
    rule = make_rule(db, mode=Mode.STRICT)
    floor.observe(rule.id, DAY, 80)
    alert = floor.tamper_check(rule, DAY, 10)
    assert alert is not None and alert.floor_seconds == 80
    assert alert.message.startswith(rule.name)
    assert db.list_audit(kind="USAGE_TAMPERED") == []  # check alone writes nothing
    assert floor.tamper_check(rule, DAY, 90) is None


# ------------------------------------------------------------- the write itself
def _arm(floor, path):
    """Make the next flush actually write.

    `observe()` persists on its own schedule, so by the time a test about the
    write itself calls `flush()` there may be nothing left to write and the call
    returns without touching the disk. These tests are about the write, so they
    say so instead of depending on when the last one happened.
    """
    path.unlink(missing_ok=True)
    floor._dirty = True


def test_a_flush_inside_a_flush_keeps_both_writes(env, monkeypatch, caplog):
    """Two flushes overlapping on the same floor used to share one temp file.

    The one that renamed it first won; the other then renamed a path that no
    longer existed, got FileNotFoundError, spent its three retries on a file
    that could never come back, and lost that write - visible only as a warning
    in the log. Each flush now writes its own temp file, so both land. The
    overlap is forced here, inside the outer replace, so the test does not
    depend on thread timing.
    """
    db, clock, floor, tmp_path = env
    rule = make_rule(db, mode=Mode.STRICT)
    floor.observe(rule.id, DAY, 100)

    _arm(floor, tmp_path / "usage_floor.json")
    real_replace = os.replace
    inner = {"ran": False}

    def replace_with_a_second_flush(src, dst):
        if not inner["ran"]:
            inner["ran"] = True
            floor.observe(rule.id, DAY, 150)   # a second writer, mid-write
            floor._dirty = True
            floor.flush()
        return real_replace(src, dst)

    monkeypatch.setattr("app.core.security.floor.os.replace", replace_with_a_second_flush)
    caplog.set_level(logging.WARNING)
    floor.flush()

    assert inner["ran"] is True
    assert not [record for record in caplog.records
                if "Could not persist the usage floor" in record.getMessage()]
    stored = json.loads((tmp_path / "usage_floor.json").read_text(encoding="utf-8"))
    assert stored["day"] == DAY
    # Whichever flush replaced the file last, what is on disk is one whole
    # payload - never a half-written one. (The last writer wins, and the outer
    # flush carries the older reading; the floor only ever rises, so the next
    # observe puts the higher number back.)
    assert stored["rules"][str(rule.id)] in (100, 150)


def test_many_flushes_at_once_all_land(env, caplog):
    """Real threads, no scheduling tricks: every flush succeeds, none is lost,
    and the file that is left is a complete payload."""
    db, clock, floor, tmp_path = env
    rule = make_rule(db, mode=Mode.STRICT)
    floor.observe(rule.id, DAY, 100)
    _arm(floor, tmp_path / "usage_floor.json")
    caplog.set_level(logging.WARNING)
    failures: list[BaseException] = []

    def flush_a_few_times():
        for _ in range(3):
            try:
                floor._dirty = True
                floor.flush()
            except BaseException as err:  # noqa: BLE001 - reported below
                failures.append(err)

    threads = [threading.Thread(target=flush_a_few_times) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert failures == []
    assert not [record for record in caplog.records
                if "Could not persist the usage floor" in record.getMessage()]
    stored = json.loads((tmp_path / "usage_floor.json").read_text(encoding="utf-8"))
    assert stored["day"] == DAY
    assert stored["rules"][str(rule.id)] == 100
    assert [path.name for path in tmp_path.glob("*.tmp")] == []


def test_a_flush_leaves_no_temp_file_behind(env):
    db, clock, floor, tmp_path = env
    rule = make_rule(db, mode=Mode.STRICT)
    floor.observe(rule.id, DAY, 100)
    _arm(floor, tmp_path / "usage_floor.json")
    floor.flush()
    assert (tmp_path / "usage_floor.json").is_file()
    leftovers = [path.name for path in tmp_path.iterdir() if path.suffix == ".tmp"]
    assert leftovers == []


def test_a_locked_replace_is_retried_and_then_succeeds(env, monkeypatch):
    """Windows: an AV scanner holds the file for a moment. The retry still
    covers that, on the flush's own temp file."""
    db, clock, floor, tmp_path = env
    rule = make_rule(db, mode=Mode.STRICT)
    floor.observe(rule.id, DAY, 100)

    _arm(floor, tmp_path / "usage_floor.json")
    real_replace = os.replace
    calls = {"count": 0}

    def locked_twice(src, dst):
        calls["count"] += 1
        if calls["count"] < 3:
            raise OSError(13, "the file is locked")
        return real_replace(src, dst)

    monkeypatch.setattr("app.core.security.floor.os.replace", locked_twice)
    floor.flush()
    assert calls["count"] == 3
    assert floor._dirty is False
    assert json.loads((tmp_path / "usage_floor.json").read_text(encoding="utf-8"))["day"] == DAY


def test_a_write_that_never_succeeds_keeps_the_floor_dirty_and_cleans_up(env, monkeypatch, caplog):
    """A failed flush is reported, not swallowed, and it leaves the floor dirty
    so the next tick writes again - without a temp file left on disk."""
    db, clock, floor, tmp_path = env
    rule = make_rule(db, mode=Mode.STRICT)
    floor.observe(rule.id, DAY, 100)

    def always_locked(src, dst):
        raise OSError(13, "the file is locked")

    _arm(floor, tmp_path / "usage_floor.json")
    monkeypatch.setattr("app.core.security.floor.os.replace", always_locked)
    caplog.set_level(logging.WARNING)
    floor.flush()

    assert floor._dirty is True                      # the next flush tries again
    assert "Could not persist the usage floor" in caplog.text
    assert not (tmp_path / "usage_floor.json").exists()
    assert [path.name for path in tmp_path.glob("*.tmp")] == []
