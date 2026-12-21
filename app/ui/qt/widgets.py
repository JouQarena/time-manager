"""Small reusable widgets: status chip, rule card, section panels."""

from __future__ import annotations

from typing import TypeVar

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.i18n import tr
from app.ui.viewmodel import RuleRow


def repolish(widget: QWidget) -> None:
    """Re-evaluate property selectors after a property change.

    Qt caches the style of a widget: setting `role` or `level` and stopping
    there leaves the old colours painted until something forces a re-polish.
    """
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def label(text: str = "", object_name: str = "", *, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if object_name:
        widget.setObjectName(object_name)
    widget.setWordWrap(wrap)
    return widget


class Chip(QLabel):
    """A pill-shaped status chip whose text/colour can be updated live."""

    def __init__(self, text: str = "", role: str = "muted") -> None:
        super().__init__(text)
        self.setObjectName("Chip")
        self.set_role(role)

    def set_role(self, role: str) -> None:
        # The colours live in the stylesheet (`QLabel#Chip[role="warn"]`), so a
        # theme switch repaints the chip without touching the widget.
        self.setProperty("role", role)
        repolish(self)

    def update_text(self, text: str, role: str) -> None:
        self.setText(text)
        self.set_role(role)


def sync_bar_direction(bar: QProgressBar) -> None:
    """Make a progress bar fill from the reading edge.

    Qt draws the stylesheet chunk left-to-right whatever the layout direction
    says, so in a right-to-left window every bar read backwards: a nearly spent
    day looked empty and a fresh one looked full. `invertedAppearance` is the
    one switch that flips the fill, so it follows the application's direction.
    """
    app = QApplication.instance()
    rtl = app is not None and app.layoutDirection() == Qt.RightToLeft
    bar.setInvertedAppearance(rtl)


SpinT = TypeVar("SpinT", bound=QAbstractSpinBox)


def plain_field(widget: SpinT) -> SpinT:
    """Drop the platform stepper from a number field.

    The stepper is painted inside the themed field, so it lands half outside
    the rounded border: two hairlines on the edge that read as a stray mark
    and make the field look unlike every other input. The value and its unit
    are the control; typing, the arrow keys and the wheel still change it.
    """
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    return widget


def match_input_height(reference: QWidget, *others: QWidget) -> int:
    """Give every field the height the plain text fields already have.

    Qt's own hint for a number field reserves room for a stepper, and a combo's
    for its arrow, so those boxes come out a few pixels taller than the text
    fields beside them: the form reads as misaligned even where the border is
    identical. One measurement, one height, every field.
    """
    height = reference.sizeHint().height()
    for widget in others:
        widget.setFixedHeight(height)
    return height


class ComboBox(QComboBox):
    """A combo box that draws its own chevron on the reading edge.

    The platform drop-down button cannot be themed: painted inside the themed
    field it sits half outside the rounded border and reads as a clipped
    bracket in every theme and both directions. The stylesheet removes it and
    the arrow is drawn here from the theme's own text colour, so the mark is
    identical in every theme and flips with the layout direction.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sync_direction()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LayoutDirectionChange:
            self._sync_direction()

    def _sync_direction(self) -> None:
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        self.setProperty("rtl", "true" if rtl else "false")
        repolish(self)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        from app.ui.qt import theme

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(theme.active().text_dim))
        pen.setWidthF(1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        x = 11.0 if rtl else self.width() - 11.0
        y = self.height() / 2.0
        arm = 3.4
        path = QPainterPath()
        path.moveTo(x - arm, y - arm / 2)
        path.lineTo(x, y + arm / 2)
        path.lineTo(x + arm, y - arm / 2)
        painter.drawPath(path)
        painter.end()


class SegmentedControl(QWidget):
    """Two or more exclusive choices as one row of joined chips.

    Used where a combo box hid the alternatives behind a click (the rule
    editor's mode). It keeps the combo's reading API (`currentData()`), so the
    code that reads the value did not have to learn a second vocabulary.
    """

    def __init__(self, options, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._values: list[object] = []
        self._buttons: list[QPushButton] = []
        for index, (text, value) in enumerate(options):
            button = QPushButton(text)
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            # Never squeeze a chip below its own text: a form with one row too
            # many used to flatten this control into two unreadable slivers.
            button.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            self._fit(button)
            self._group.addButton(button, index)
            self._values.append(value)
            self._buttons.append(button)
            row.addWidget(button)
        row.addStretch(1)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        if self._buttons:
            self._buttons[0].setChecked(True)

    def currentIndex(self) -> int:
        return max(0, self._group.checkedId())

    def currentText(self) -> str:
        index = self.currentIndex()
        return self._buttons[index].text() if index < len(self._buttons) else ""

    def currentData(self):
        index = self.currentIndex()
        return self._values[index] if index < len(self._values) else None

    def setCurrentIndex(self, index: int) -> None:
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)

    def setCurrentData(self, value) -> None:
        if value in self._values:
            self.setCurrentIndex(self._values.index(value))

    def set_labels(self, labels) -> None:
        for button, text in zip(self._buttons, labels):
            button.setText(text)
            # A new language means new widths: re-fit, or Arabic clips inside
            # the chip the English label sized.
            self._fit(button)

    @staticmethod
    def _fit(button: QPushButton) -> None:
        """Never let a chip shrink below its own text.

        The chosen chip is bold (the stylesheet's :checked rule), and bold
        Arabic is wider than the regular weight the size hint was measured
        with, so the hint alone clipped the first letter off the chosen chip.
        Reserve the bold width plus a couple of pixels of slack.
        """
        button.ensurePolished()
        hint = button.sizeHint()
        regular = QFontMetrics(button.font()).horizontalAdvance(button.text())
        bold_font = QFont(button.font())
        bold_font.setBold(True)
        bold = QFontMetrics(bold_font).horizontalAdvance(button.text())
        button.setMinimumWidth(hint.width() + max(0, bold - regular) + 6)
        button.setMinimumHeight(hint.height())

    def labels(self) -> list[str]:
        """The chip texts, left to right, in the order they are shown."""
        return [button.text() for button in self._buttons]


class Glyph(QLabel):
    """The square on the left of a rule row: the app's own icon when there is
    one, the rule's initial when there is not.

    Nothing is fetched or invented here: a caller that has a real icon sets it
    with `set_pixmap`, and the initial is the honest fallback (an initials
    avatar, never a stand-in brand mark).
    """

    SIZE = 34

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self.setObjectName("Glyph")
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setAlignment(Qt.AlignCenter)
        self.set_initial(text)

    def set_initial(self, text: str) -> None:
        letter = (text or "?").strip()[:1].upper()
        self.setPixmap(QPixmap())
        self.setText(letter or "?")

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self.setText("")
        self.setPixmap(pixmap.scaled(self.SIZE, self.SIZE, Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation))


class RuleCard(QFrame):
    """One rule, as the dashboard lists it.

    Title is what is actually limited (a domain or an executable), the rule's
    own name and settings sit under it, then the bar with its percentage.
    """

    toggle_requested = Signal(int, bool)
    edit_requested = Signal(int)

    def __init__(self, row: RuleRow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.rule_id = row.rule_id
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(12)

        self.glyph = Glyph(row.title or row.name)
        outer.addWidget(self.glyph, 0, Qt.AlignTop)

        body = QVBoxLayout()
        body.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(10)
        self.title = label(row.title or row.name, "CardTitle")
        header.addWidget(self.title)
        self.state_chip = Chip(row.state_text, row.state_role)
        header.addWidget(self.state_chip)
        header.addStretch(1)
        self._enabled = row.enabled
        self.edit_button = QPushButton(tr("card.edit"))
        self.edit_button.setObjectName("Ghost")
        self.toggle_button = QPushButton(
            tr("card.disable") if row.enabled else tr("card.enable")
        )
        self.toggle_button.setObjectName("Ghost")
        header.addWidget(self.edit_button)
        header.addWidget(self.toggle_button)
        body.addLayout(header)

        self.subtitle = label(row.subtitle, "CardSub")
        body.addWidget(self.subtitle)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        body.addWidget(self.progress)

        usage = QHBoxLayout()
        self.percent = label("0%", "CardSub")
        usage.addWidget(self.percent)
        usage.addStretch(1)
        self.used = label(f"{row.used_text} / {row.limit_text}", "CardUsed")
        usage.addWidget(self.used)
        usage.addSpacing(10)
        self.remaining = label(row.remaining_text, "CardSub")
        usage.addWidget(self.remaining)
        body.addLayout(usage)

        self.footnote = label(row.session_text, "CardSub")
        body.addWidget(self.footnote)
        # Only present when the rule has a weekly limit: no empty line for
        # rules that do not have one.
        self.week = label(row.week_text, "CardSub")
        self.week.setVisible(bool(row.week_text))
        body.addWidget(self.week)
        outer.addLayout(body, 1)

        self.edit_button.clicked.connect(lambda: self.edit_requested.emit(self.rule_id))
        # The label is translated, so the *state* decides the next action:
        # comparing button text to "Disable" would break in any other language.
        self.toggle_button.clicked.connect(
            lambda: self.toggle_requested.emit(self.rule_id, not self._enabled)
        )
        self.update_row(row)

    def update_row(self, row: RuleRow) -> None:
        self.title.setText(row.title or row.name)
        self.glyph.set_initial(row.title or row.name)
        self.subtitle.setText(row.subtitle)
        self.state_chip.update_text(row.state_text, row.state_role)
        self.used.setText(f"{row.used_text} / {row.limit_text}")
        self.remaining.setText(row.remaining_text)
        self.footnote.setText(
            row.session_text + (tr("card.paused_suffix") if row.paused else "")
        )
        self.week.setText(row.week_text)
        self.week.setVisible(bool(row.week_text))
        percent = int(round(row.progress * 100))
        self.percent.setText(f"{percent}%")
        self.progress.setValue(percent)
        self.progress.setProperty(
            "level", "bad" if percent >= 100 else "warn" if percent >= 80 else "info"
        )
        sync_bar_direction(self.progress)
        repolish(self.progress)
        self._enabled = row.enabled
        self.edit_button.setText(tr("card.edit"))
        self.toggle_button.setText(
            tr("card.disable") if row.enabled else tr("card.enable")
        )


class StatTileCard(QFrame):
    """One header tile: a small label, a large number, a note under it."""

    def __init__(self, tile=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Tile")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)
        self.caption = label("", "CardSub")
        layout.addWidget(self.caption)
        self.value = label("", "TileValue")
        layout.addWidget(self.value)
        self.sub = label("", "CardSub", wrap=True)
        layout.addWidget(self.sub)
        if tile is not None:
            self.set_tile(tile)

    def set_tile(self, tile) -> None:
        self.caption.setText(tr(tile.key))
        self.value.setText(tile.value)
        self.sub.setText(tile.sub)


class Panel(QFrame):
    """Titled panel with a vertical body layout; `body` is for content."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        # Title row: the section title, plus room for one small action button
        # ("Help" on the browser panel) so panels can explain themselves.
        header = QHBoxLayout()
        header.setSpacing(8)
        self.title_label = label(title.upper(), "SectionTitle")
        header.addWidget(self.title_label)
        header.addStretch(1)
        outer.addLayout(header)
        self._header = header
        self.body = QVBoxLayout()
        self.body.setSpacing(6)
        self.body.addStretch(1)  # keeps content at the top of the panel
        outer.addLayout(self.body)

    def add_action(self, text: str, slot) -> QPushButton:
        """A small ghost button on the title row; returned for re-labelling."""
        button = QPushButton(text)
        button.setObjectName("Ghost")
        button.setCursor(Qt.PointingHandCursor)
        # Tighter than the standard button so the title row keeps its height.
        button.setStyleSheet(
            "QPushButton#Ghost { padding: 2px 10px; font-size: 11.5px; }"
        )
        button.clicked.connect(slot)
        self._header.addWidget(button)
        return button

    def set_title(self, title: str) -> None:
        """Re-label the panel (language switch, no rebuild)."""
        self.title_label.setText(title.upper())

    def clear(self) -> None:
        while self.body.count():
            item = self.body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Hide *now*, delete later. `deleteLater()` alone leaves the
                # old label painted until the event loop gets around to it, so
                # a repaint in between (the language switch re-labels a panel
                # and grabs a frame, the dashboard refreshes once a second)
                # shows the outgoing and the incoming text overlapping.
                widget.hide()
                widget.deleteLater()
        self.body.addStretch(1)

    def add_line(self, text: str, *, object_name: str = "CardSub", mono: bool = False) -> QLabel:
        widget = label(text, "Mono" if mono else object_name, wrap=True)
        widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.body.insertWidget(self.body.count() - 1, widget)  # before the stretch
        return widget

    def add_widget(self, widget: QWidget) -> None:
        self.body.insertWidget(self.body.count() - 1, widget)

    def lines(self) -> list[str]:
        """The text of every label in the panel, top to bottom."""
        out: list[str] = []
        for index in range(self.body.count()):
            widget = self.body.itemAt(index).widget()
            if isinstance(widget, QLabel):
                out.append(widget.text())
        return out


class SecurityBanner(QFrame):
    """Phase 7: stacked anti-bypass notices. Hidden entirely when all clear.

    The dashboard must make bypass findings impossible to miss: an unclean
    stop, erased usage, a silent extension or a rolled-back clock each render
    here in their severity colour until the situation is resolved.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SecurityBanner")
        self._stack = QVBoxLayout(self)
        self._stack.setContentsMargins(14, 10, 14, 10)
        self._stack.setSpacing(4)

    def set_notices(self, notices: list[tuple[str, str]]) -> None:
        while self._stack.count():
            item = self._stack.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()          # see Panel.clear() for the why
                widget.deleteLater()
        for role, text in notices:
            line = QLabel("\u26A0  " + text)
            line.setObjectName("SecurityLine")
            line.setProperty("role", role)
            line.setWordWrap(True)
            line.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self._stack.addWidget(line)
        self.setVisible(bool(notices))

    def notices(self) -> list[str]:
        out: list[str] = []
        for index in range(self._stack.count()):
            widget = self._stack.itemAt(index).widget()
            if isinstance(widget, QLabel):
                out.append(widget.text())
        return out


class EmptyState(QFrame):
    """A screen with nothing on it yet, and the one action that fixes that.

    The action reports itself through `action_clicked` rather than leaving the
    caller to find the button: a page that builds an empty state and forgets
    the button was a real bug (the sessions screen's "Import plan..." did
    nothing), and this makes forgetting impossible to do silently.
    """

    action_clicked = Signal()

    def __init__(self, text: str, action_text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 24, 20, 24)
        layout.setSpacing(10)
        self.body_label = label(text, "CardSub", wrap=True)
        self.body_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.body_label)
        self.action_button = QPushButton(action_text or ", ")
        self.action_button.setVisible(bool(action_text))
        self.action_button.clicked.connect(self.action_clicked.emit)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.action_button)
        row.addStretch(1)
        layout.addLayout(row)

    def set_texts(self, text: str, action_text: str) -> None:
        """Re-apply the wording after a language switch."""
        self.body_label.setText(text)
        self.action_button.setText(action_text or ", ")
        self.action_button.setVisible(bool(action_text))
