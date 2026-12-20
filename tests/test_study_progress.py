"""Page memory, file resolution, focus classification and the sound library."""

import pytest

from app.core.study.activity import (
    ActivityTotals,
    StudyActivity,
    StudyActivityProbe,
    StudyUiState,
    classify,
)
from app.core.study.models import StudySession
from app.core.study.progress import (
    PageRange,
    opening_page,
    parse_page_range,
    resolve_session_file,
)
from app.core.study.sounds import SoundLibrary
from app.database.db import Database


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "t.db").connect()
    yield d
    d.close()


def session(**overrides):
    values = dict(
        date="2026-12-21",
        start_time="16:00",
        duration_seconds=3600,
        subject="فلسفة عامة",
        name="فلسفة عامة · صفحة 29 لصفحة 56 — الثلاثاء 22 ديسمبر",
        pdf_path="فلسفة-عامة.pdf",
        allowed_apps=("timemanagertray.exe",),
        counted_apps=("timemanagertray.exe",),
    )
    values.update(overrides)
    return StudySession(**values)


# --------------------------------------------------------------------- pages
def test_reads_the_page_range_his_plan_carries():
    assert parse_page_range("فلسفة عامة · صفحة 29 لصفحة 56 — الثلاثاء 22 ديسمبر") == \
        PageRange(first=29, last=56)
    assert parse_page_range("فقه · صفحة 1 لصفحة 15") == PageRange(first=1, last=15)
    assert parse_page_range("logic, page 12 to 30") == PageRange(first=12, last=30)


def test_a_review_sitting_carries_no_range():
    assert parse_page_range("مراجعة كتاب علوم القرآن — السبت 16 يناير") is None
    assert parse_page_range("") is None


def test_the_stored_page_beats_the_plan():
    plan = session()
    assert opening_page(plan, None) == 29
    assert opening_page(plan, 41) == 41
    assert opening_page(session(name="review"), None) == 1


def test_page_memory_round_trip(db):
    assert db.get_study_page("المنطق.pdf") is None
    db.set_study_page("المنطق.pdf", "منطق", 12)
    assert db.get_study_page("المنطق.pdf") == 12
    db.set_study_page("المنطق.pdf", "منطق", 13)
    assert db.get_study_page("المنطق.pdf") == 13
    with pytest.raises(Exception):
        db.set_study_page("المنطق.pdf", "منطق", 0)


# --------------------------------------------------------------------- files
def test_a_bare_filename_is_not_guessed(db, tmp_path):
    """The plan carries a name, not a path: nothing is opened until he says where."""
    assert resolve_session_file(session(), db) is None


def test_his_answer_is_remembered_per_subject(db, tmp_path):
    book = tmp_path / "logic.pdf"
    book.write_bytes(b"%PDF-1.4\n")
    db.set_study_file("فلسفة عامة", str(book), "فلسفة-عامة.pdf")
    assert resolve_session_file(session(), db) == str(book)
    # A later sitting on the same subject reuses the answer without asking.
    later = session(name="فلسفة عامة · صفحة 57 لصفحة 80", date="2026-12-23")
    assert resolve_session_file(later, db) == str(book)


def test_a_stored_path_that_vanished_falls_back_to_asking(db, tmp_path):
    db.set_study_file("فلسفة عامة", str(tmp_path / "gone.pdf"), "فلسفة-عامة.pdf")
    assert resolve_session_file(session(), db) is None


# -------------------------------------------------------------------- focus
def test_probe_keeps_the_last_known_facts():
    probe = StudyActivityProbe()
    probe.update(pdf_path="a.pdf", viewer_visible=True, window_active=True,
                 interaction_mono=100.0)
    probe.update(window_active=False)
    state = probe.snapshot()
    assert (state.pdf_path, state.viewer_visible, state.window_active) == \
        ("a.pdf", True, False)
    assert state.last_interaction_mono == 100.0


def test_recent_input_in_the_reader_is_active_studying():
    state = StudyUiState(pdf_path="a.pdf", viewer_visible=True, window_active=True,
                         last_interaction_mono=95.0)
    assert classify(state=state, expected_pdf="a.pdf", foreground_exe="python.exe",
                    counted_apps=(), now_mono=100.0) is StudyActivity.ACTIVE_STUDYING


def test_a_quiet_reader_is_still_reading():
    state = StudyUiState(pdf_path="a.pdf", viewer_visible=True, window_active=True,
                         last_interaction_mono=10.0)
    assert classify(state=state, expected_pdf="a.pdf", foreground_exe="python.exe",
                    counted_apps=(), now_mono=100.0) is StudyActivity.PASSIVE_READING


def test_another_window_in_front_is_away():
    state = StudyUiState(pdf_path="a.pdf", viewer_visible=True, window_active=False)
    assert classify(state=state, expected_pdf="a.pdf", foreground_exe="discord.exe",
                    counted_apps=(), now_mono=100.0) is StudyActivity.AWAY


def test_a_counted_app_counts_as_reading():
    state = StudyUiState()
    assert classify(state=state, expected_pdf="a.pdf", foreground_exe="notepad.exe",
                    counted_apps=("notepad.exe",), now_mono=100.0) is \
        StudyActivity.PASSIVE_READING


def test_nobody_at_the_machine_is_away_even_with_the_reader_open():
    state = StudyUiState(pdf_path="a.pdf", viewer_visible=True, window_active=True,
                         last_interaction_mono=99.0)
    assert classify(state=state, expected_pdf="a.pdf", foreground_exe="python.exe",
                    counted_apps=(), now_mono=400.0, idle_seconds=310) is \
        StudyActivity.AWAY


def test_totals_add_up_per_classification():
    totals = ActivityTotals().add(StudyActivity.ACTIVE_STUDYING, 10)
    totals = totals.add(StudyActivity.PASSIVE_READING, 5).add(StudyActivity.AWAY, 2)
    assert (totals.active_seconds, totals.passive_seconds, totals.away_seconds) == (10, 5, 2)


def test_activity_totals_persist(db):
    assert db.get_study_activity("k")["active_seconds"] == 0
    db.set_study_activity("k", {"active_seconds": 60, "passive_seconds": 5, "away_seconds": 1})
    assert db.get_study_activity("k") == {
        "active_seconds": 60, "passive_seconds": 5, "away_seconds": 1,
    }


# -------------------------------------------------------------------- sound
def test_the_library_copies_and_deduplicates(tmp_path):
    source = tmp_path / "rain.mp3"
    source.write_bytes(b"ID3" + b"0" * 100)
    library = SoundLibrary(tmp_path / "sound-library")
    stored, sha = library.import_sound(source)
    assert stored.is_file() and stored.parent == library.root
    again, sha2 = library.import_sound(source)
    assert again == stored and sha2 == sha
    source.unlink()  # the original may move or disappear
    assert stored.is_file()


def test_the_library_refuses_what_is_not_audio(tmp_path):
    library = SoundLibrary(tmp_path / "sound-library")
    notes = tmp_path / "notes.txt"
    notes.write_text("hello")
    with pytest.raises(ValueError):
        library.import_sound(notes)
    empty = tmp_path / "silence.mp3"
    empty.write_bytes(b"")
    with pytest.raises(ValueError):
        library.import_sound(empty)


def test_silence_is_the_default_and_a_picked_sound_is_remembered(tmp_path):
    from app.core.study.sounds import SETTING_KEY

    db = Database(tmp_path / "t.db").connect()
    try:
        assert db.get_setting(SETTING_KEY, "") == ""
        source = tmp_path / "rain.mp3"
        source.write_bytes(b"ID3" + b"0" * 100)
        stored, _sha = SoundLibrary(tmp_path / "lib").import_sound(source)
        db.set_setting(SETTING_KEY, str(stored))
        assert db.get_setting(SETTING_KEY, "") == str(stored)
    finally:
        db.close()


# ------------------------------------------------------------ built-in sound
def test_the_built_in_rain_ships_with_the_app():
    import wave

    from app.core.study.sounds import builtin_sound_path

    path = builtin_sound_path()
    assert path.is_file(), "the packaged build needs assets/rain-loop.wav"
    with wave.open(str(path)) as handle:
        assert handle.getnchannels() == 1
        assert handle.getframerate() == 48000
        assert handle.getsampwidth() == 2
        # 76.776 s: the crossfaded loop, not the 80.776 s source.
        assert handle.getnframes() == 3685248


def test_the_loop_point_does_not_click():
    """The seam must be smoother than the signal's own adjacent-sample steps."""
    import statistics
    import struct
    import wave

    from app.core.study.sounds import builtin_sound_path

    with wave.open(str(builtin_sound_path())) as handle:
        total = handle.getnframes()
        handle.setpos(total - 400)
        tail = struct.unpack("<400h", handle.readframes(400))
        handle.setpos(0)
        head = struct.unpack("<400h", handle.readframes(400))
    seam = abs(head[0] - tail[-1])
    typical_step = statistics.mean(abs(a - b) for a, b in zip(tail, tail[1:]))
    assert seam <= max(400, typical_step * 2), f"seam {seam} vs step {typical_step}"


def test_a_session_plays_the_built_in_rain_without_choosing_anything(tmp_path):
    from app.core.study.sounds import builtin_sound_path

    db = Database(tmp_path / "t.db").connect()
    try:
        assert db.get_setting("study_sound_enabled", True) is True
        assert db.get_setting("study_sound_path", "") == ""
        assert builtin_sound_path().is_file()
    finally:
        db.close()


def test_silence_sticks_and_the_built_in_can_come_back(tmp_path):
    from app.core.study.sounds import ENABLED_KEY, SETTING_KEY

    db = Database(tmp_path / "t.db").connect()
    try:
        db.set_setting(ENABLED_KEY, False)            # he unticked the box
        assert db.get_setting(ENABLED_KEY, True) is False
        db.set_setting(SETTING_KEY, "/tmp/mine.mp3")  # his own file
        db.set_setting(ENABLED_KEY, True)
        assert db.get_setting(SETTING_KEY, "") == "/tmp/mine.mp3"
        db.set_setting(SETTING_KEY, "")               # back to the built-in
        assert db.get_setting(SETTING_KEY, "") == ""
    finally:
        db.close()
