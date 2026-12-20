"""The study reader: opens the subject's file where he stopped.

One window, opened when a session starts and closed when it ends. It shows the
sitting (subject, time left), and it is the only place the app knows which page
he is on, so it reports that page back to the database as he moves.

Focus signals come from here too: whether the window is visible and active and
when he last touched it. The reader publishes only those facts, never the text
of the document, which is the same promise the old study build made.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer, Qt, Signal
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import QLabel, QMainWindow, QVBoxLayout, QWidget

from app.core.study.progress import opening_page
from app.i18n import tr
from app.ui.viewmodel import format_duration

log = logging.getLogger(__name__)


class StudyPdfWindow(QMainWindow):
    """A reader that remembers the page and reports focus, not content."""

    closed = Signal()

    def __init__(self, session, path: str, db, *, probe=None, parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.session = session
        self.path = str(Path(path).resolve())
        self._db = db
        self._probe = probe
        self._last_interaction: float | None = None
        self._page_saved = 0

        self.setWindowTitle(f"{session.subject} · {session.name}")
        self.resize(980, 760)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        self.status_label = QLabel("")
        self.status_label.setObjectName("CardSub")
        layout.addWidget(self.status_label)

        self.view = QPdfView()
        self.document = QPdfDocument(self)
        self.view.setDocument(self.document)
        layout.addWidget(self.view, 1)
        self.setCentralWidget(central)

        page = opening_page(session, db.get_study_page(self.path))
        self.document.load(self.path)
        self._jump(page)
        self._page_saved = page

        navigator = self.view.pageNavigator()
        navigator.currentPageChanged.connect(self._page_changed)

        for watched in (self.view, self.view.viewport()):
            watched.installEventFilter(self)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._publish)
        self._timer.start()

    # ------------------------------------------------------------------ pages
    def _jump(self, page: int) -> None:
        """Open at `page` (1-based), whatever the navigator's API is called.

        Qt 6.12's QPdfPageNavigator offers `jump(page, zoom)`; older bindings
        had `jumpToPage(page)`. Asking for the one that exists beats guessing
        and failing quietly, which is how a reader silently opens at page 1.
        """
        target = max(0, int(page) - 1)
        navigator = self.view.pageNavigator()
        try:
            if hasattr(navigator, "jumpToPage"):
                navigator.jumpToPage(target)
            elif hasattr(navigator, "jump"):
                from PySide6.QtCore import QPointF

                navigator.jump(target, QPointF(0.0, 0.0))
            else:  # pragma: no cover - no known Qt lacks both
                log.warning("This Qt build cannot jump to a page; opening at the start.")
        except Exception:  # noqa: BLE001 - a bad page must not break the window
            log.warning("Could not jump to page %s in %s", page, self.path, exc_info=True)

    def _page_changed(self, page: int) -> None:
        """Remember the page he reached (0-based from Qt, 1-based in the DB)."""
        number = int(page) + 1
        if number == self._page_saved:
            return
        self._page_saved = number
        try:
            self._db.set_study_page(self.path, self.session.subject, number)
        except Exception:  # noqa: BLE001 - never interrupt reading for a write
            log.warning("Could not remember the page.", exc_info=True)

    def current_page(self) -> int:
        return int(self.view.pageNavigator().currentPage()) + 1

    # ------------------------------------------------------------------ focus
    def eventFilter(self, watched, event):  # noqa: N802 - Qt API
        if event.type() in {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.MouseMove,
            QEvent.Type.Wheel,
            QEvent.Type.KeyPress,
            QEvent.Type.TouchBegin,
        }:
            self._last_interaction = self._mono()
            self._publish()
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        QTimer.singleShot(0, self._publish)

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            self._publish()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._timer.stop()
        if self._probe is not None:
            self._probe.update(viewer_visible=False, window_active=False)
        self._page_changed(self.current_page() - 1)
        self.closed.emit()
        super().closeEvent(event)

    # --------------------------------------------------------------- helpers
    @staticmethod
    def _mono() -> float:
        import time

        return time.monotonic()

    def _publish(self) -> None:
        if self._probe is not None:
            self._probe.update(
                pdf_path=self.path,
                viewer_visible=not self.isHidden(),
                window_active=self.isActiveWindow(),
                interaction_mono=self._last_interaction,
            )

    def set_remaining(self, remaining_seconds: int) -> None:
        self.status_label.setText(
            f"{tr('study.left', duration=format_duration(remaining_seconds))} · "
            f"{tr('study.col_subject')}: {self.session.subject}"
        )
