"""The study sessions screen: grouping (today first) and the real widgets."""

import os
from datetime import datetime

import pytest

from app.service import Snapshot
from app.ui import viewmodel

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def item(**overrides):
    values = {
        "id": 1,
        "date": "2026-12-21",
        "start_time": "16:00",
        "duration_seconds": 3600,
        "subject": "منطق",
        "name": "منطق · صفحة 1 لصفحة 21",
        "pdf_path": "المنطق.pdf",
        "allowed_apps": ["timemanagertray.exe"],
        "counted_apps": ["timemanagertray.exe"],
        "enabled": True,
    }
    values.update(overrides)
    return values


NOW = datetime(2026, 12, 21, 15, 0).astimezone()


def test_today_comes_first_then_upcoming_then_finished():
    snapshot = Snapshot(study_sessions=[
        item(id=1, date="2026-12-20", start_time="09:00"),
        item(id=2, date="2026-12-21", start_time="16:00"),
        item(id=3, date="2026-12-23", start_time="10:00"),
    ], study_count=3)
    view = viewmodel.sessions_view(snapshot, NOW)
    assert [row.session_id for row in view.today] == [2]
    assert [row.session_id for row in view.upcoming] == [3]
    assert [row.session_id for row in view.past] == [1]
    assert view.count_label.endswith("3 scheduled")


def test_a_finished_sitting_today_moves_to_history():
    snapshot = Snapshot(study_sessions=[
        item(id=1, start_time="08:00", duration_seconds=1800),
        item(id=2, start_time="16:00"),
    ], study_count=2)
    view = viewmodel.sessions_view(snapshot, NOW)
    assert [row.session_id for row in view.today] == [2]
    assert [row.session_id for row in view.past] == [1]


def test_active_session_gets_the_banner_and_the_chip():
    snapshot = Snapshot(
        study_sessions=[item(id=1)],
        study_count=1,
        study_active={**item(id=1), "remaining_seconds": 1200,
                      "ends_at": "2026-12-21T17:00:00+02:00", "elapsed_seconds": 2400},
    )
    view = viewmodel.sessions_view(snapshot, datetime(2026, 12, 21, 16, 40).astimezone())
    assert view.today[0].active is True
    assert "منطق" in view.banner and "20m" in view.banner


def test_next_sitting_is_named_when_nothing_runs():
    snapshot = Snapshot(
        study_sessions=[item(id=1, date="2026-12-22", start_time="09:00")],
        study_count=1,
        study_next=item(id=1, date="2026-12-22", start_time="09:00"),
    )
    view = viewmodel.sessions_view(snapshot, NOW)
    assert view.banner == ""
    assert "منطق" in view.next_label and "09:00" in view.next_label


def test_empty_plan_reads_as_empty():
    view = viewmodel.sessions_view(Snapshot(), NOW)
    assert view.empty is True
    assert view.banner == "" and view.next_label == ""


def test_every_study_string_exists_in_both_languages():
    from app.i18n import EN, AR

    keys = {key for key in EN if key.startswith("study.") or key == "nav.sessions"}
    assert keys
    assert not (keys - set(AR))


def test_the_screen_renders_and_switches_language(qapp):
    pytest.importorskip("PySide6", reason="PySide6 is optional (GUI extra)")
    from app.i18n import set_language
    from app.ui.qt.sessions import SessionsPage

    page = SessionsPage()
    snapshot = Snapshot(study_sessions=[
        item(id=1, date="2026-12-20"),
        item(id=2, date="2026-12-21", start_time="16:00"),
        item(id=3, date="2026-12-23"),
    ], study_count=3)
    page.refresh(snapshot, NOW)
    assert page.rows["today"][0].name_label.text() == "منطق"
    assert page.empty.isHidden() is True

    page.refresh(Snapshot(), NOW)
    assert page.empty.isHidden() is False

    try:
        set_language("ar")
        page.retranslate()
        assert page.title_label.text() == "جلسات المذاكرة"
    finally:
        set_language("en")


def test_main_window_nav_opens_the_sessions_screen(qapp):
    pytest.importorskip("PySide6", reason="PySide6 is optional (GUI extra)")
    from app.ui.qt.demo import demo_service
    from app.ui.qt.main_window import MainWindow

    service = demo_service()
    service.start()
    try:
        window = MainWindow(service)
        window._select_nav("sessions")
        assert window.pages.currentWidget() is window.sessions
        assert window.nav_sessions.isChecked() is True
        window._select_nav("reports")
        assert window.nav_sessions.isChecked() is False
    finally:
        service.stop(backup=False)
