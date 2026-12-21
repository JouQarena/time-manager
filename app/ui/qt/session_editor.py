"""Editing one sitting: the dialog he opens from the sessions screen.

Everything here is his to change except the date and the subject: the subject
names the file he reads, and the date is the plan's shape. The row keeps its id
and its plan fingerprint, so an edit is a change to the same sitting, and the
screen can say it no longer matches the plan.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core.study.models import StudySession
from app.i18n import tr
from app.ui.qt.widgets import plain_field


class SessionEditDialog(QDialog):
    """Time, length, name and allowed apps of one imported sitting."""

    def __init__(
        self,
        session: StudySession,
        on_save: Callable[[dict], list[str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("study.edit_title"))
        self._session = session
        self._on_save = on_save
        self.problems: list[str] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(10)
        form = QFormLayout()
        form.setSpacing(8)

        self.subject_label = QLabel()
        form.addRow(tr("study.edit_subject"), self.subject_label)

        # A plain text field, not a clock widget: a QTimeEdit inside an Arabic
        # window draws its segments right to left, so 16:20 came out as 20:16.
        # The service validates the value and refuses nonsense with a reason.
        self.time = QLineEdit(session.start_time)
        self.time.setLayoutDirection(Qt.LeftToRight)
        self.time.setPlaceholderText("HH:MM")
        self.time.setMaximumWidth(96)
        self._time_label = QLabel()
        form.addRow(self._time_label, self.time)

        self.duration = plain_field(QSpinBox())
        self.duration.setRange(1, 24 * 60)
        self.duration.setValue(max(1, session.duration_seconds // 60))
        self._duration_label = QLabel()
        form.addRow(self._duration_label, self.duration)

        self.name = QLineEdit(session.name)
        self._name_label = QLabel()
        form.addRow(self._name_label, self.name)

        self.allowed = QLineEdit(", ".join(session.allowed_apps))
        self._allowed_label = QLabel()
        form.addRow(self._allowed_label, self.allowed)

        outer.addLayout(form)

        self.note = QLabel()
        self.note.setObjectName("Hint")
        self.note.setWordWrap(True)
        outer.addWidget(self.note)

        self.message = QLabel()
        self.message.setObjectName("Hint")
        self.message.setWordWrap(True)
        outer.addWidget(self.message)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)

        self.retranslate()

    # ------------------------------------------------------------------ words
    def retranslate(self) -> None:
        self.setWindowTitle(tr("study.edit_title"))
        self.subject_label.setText(self._session.subject)
        self._time_label.setText(tr("study.edit_time"))
        self._duration_label.setText(tr("study.edit_duration"))
        self._name_label.setText(tr("study.edit_name"))
        self._allowed_label.setText(tr("study.edit_allowed"))
        self.note.setText(tr("study.edit_note"))
        self.buttons.button(QDialogButtonBox.Save).setText(tr("study.edit_save"))
        self.buttons.button(QDialogButtonBox.Save).setObjectName("Primary")
        self.buttons.button(QDialogButtonBox.Cancel).setObjectName("Ghost")
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("study.cancel"))

    # ------------------------------------------------------------------- save
    def values(self) -> dict:
        apps = [part.strip() for part in self.allowed.text().split(",")]
        return {
            "start_time": self.time.text().strip(),
            "duration_minutes": int(self.duration.value()),
            "name": self.name.text().strip(),
            "allowed_apps": [app for app in apps if app],
        }

    def _save(self) -> None:
        self.problems = list(self._on_save(self.values()) or [])
        if self.problems:
            self.message.setText(tr(self.problems[0]))
            return
        self.accept()
