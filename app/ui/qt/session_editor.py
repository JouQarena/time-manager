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
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core.study.models import (
    WEBSITE_ALLOWLIST,
    WEBSITE_BLOCK_ALL,
    WEBSITE_OPEN,
    StudySession,
)
from app.i18n import tr
from app.ui.qt.widgets import SegmentedControl, plain_field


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

        # The websites this sitting allows. This list is only read under "Only
        # the allowed websites": an empty list then allows nothing, which is
        # not the same as "Open internet". The choice itself lives in the
        # combo box below.
        self.domains = QLineEdit(", ".join(session.allowed_domains))
        self._domains_label = QLabel()
        form.addRow(self._domains_label, self.domains)
        # What the sitting does about websites: three explicit choices, all
        # three visible at once. Block all is the default for a new sitting;
        # Open internet is only ever picked on purpose.
        self.website_policy = SegmentedControl((
            (tr("study.websites_block_all"), WEBSITE_BLOCK_ALL),
            (tr("study.websites_allowlist"), WEBSITE_ALLOWLIST),
            (tr("study.websites_open"), WEBSITE_OPEN),
        ))
        self.website_policy.setCurrentData(session.website_policy)
        self._policy_label = QLabel()
        form.addRow(self._policy_label, self.website_policy)
        self.domains_note = QLabel()
        self.domains_note.setObjectName("Hint")
        self.domains_note.setWordWrap(True)
        form.addRow("", self.domains_note)
        self.website_policy._group.buttonClicked.connect(
            lambda *_: self._policy_changed()
        )

        # Repeating the sitting. Off = this one date only (what an imported
        # plan is); on = a weekly rule, with the day chips below.
        self.repeat = QComboBox()
        self.repeat.addItem("", "once")
        self.repeat.addItem("", "weekly")
        self._repeat_label = QLabel()
        form.addRow(self._repeat_label, self.repeat)

        self.weekday_row = QWidget()
        weekday_layout = QHBoxLayout(self.weekday_row)
        weekday_layout.setContentsMargins(0, 0, 0, 0)
        weekday_layout.setSpacing(4)
        self.weekday_chips: list[QPushButton] = []
        own_day = session.day.isoweekday()
        for day in range(1, 8):
            chip = QPushButton()
            chip.setObjectName("DayChip")
            chip.setCheckable(True)
            chip.setChecked(day == own_day)
            self.weekday_chips.append(chip)
            weekday_layout.addWidget(chip)
        form.addRow("", self.weekday_row)
        self.repeat.currentIndexChanged.connect(self._repeat_changed)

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
        # Named before the first polish: an object name set after a widget has
        # been styled does not re-apply the stylesheet, which is how the Save
        # button rendered as a plain grey one in the packaged build.
        self.buttons.button(QDialogButtonBox.Save).setObjectName("Primary")
        self.buttons.button(QDialogButtonBox.Cancel).setObjectName("Ghost")
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        outer.addWidget(self.buttons)

        self.retranslate()
        # A floor the platform's font metrics cannot move: three chips in one
        # row plus a long wrapped note need the room, and below this the note
        # collapses into a column of words and the chips crowd each other.
        # Windows' own hint for this dialog came back at 349px and rendered
        # there, against 592 here, so the natural size alone is not a promise.
        self.setMinimumWidth(max(520, self.minimumSizeHint().width()))

    # ------------------------------------------------------------------ words
    def _policy_changed(self) -> None:
        """The list only matters under "Only allowed websites"."""
        self.domains.setEnabled(self.website_policy.currentData() == "allowlist")

    def _repeat_changed(self) -> None:
        self.weekday_row.setVisible(self.repeat.currentData() == "weekly")

    def weekdays(self) -> list[int]:
        return [index + 1 for index, chip in enumerate(self.weekday_chips)
                if chip.isChecked()]

    def retranslate(self) -> None:
        self.setWindowTitle(tr("study.edit_title"))
        self._domains_label.setText(tr("study.edit_domains"))
        self.domains.setPlaceholderText(tr("study.edit_domains_hint"))
        self._policy_label.setText(tr("study.edit_websites"))
        self.website_policy.set_labels([
            tr("study.websites_block_all"),
            tr("study.websites_allowlist"),
            tr("study.websites_open"),
        ])
        self.domains_note.setText(tr("study.edit_websites_note"))
        self._policy_changed()
        self._repeat_label.setText(tr("study.edit_repeat"))
        self.repeat.setItemText(0, tr("study.repeat_once"))
        self.repeat.setItemText(1, tr("study.repeat_weekly"))
        day_keys = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
        for index, chip in enumerate(self.weekday_chips):
            chip.setText(tr(f"day.{day_keys[index]}"))
        self._repeat_changed()
        self.subject_label.setText(self._session.subject)
        self._time_label.setText(tr("study.edit_time"))
        self._duration_label.setText(tr("study.edit_duration"))
        self._name_label.setText(tr("study.edit_name"))
        self._allowed_label.setText(tr("study.edit_allowed"))
        self.note.setText(tr("study.edit_note"))
        self.buttons.button(QDialogButtonBox.Save).setText(tr("study.edit_save"))
        self.buttons.button(QDialogButtonBox.Save).setText(tr("study.edit_save"))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("study.cancel"))

    # ------------------------------------------------------------------- save
    def values(self) -> dict:
        apps = [part.strip() for part in self.allowed.text().split(",")]
        domains = [part.strip() for part in self.domains.text().split(",")]
        return {
            "start_time": self.time.text().strip(),
            "duration_minutes": int(self.duration.value()),
            "name": self.name.text().strip(),
            "allowed_apps": [app for app in apps if app],
            "allowed_domains": [host for host in domains if host],
            "website_policy": self.website_policy.currentData() or "block_all",
            "repeat": self.repeat.currentData() or "once",
            "weekdays": self.weekdays(),
        }

    def _save(self) -> None:
        self.problems = list(self._on_save(self.values()) or [])
        if self.problems:
            self.message.setText(tr(self.problems[0]))
            return
        self.accept()
