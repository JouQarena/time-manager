"""The two shipped palettes (dark, light) and the stylesheet built from them.

Every colour the Qt UI paints is defined here, once. Widgets never hardcode a
hex value: they carry an object name, or a `role` property that the stylesheet
matches (`QLabel#Chip[role="bad"]`), so switching the theme is a single
`setStyleSheet` on the QApplication and no widget is left on the old colours.

`tests/test_theme_contrast.py` holds both palettes to WCAG AA: 4.5:1 for every
text/background pair the UI actually paints, 3:1 for the non-text parts of a
control (chip borders, the progress bar against its track).
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "Palette",
    "THEMES",
    "THEME_CHOICES",
    "TRAY_ICON_COLORS",
    "active",
    "active_name",
    "color",
    "resolve",
    "set_active",
    "stylesheet",
]


@dataclass(frozen=True)
class Palette:
    """One theme. Field names are the roles the stylesheet asks for."""

    name: str
    dark: bool
    bg: str            # window background
    panel: str         # cards and panels
    panel_alt: str     # chips, the security banner, the tour bubble
    line: str          # borders and separators
    text: str          # body text
    text_dim: str      # subtitles, hints, secondary text
    accent: str        # primary buttons, focus ring, progress
    accent_hover: str
    input_bg: str      # text fields, spin boxes, combo popups
    track: str         # progress bar groove
    scrollbar: str
    banner_bg: str     # the pause banner
    banner_line: str
    banner_text: str
    danger: str        # destructive buttons
    danger_hover: str
    ok: str
    warn: str
    bad: str
    info: str
    muted: str

    def role(self, name: str) -> str:
        """Status colour for a viewmodel role (`ok`, `warn`, `bad`, ...)."""
        return getattr(self, name, self.text_dim)


#: The palettes. Both keep the same semantic hues: green means fine, amber
#: means a warning, red means a limit, indigo is the product accent. Only the
#: lightness changes, which is what makes the status colours readable on a
#: light background as well as a dark one.
THEMES: dict[str, Palette] = {
    "dark": Palette(
        name="dark",
        dark=True,
        bg="#12141f",
        panel="#191d2e",
        panel_alt="#1e2337",
        line="#2a3050",
        text="#eef1fb",
        text_dim="#98a0bd",
        accent="#4f5fe0",
        accent_hover="#5666e4",
        input_bg="#101322",
        track="#232842",
        scrollbar="#2f3760",
        banner_bg="#3a2f14",
        banner_line="#6b5a1e",
        banner_text="#f6d98a",
        danger="#b23b3b",
        danger_hover="#c74a4a",
        ok="#43c59e",
        warn="#f0b429",
        bad="#e05252",
        info="#5a6ae8",
        muted="#98a0bd",
    ),
    "light": Palette(
        name="light",
        dark=False,
        bg="#f5f6fa",
        panel="#ffffff",
        panel_alt="#e9ecf5",
        line="#cfd6e6",
        text="#14161f",
        text_dim="#565e78",
        accent="#3f4fc4",
        accent_hover="#3341a8",
        input_bg="#ffffff",
        track="#dfe4f0",
        scrollbar="#c3cadd",
        banner_bg="#fdf1d0",
        banner_line="#e3c98a",
        banner_text="#6b4b00",
        danger="#b3352f",
        danger_hover="#9c2b26",
        ok="#26745a",
        warn="#875800",
        bad="#be2b2b",
        info="#3d4dc3",
        muted="#596179",
    ),
}

#: What `AppSettings.theme` may hold, in the order the UI offers it.
THEME_CHOICES = ("system", "light", "dark")

#: Drawn tray/app icons. Kept outside the palettes: an icon sits on the OS
#: tray, not on an app background, so one readable set serves both themes.
TRAY_ICON_COLORS = {
    "ok": "#4f5fe0",
    "warn": "#f0b429",
    "bad": "#c0392b",
    "muted": "#5b6180",
}

_active: str = "dark"


def resolve(choice: str | None) -> str:
    """A stored setting (`system` included) mapped to a concrete palette.

    `system` resolves to dark here; the Qt layer asks the OS for the real
    answer and calls `set_active` with the result, so this stays Qt-free.
    """
    return "light" if choice == "light" else "dark"


def set_active(name: str | None) -> str:
    """Make a palette active; returns the name actually applied."""
    global _active
    _active = resolve(name)
    return _active


def active_name() -> str:
    return _active


def active() -> Palette:
    return THEMES[_active]


def color(role: str) -> str:
    """Status colour for a viewmodel role, in the active palette."""
    return active().role(role)


def stylesheet(palette: Palette | None = None) -> str:
    """The whole application stylesheet for `palette` (default: active)."""
    p = palette or active()
    role_rules = "\n".join(
        f'QLabel#Chip[role="{name}"] {{ color: {p.role(name)};'
        f" border: 1px solid {p.role(name)}; }}"
        for name in ("ok", "warn", "bad", "info", "muted")
    )
    line_rules = "\n".join(
        f'QLabel#Hint[role="{name}"], QLabel#SecurityLine[role="{name}"]'
        f" {{ color: {p.role(name)}; }}"
        for name in ("ok", "warn", "bad", "info", "muted")
    )
    chunk_rules = "\n".join(
        f'QProgressBar[level="{name}"]::chunk {{ background: {p.role(name)};'
        f" border-radius: 4px; }}"
        for name in ("ok", "warn", "bad", "info")
    )
    return f"""
QWidget {{
    background: {p.bg};
    color: {p.text};
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{ background: {p.bg}; }}
/* Leaf widgets must stay transparent. The blanket `QWidget` rule above also
   matches QLabel, and in a squeezed layout (a narrow window, or a card whose
   text no longer fits) Qt then paints the *window* colour behind every label
   instead of letting the card's own colour show through: the text ends up on
   a {p.bg} band. Nothing that only draws text or is a scroll container
   should ever fill its rect. */
QLabel, QCheckBox, QRadioButton, QStatusBar, QScrollArea {{
    background: transparent;
}}


QLabel#Subtitle {{ color: {p.text_dim}; font-size: 12px; }}
QLabel#SectionTitle {{
    color: {p.text_dim}; font-size: 11px; font-weight: 600;
    letter-spacing: 1px; text-transform: uppercase;
}}
QLabel#Mono {{ font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 12px; }}
QLabel#Hint {{ color: {p.text_dim}; font-size: 11.5px; }}
QLabel#Chip {{
    background: {p.panel_alt}; border: 1px solid {p.line};
    border-radius: 10px; padding: 3px 10px; font-size: 12px;
}}
{role_rules}
QLabel#Banner {{
    background: {p.banner_bg}; border: 1px solid {p.banner_line}; border-radius: 10px;
    padding: 8px 12px; color: {p.banner_text};
}}
QLabel#CardTitle {{ font-size: 15px; font-weight: 600; }}
QLabel#CardSub {{ color: {p.text_dim}; font-size: 11.5px; }}
QLabel#CardUsed {{ font-size: 15px; font-weight: 600; }}
QLabel#SecurityLine {{ font-size: 13px; }}

{line_rules}
QFrame#SecurityBanner {{ background: {p.panel_alt}; border-radius: 8px; }}
QFrame#TourBubble {{
    background: {p.panel_alt}; border: 1px solid {p.info}; border-radius: 12px;
}}

QFrame#Card {{
    background: {p.panel}; border: 1px solid {p.line};
    border-radius: 12px;
}}
QFrame#Panel {{
    background: {p.panel}; border: 1px solid {p.line};
    border-radius: 12px;
}}
QFrame#Separator {{ background: {p.line}; max-height: 1px; border: 0; }}

QProgressBar {{
    background: {p.track}; border: 0; border-radius: 4px; height: 8px; text-align: center;
}}
QProgressBar::chunk {{ background: {p.info}; border-radius: 4px; }}
{chunk_rules}

QPushButton {{
    background: {p.accent}; color: #ffffff; border: 0; border-radius: 8px;
    padding: 7px 14px; font-size: 12.5px;
}}
QPushButton:hover {{ background: {p.accent_hover}; }}
QPushButton:disabled {{ background: {p.track}; color: {p.text_dim}; }}
QPushButton#Ghost {{
    background: transparent; border: 1px solid {p.line}; color: {p.text};
}}
QPushButton#Ghost:hover {{ background: {p.panel_alt}; }}
QPushButton#Danger {{ background: {p.danger}; }}
QPushButton#Danger:hover {{ background: {p.danger_hover}; }}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTimeEdit {{
    background: {p.input_bg}; border: 1px solid {p.line}; border-radius: 8px;
    padding: 6px 8px; selection-background-color: {p.accent};
    selection-color: #ffffff;
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus,
QTimeEdit:focus {{ border: 1px solid {p.accent}; }}
QComboBox QAbstractItemView {{
    background: {p.input_bg}; border: 1px solid {p.line};
    selection-background-color: {p.accent};
    selection-color: #ffffff;
}}
QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; }}
QGroupBox {{
    border: 1px solid {p.line}; border-radius: 10px; margin-top: 14px;
    padding: 12px 10px 10px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 10px; padding: 0 4px;
    color: {p.text_dim}; font-size: 11.5px;
}}
QScrollArea {{ border: 0; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.scrollbar}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QMenu {{
    background: {p.panel}; border: 1px solid {p.line}; padding: 6px;
}}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p.accent}; color: #ffffff; }}
QMenu::separator {{ height: 1px; background: {p.line}; margin: 5px 8px; }}
QStatusBar {{ color: {p.text_dim}; }}
QToolTip {{
    background: {p.panel_alt}; color: {p.text};
    border: 1px solid {p.line}; padding: 5px;
}}
"""
