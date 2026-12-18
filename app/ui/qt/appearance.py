"""Runtime theme switching for the Qt layer.

`app/ui/qt/theme.py` holds the palettes and builds the stylesheet; this module
is the Qt-side switch, the same shape as `language.py`: it resolves the stored
choice (`system`, `light`, `dark`) to a concrete palette, applies the stylesheet
to the QApplication and emits a signal so open windows can re-polish themselves.

`system` follows the OS: the choice is stored, the palette is not, so a user who
picks "System" gets whichever side their desktop is on, including when the OS
flips at sunset.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from app.ui.qt import theme

__all__ = [
    "AppearanceManager",
    "appearance_manager",
    "apply_saved_theme",
    "apply_theme",
    "apply_theme_for",
    "resolve_choice",
    "system_theme",
    "theme_choices",
]

log = logging.getLogger(__name__)


def theme_choices() -> list[str]:
    """The values the appearance control offers, in display order."""
    return list(theme.THEME_CHOICES)


def system_theme() -> str:
    """What the desktop says right now: `light` or `dark`.

    Qt reports `Unknown` on platforms that do not expose a colour scheme
    (and under the offscreen platform the tests use); the shipped dark theme
    is the safe answer there, which is also what the app looked like before
    the light palette existed.
    """
    app = QGuiApplication.instance()
    hints = getattr(app, "styleHints", lambda: None)() if app is not None else None
    scheme = getattr(hints, "colorScheme", lambda: None)() if hints is not None else None
    light = getattr(getattr(Qt, "ColorScheme", None), "Light", None)
    return "light" if scheme is not None and scheme == light else "dark"


def resolve_choice(choice: str | None) -> str:
    """A stored setting to the palette that should actually be painted."""
    if choice == "system":
        return system_theme()
    return theme.resolve(choice)


class AppearanceManager(QObject):
    """Owns the chosen appearance and tells the UI when the palette changes."""

    changed = Signal(str)  # concrete palette name: light | dark

    def __init__(self, app: QApplication | None = None) -> None:
        super().__init__()
        self._app = app or QApplication.instance()
        self._choice = "system"
        self._watching_system = False

    # ------------------------------------------------------------------ apply
    def apply(self, choice: str, *, notify: bool = True) -> str:
        """Switch to `choice`; returns the palette name actually applied."""
        self._choice = choice if choice in theme.THEME_CHOICES else "system"
        applied = resolve_choice(self._choice)
        theme.set_active(applied)
        app = QApplication.instance() or self._app
        if app is not None:
            # One call re-polishes every widget, which is why no widget may
            # carry its own colour: the stylesheet is the only source of them.
            app.setStyleSheet(theme.stylesheet())
            app.setProperty("tmTheme", applied)
        self._watch_system()
        if notify:
            self.changed.emit(applied)
        return applied

    def choice(self) -> str:
        """The stored choice (`system`, `light` or `dark`)."""
        return self._choice

    # ----------------------------------------------------------------- system
    def _watch_system(self) -> None:
        """Follow the OS only while the choice is `system`."""
        app = QApplication.instance() or self._app
        hints = getattr(app, "styleHints", lambda: None)() if app is not None else None
        if hints is None or not hasattr(hints, "colorSchemeChanged"):
            return
        if not self._watching_system:
            hints.colorSchemeChanged.connect(self._on_system_changed)
            self._watching_system = True

    def _on_system_changed(self, *_args) -> None:
        if self._choice != "system":
            return
        applied = resolve_choice("system")
        if applied != theme.active_name():
            self.apply("system")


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
    return apply_theme(getattr(settings, "theme", None) or "system", notify=False)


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
