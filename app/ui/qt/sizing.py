"""One rule for sizing a window to the screen it opens on.

Ported from the local October tree, which had this and main did not. The rule
it replaces was spread over five places: a hard `setMinimumSize(880, 540)` on
the main window, a resize that mixed a preferred size with a screen-derived
one, and three ad-hoc `availableGeometry()` reads in the rule editor and the
clamp pass.

The behaviour it keeps:

* on a large screen the window opens at the size it asks for, not at a clamp,
* on a small screen both the minimum and the requested size come down to what
  the screen actually has, so no dialog is forced off the edge,
* geometry is in logical pixels, so a high-DPI display behaves the same way.
"""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

__all__ = ["fit_window_to_screen", "available_rect"]


def _screen_for(window: QWidget):
    screen = window.screen()
    if screen is None:
        app = QGuiApplication.instance()
        screen = app.primaryScreen() if app is not None else None
    return screen


def available_rect(window: QWidget, *, margins: tuple[int, int] = (32, 64)):
    """The screen area a window may use, minus a margin for the taskbar."""
    screen = _screen_for(window)
    if screen is None:
        return None
    available = screen.availableGeometry()
    return (
        max(1, available.width() - max(0, margins[0])),
        max(1, available.height() - max(0, margins[1])),
    )


def fit_window_to_screen(
    window: QWidget,
    *,
    preferred: tuple[int, int],
    minimum: tuple[int, int] = (440, 320),
    margins: tuple[int, int] = (32, 64),
) -> tuple[int, int]:
    """Size `window` to `preferred`, clamped to the screen it is on.

    Returns the size it settled on. A window that already fits opens at its
    preferred size: the clamp only ever takes away room the screen does not
    have.
    """
    room = available_rect(window, margins=margins)
    if room is None:
        max_width, max_height = preferred
    else:
        max_width, max_height = room

    min_width = min(max(1, minimum[0]), max_width)
    min_height = min(max(1, minimum[1]), max_height)
    width = max(min_width, min(preferred[0], max_width))
    height = max(min_height, min(preferred[1], max_height))

    window.setMinimumSize(min_width, min_height)
    window.resize(width, height)
    return width, height
