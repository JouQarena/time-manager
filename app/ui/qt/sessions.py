"""The Study sessions screen: dated sittings, today first.

Everything shown here is computed in `app.ui.viewmodel.sessions_view`, which
is Qt-free and unit-tested: this file only paints rows and forwards the two
actions that need the agent (import a plan, delete a sitting). Nothing on this
screen changes a session behind the user's back; the importer reads the whole
file before it writes, and the page reports what it did.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.i18n import tr
from app.ui import viewmodel
from app.ui.qt.widgets import Chip, EmptyState, Panel, label


class SessionRowWidget(QFrame):
    """One sitting: when, what, how long, and what it allows."""

    delete_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SessionRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 6, 4, 6)
        row.setSpacing(10)

        self.time_label = label("", "CardTitle")
        self.time_label.setMinimumWidth(52)
        row.addWidget(self.time_label, 0, Qt.AlignTop)

        text = QVBoxLayout()
        text.setSpacing(2)
        self.name_label = label("", "CardTitle", wrap=True)
        self.detail_label = label("", "CardSub", wrap=True)
        self.focus_label = label("", "CardSub", wrap=True)
        self.focus_label.setToolTip(tr("study.focus_note"))
        text.addWidget(self.name_label)
        text.addWidget(self.detail_label)
        text.addWidget(self.focus_label)
        row.addLayout(text, 1)

        self.state_chip = Chip("", "ok")
        self.state_chip.setVisible(False)
        row.addWidget(self.state_chip, 0, Qt.AlignTop)

        self.delete_button = QPushButton(tr("study.delete"))
        self.delete_button.setObjectName("Ghost")
        self.delete_button.setCursor(Qt.PointingHandCursor)
        self.delete_button.clicked.connect(self._delete)
        row.addWidget(self.delete_button, 0, Qt.AlignTop)

        self._session_id: int | None = None

    def set_row(self, row: viewmodel.SessionRow) -> None:
        self._session_id = row.session_id
        self.time_label.setText(row.time_label)
        self.name_label.setText(row.subject)
        self.detail_label.setText(
            f"{row.name} · {row.duration_label} · {tr('study.allowed')}: {row.allowed_label}"
        )
        self.focus_label.setText(row.focus_label)
        self.focus_label.setVisible(bool(row.focus_label))
        self.focus_label.setToolTip(tr("study.focus_note"))
        self.state_chip.setVisible(row.active)
        if row.active:
            self.state_chip.setText(tr("study.now"))

    def _delete(self) -> None:
        if self._session_id is not None:
            self.delete_requested.emit(int(self._session_id))


class SessionsPage(QWidget):
    """The screen behind the sidebar's Study sessions item."""

    import_requested = Signal()
    delete_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 12)
        outer.setSpacing(12)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title_label = label(tr("study.title"), "Title")
        self.subtitle = label(tr("study.subtitle"), "Subtitle", wrap=True)
        titles.addWidget(self.title_label)
        titles.addWidget(self.subtitle)
        header.addLayout(titles, 1)
        self.count_label = label("", "CardSub")
        header.addWidget(self.count_label, 0, Qt.AlignTop)
        self.import_button = QPushButton(tr("study.import"))
        self.import_button.setCursor(Qt.PointingHandCursor)
        self.import_button.clicked.connect(self.import_requested.emit)
        header.addWidget(self.import_button, 0, Qt.AlignTop)
        outer.addLayout(header)

        self.banner = QFrame()
        self.banner.setObjectName("StudyBanner")
        banner_layout = QHBoxLayout(self.banner)
        banner_layout.setContentsMargins(12, 8, 12, 8)
        self.banner_label = label("", "CardTitle", wrap=True)
        banner_layout.addWidget(self.banner_label, 1)
        self.banner.setVisible(False)
        outer.addWidget(self.banner)

        # Shown only when this build cannot open the reader (for example a
        # packaged build missing QtPdf). It never blocks the rest of the page.
        self.reader_note = label("", "CardSub", wrap=True)
        self.reader_note.setObjectName("ReaderNote")
        self.reader_note.setVisible(False)
        outer.addWidget(self.reader_note)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        body = QWidget()
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(12)

        self.panels: dict[str, Panel] = {}
        self.rows: dict[str, list[SessionRowWidget]] = {}
        for key in ("today", "upcoming", "past"):
            panel = Panel(tr(f"study.group_{key}"))
            self.panels[key] = panel
            self.rows[key] = []
            self.body_layout.addWidget(panel)
        self.body_layout.addStretch(1)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)

        self.empty = EmptyState(tr("study.empty"), tr("study.import"))
        self.empty.setVisible(False)
        outer.addWidget(self.empty)

    # ------------------------------------------------------------------ paint
    def _rows_for(self, key: str, rows) -> None:
        panel = self.panels[key]
        existing = self.rows[key]
        # Reuse the widgets we already have; a plan of 92 sittings must not
        # rebuild a hundred widgets on every refresh tick.
        while len(existing) < len(rows):
            widget = SessionRowWidget()
            widget.delete_requested.connect(self.delete_requested.emit)
            panel.body.insertWidget(max(0, panel.body.count() - 1), widget)
            existing.append(widget)
        for widget, row in zip(existing, rows):
            widget.set_row(row)
            widget.setVisible(True)
        for widget in existing[len(rows):]:
            widget.setVisible(False)
        panel.setVisible(bool(rows))

    def refresh(self, snapshot, now=None) -> None:
        view = viewmodel.sessions_view(snapshot, now)
        self.count_label.setText(view.count_label)
        self._rows_for("today", view.today)
        self._rows_for("upcoming", view.upcoming)
        self._rows_for("past", view.past)
        banner_text = view.banner or view.next_label
        self.banner.setVisible(bool(banner_text))
        self.banner_label.setText(banner_text)
        self.banner.setProperty("role", "ok" if view.banner else "info")
        self.empty.setVisible(view.empty)

    def set_reader_note(self, text: str) -> None:
        """Say why the reader cannot open, or clear the note with ""."""
        self.reader_note.setText(text)
        self.reader_note.setVisible(bool(text))

    def retranslate(self) -> None:
        self.title_label.setText(tr("study.title"))
        self.subtitle.setText(tr("study.subtitle"))
        self.import_button.setText(tr("study.import"))
        for key, panel in self.panels.items():
            panel.title_label.setText(tr(f"study.group_{key}").upper())
        self.empty.set_texts(tr("study.empty"), tr("study.import"))
