"""Focus signals: what the reader publishes, and what the monitor concludes.

The reader is a Qt window and the monitor is a worker thread, so they never
talk directly. The window publishes four facts into a probe and the monitor
reads them on its own tick:

    pdf_path            which document the window has open
    viewer_visible      the window is not hidden
    window_active       it is the focused window
    interaction_mono    the last mouse/key/touch event, on the monotonic clock

From those, plus the machine's idle counter and the foreground process, one
classification is derived per tick. These are activity signals, not a measure
of attention or comprehension, and the app says so where it shows them.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from enum import Enum

#: Input within this many seconds of now means "actively working in the reader".
ACTIVE_INPUT_WINDOW_SECONDS = 20
#: No input anywhere for this long means nobody is reading, however the window
#: looks. The old build used the same default.
DEFAULT_PRESENCE_SECONDS = 300


class StudyActivity(str, Enum):
    ACTIVE_STUDYING = "ACTIVE_STUDYING"
    PASSIVE_READING = "PASSIVE_READING"
    AWAY = "AWAY"


@dataclass(frozen=True)
class StudyUiState:
    pdf_path: str = ""
    viewer_visible: bool = False
    window_active: bool = False
    last_interaction_mono: float | None = None


class StudyActivityProbe:
    """Thread-safe handoff from the reader window to the monitor."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = StudyUiState()

    def update(
        self,
        *,
        pdf_path: str | None = None,
        viewer_visible: bool | None = None,
        window_active: bool | None = None,
        interaction_mono: float | None = None,
    ) -> None:
        with self._lock:
            state = self._state
            self._state = StudyUiState(
                pdf_path=state.pdf_path if pdf_path is None else str(pdf_path),
                viewer_visible=(
                    state.viewer_visible if viewer_visible is None else bool(viewer_visible)
                ),
                window_active=(
                    state.window_active if window_active is None else bool(window_active)
                ),
                last_interaction_mono=(
                    state.last_interaction_mono if interaction_mono is None
                    else float(interaction_mono)
                ),
            )

    def reset(self) -> None:
        with self._lock:
            self._state = StudyUiState()

    def snapshot(self) -> StudyUiState:
        with self._lock:
            return self._state


def classify(
    *,
    state: StudyUiState,
    expected_pdf: str,
    foreground_exe: str | None,
    counted_apps: tuple[str, ...] | list[str],
    now_mono: float,
    idle_seconds: float | None = None,
    presence_seconds: int = DEFAULT_PRESENCE_SECONDS,
    active_input_window_seconds: int = ACTIVE_INPUT_WINDOW_SECONDS,
) -> StudyActivity:
    """One tick's classification, from the reader's facts and the process table."""
    if idle_seconds is not None and idle_seconds >= presence_seconds:
        # A reader left open in front of an empty chair is not studying.
        return StudyActivity.AWAY

    visible = bool(state.viewer_visible and state.pdf_path == expected_pdf)
    if visible and state.window_active:
        last = state.last_interaction_mono
        if last is not None and 0 <= now_mono - last <= active_input_window_seconds:
            return StudyActivity.ACTIVE_STUDYING
        # A quiet foreground reader is still reading: low input alone is not
        # evidence that he stopped.
        return StudyActivity.PASSIVE_READING

    if foreground_exe and foreground_exe.lower() in {
        str(app).lower() for app in counted_apps
    }:
        return StudyActivity.PASSIVE_READING
    return StudyActivity.AWAY


@dataclass(frozen=True)
class ActivityTotals:
    """Seconds per classification for one sitting."""

    active_seconds: int = 0
    passive_seconds: int = 0
    away_seconds: int = 0

    def add(self, activity: StudyActivity, seconds: int) -> "ActivityTotals":
        seconds = max(0, int(seconds))
        if activity == StudyActivity.ACTIVE_STUDYING:
            return replace(self, active_seconds=self.active_seconds + seconds)
        if activity == StudyActivity.PASSIVE_READING:
            return replace(self, passive_seconds=self.passive_seconds + seconds)
        return replace(self, away_seconds=self.away_seconds + seconds)
