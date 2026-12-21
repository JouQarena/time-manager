"""Runtime theme switching for the Qt layer.

`app/ui/qt/theme.py` holds the tokens and builds the stylesheet; this module is
the Qt-side switch, the same shape as `language.py`: it resolves the stored
choice to one of the three shipped themes, applies the stylesheet to the
QApplication and emits a signal so open windows can re-polish themselves.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from app.ui.qt import theme

__all__ = [
    "AppearanceManager",
    "appearance_manager",
    "apply_saved_theme",
    "apply_theme",
    "apply_theme_for",
    "resolve_choice",
    "theme_choices",
]

log = logging.getLogger(__name__)


def theme_choices() -> list[str]:
    """The values the appearance control offers, in display order."""
    return list(theme.THEME_CHOICES)


def resolve_choice(choice: str | None) -> str:
    """A stored setting (old or new) to the theme that gets painted."""
    return theme.resolve(choice)


class AppearanceManager(QObject):
    """Owns the chosen appearance and tells the UI when the palette changes."""

    changed = Signal(str)  # concrete palette name: light | dark

    def __init__(self, app: QApplication | None = None) -> None:
        super().__init__()
        self._app = app or QApplication.instance()
        self._choice = theme.DEFAULT_THEME

    # ------------------------------------------------------------------ apply
    def apply(self, choice: str, *, notify: bool = True) -> str:
        """Switch to `choice`; returns the palette name actually applied."""
        self._choice = choice if choice in theme.THEME_CHOICES else theme.DEFAULT_THEME
        applied = resolve_choice(self._choice)
        theme.set_active(applied)
        app = QApplication.instance() or self._app
        if app is not None:
            # The palette goes on first, then the stylesheet. The stylesheet
            # covers the widgets it names, but a few things are painted by Qt
            # itself - the study ring's arc reads QPalette.Highlight, text
            # selection, a menu's hover - and those fell back to the platform
            # default (#308CC6, a blue that belongs to no theme).
            app.setPalette(self._palette(theme.active()))
            # One call re-polishes every widget, which is why no widget may
            # carry its own colour: the stylesheet is the only source of them.
            app.setStyleSheet(theme.stylesheet())
            app.setProperty("tmTheme", applied)
        if notify:
            self.changed.emit(applied)
        return applied

    @staticmethod
    def _palette(tokens: theme.Tokens) -> QPalette:
        """The roles Qt paints itself, taken from the theme tokens."""
        palette = QPalette()
        text = QColor(tokens.text)
        palette.setColor(QPalette.Window, QColor(tokens.bg))
        palette.setColor(QPalette.WindowText, text)
        palette.setColor(QPalette.Base, QColor(tokens.input_bg))
        palette.setColor(QPalette.AlternateBase, QColor(tokens.surface_alt))
        palette.setColor(QPalette.Text, text)
        palette.setColor(QPalette.Button, QColor(tokens.surface))
        palette.setColor(QPalette.ButtonText, text)
        palette.setColor(QPalette.PlaceholderText, QColor(tokens.text_dim))
        palette.setColor(QPalette.ToolTipBase, QColor(tokens.surface_alt))
        palette.setColor(QPalette.ToolTipText, text)
        palette.setColor(QPalette.Mid, QColor(tokens.line))
        palette.setColor(QPalette.Midlight, QColor(tokens.surface_alt))
        palette.setColor(QPalette.Highlight, QColor(tokens.accent))
        palette.setColor(QPalette.HighlightedText, QColor(tokens.accent_text))
        palette.setColor(QPalette.Link, QColor(tokens.accent))
        palette.setColor(QPalette.LinkVisited, QColor(tokens.accent_hover))
        return palette

    def choice(self) -> str:
        """The stored choice (`system`, `light` or `dark`)."""
        return self._choice

_manager: AppearanceManager | None = None


def appearance_manager() -> AppearanceManager:
    """Process-wide manager (created on first use)."""
    global _manager
    if _manager is None:
        _manager = AppearanceManager()
    return _manager


def apply_theme(choice: str, *, notify: bool = True) -> str:
    return appearance_manager().apply(choice, notify=notify)


def apply_saved_theme(settings=None) -> str:
    """Apply the theme stored in the config, before the first widget is built."""
    return apply_theme(getattr(settings, "theme", None) or theme.DEFAULT_THEME,
                       notify=False)


def apply_theme_for(service, choice: str) -> str:
    """Switch the UI *and* remember the choice in the user's config.

    Every entry point (the header button, the settings dialog) goes through
    this, so they cannot drift: one call repaints, updates the service's
    settings object and writes `config.json`.
    """
    from app.config.settings import save_settings

    applied = apply_theme(choice)
    try:
        service.settings.theme = appearance_manager().choice()
        save_settings(service.settings)
    except Exception:  # noqa: BLE001 - a read-only profile must not break the switch
        log.warning("Could not persist the theme choice.", exc_info=True)
    return applied
