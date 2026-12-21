"""The three shipped themes, as tokens, and the stylesheet built from them.

Every colour, radius and border width the Qt UI paints is defined here, once.
Components never hold a value: a widget carries an object name or a `role` /
`level` property, and the stylesheet matches it, so swapping a palette is a
change to this file and nothing else.

The three directions are the owner's:

* ``airy``   light and airy: white page, soft grey surfaces, hairline borders,
            12 px radii, no shadows.
* ``navy``   deep navy: dark blue page, slightly lifted surfaces, 10 px radii.
* ``fluent`` Windows Fluent light: #F3F3F3 page, white surfaces, crisp 1 px
            borders, 4 px radii.

`tests/test_theme_contrast.py` holds all three to WCAG AA: 4.5:1 for every
text/background pair the UI paints, 3:1 for the non-text parts of a control.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config.settings import DEFAULT_THEME, THEME_CHOICES, migrate_theme

__all__ = [
    "Tokens",
    "THEMES",
    "THEME_CHOICES",
    "DEFAULT_THEME",
    "TRAY_ICON_COLORS",
    "active",
    "active_name",
    "color",
    "migrate_choice",
    "resolve",
    "set_active",
    "stylesheet",
]


@dataclass(frozen=True)
class Tokens:
    """One theme. Field names are the roles the stylesheet asks for."""

    name: str
    dark: bool
    bg: str            # page background
    surface: str       # cards and panels
    surface_alt: str   # chips, the security banner, the tour bubble
    line: str          # borders and separators
    text: str          # body text
    text_dim: str      # subtitles, hints, secondary text
    accent: str        # primary buttons, focus ring, progress
    accent_hover: str
    accent_text: str   # the label on an accent-filled button
    input_bg: str      # text fields, spin boxes, combo popups
    track: str         # progress bar groove
    scrollbar: str
    banner_bg: str     # the pause banner
    banner_line: str
    banner_text: str
    danger: str        # destructive buttons
    danger_hover: str
    danger_text: str
    ok: str
    warn: str
    bad: str
    info: str
    muted: str
    control_radius: int
    card_radius: int
    border_width: int

    def role(self, name: str) -> str:
        """Status colour for a viewmodel role (`ok`, `warn`, `bad`, ...)."""
        return getattr(self, name, self.text_dim)


#: The themes, in the order the picker offers them. Both light themes keep the
#: same semantic hues as the dark one (green fine, amber warning, red limit,
#: blue accent); only the lightness changes, which is what keeps a chip readable
#: on every background.
THEMES: dict[str, Tokens] = {
    "airy": Tokens(
        name="airy",
        dark=False,
        bg="#FFFFFF",
        surface="#F6F7FB",
        surface_alt="#ECEFF6",
        line="#E2E5EE",
        text="#161A22",
        text_dim="#5B6478",
        accent="#2A63F2",   # the owner's #2F6BFF, nudged to clear 4.5:1
        accent_hover="#2457D8",
        accent_text="#FFFFFF",
        input_bg="#FFFFFF",
        track="#E4E8F1",
        scrollbar="#C9D0DE",
        banner_bg="#FFF7E6",
        banner_line="#F0D9A8",
        banner_text="#6B4B00",
        danger="#B3261E",
        danger_hover="#9C2019",
        danger_text="#FFFFFF",
        ok="#287A4C",
        warn="#9B5C00",
        bad="#C42828",
        info="#3E50B3",
        muted="#5B6478",
        control_radius=12,
        card_radius=12,
        border_width=1,
    ),
    "navy": Tokens(
        # The dark theme is Windows dark, not a themed dark: neutral greys from
        # the Windows 11 dark scale for every surface, and the violet only where
        # it means something (selection, focus, the active state, a primary
        # button). It used to be indigo throughout - #0E1220 page, #171C2C
        # cards, hue 224 at 30% saturation - which is what made the whole app
        # read purple instead of dark.
        name="navy",
        dark=True,
        bg="#202020",          # Windows 11 dark window
        surface="#272727",     # cards and panels
        surface_alt="#2E2E2E", # chips, the security banner, the tour bubble
        line="#3A3A3A",
        text="#FFFFFF",
        text_dim="#C5C5C5",
        accent="#6F5CE8",      # violet, kept for selection/focus/active only
        accent_hover="#5E4CD0",
        accent_text="#FFFFFF",
        input_bg="#2B2B2B",
        track="#3A3A3A",
        scrollbar="#4D4D4D",
        banner_bg="#332B12",
        banner_line="#5A4A1E",
        banner_text="#F5D98A",
        danger="#D13438",      # Windows dark red
        danger_hover="#B02B2F",
        danger_text="#FFFFFF",
        ok="#6CCB5F",
        warn="#E9B949",
        bad="#FF8A94",
        info="#7FC4E8",
        muted="#A0A0A0",
        control_radius=6,
        card_radius=8,
        border_width=1,
    ),
    "fluent": Tokens(
        name="fluent",
        dark=False,
        bg="#F3F3F3",
        surface="#FFFFFF",
        surface_alt="#F3F3F3",
        line="#D6D6D6",
        text="#1A1A1A",
        text_dim="#5D5D5D",
        accent="#0067C0",
        accent_hover="#005BA6",
        accent_text="#FFFFFF",
        input_bg="#FFFFFF",
        track="#E5E5E5",
        scrollbar="#C4C4C4",
        banner_bg="#FFF4CE",
        banner_line="#E8D9A6",
        banner_text="#5C4A00",
        danger="#C42B1C",
        danger_hover="#A82417",
        danger_text="#FFFFFF",
        ok="#2A7E4F",
        warn="#A05F00",
        bad="#C42828",
        info="#3E50B3",
        muted="#5D5D5D",
        control_radius=4,
        card_radius=4,
        border_width=1,
    ),
}

#: Drawn tray/app icons. Kept outside the palettes: an icon sits on the OS tray,
#: not on an app background, so one readable set serves every theme.
TRAY_ICON_COLORS = {
    "ok": "#2A63F2",
    "warn": "#CC7900",
    "bad": "#C0303A",
    "muted": "#5B6478",
}

_active: str = DEFAULT_THEME


def migrate_choice(choice: str | None) -> str:
    """A stored setting, old or new, to one of the three shipped themes."""
    return migrate_theme(choice)


def resolve(choice: str | None) -> str:
    """Kept for the Qt layer: a stored setting to a concrete theme name."""
    return migrate_choice(choice)


def set_active(name: str | None) -> str:
    """Make a theme active; returns the name actually applied."""
    global _active
    _active = migrate_choice(name)
    return _active


def active_name() -> str:
    return _active


def active() -> Tokens:
    return THEMES[_active]


def color(role: str) -> str:
    """Status colour for a viewmodel role, in the active theme."""
    return active().role(role)


def stylesheet(tokens: Tokens | None = None) -> str:
    """The whole application stylesheet for `tokens` (default: active)."""
    t = tokens or active()
    control = t.control_radius
    card = t.card_radius
    border = t.border_width
    role_rules = "\n".join(
        f'QLabel#Chip[role="{name}"] {{ color: {t.role(name)};'
        f" border: {border}px solid {t.role(name)}; }}"
        for name in ("ok", "warn", "bad", "info", "muted")
    )
    line_rules = "\n".join(
        f'QLabel#Hint[role="{name}"], QLabel#SecurityLine[role="{name}"]'
        f" {{ color: {t.role(name)}; }}"
        for name in ("ok", "warn", "bad", "info", "muted")
    )
    chunk_rules = "\n".join(
        f'QProgressBar[level="{name}"]::chunk {{ background: {t.role(name)};'
        f" border-radius: {max(1, control // 4)}px; }}"
        for name in ("ok", "warn", "bad", "info")
    )
    return f"""
QWidget {{
    background: {t.bg};
    color: {t.text};
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{ background: {t.bg}; }}
/* Leaf widgets must stay transparent. The blanket `QWidget` rule above also
   matches QLabel, and in a squeezed layout (a narrow window, or a card whose
   text no longer fits) Qt then paints the *window* colour behind every label
   instead of letting the card's own colour show through: the text ends up on
   a {t.bg} band. Nothing that only draws text or is a scroll container
   should ever fill its rect. */
QLabel, QCheckBox, QRadioButton, QStatusBar, QScrollArea {{
    background: transparent;
}}


QLabel#Subtitle {{ color: {t.text_dim}; font-size: 12px; }}
QLabel#SectionTitle {{
    color: {t.text_dim}; font-size: 11px; font-weight: 600;
    letter-spacing: 1px; text-transform: uppercase;
}}
QLabel#Mono {{ font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 12px; }}
QLabel#Hint {{ color: {t.text_dim}; font-size: 11.5px; }}
QLabel#Chip {{
    background: {t.surface_alt}; border: {border}px solid {t.line};
    border-radius: {max(4, control // 2)}px; padding: 3px 10px; font-size: 12px;
}}
{role_rules}
QLabel#Banner {{
    background: {t.banner_bg}; border: {border}px solid {t.banner_line};
    border-radius: {card}px; padding: 8px 12px; color: {t.banner_text};
}}
QLabel#CardTitle {{ font-size: 15px; font-weight: 600; }}
QLabel#TileValue {{ font-size: 22px; font-weight: 600; }}
QLabel#Glyph {{
    background: {t.surface_alt}; border: {border}px solid {t.line};
    border-radius: {max(4, control // 2)}px; font-weight: 600; color: {t.text_dim};
}}
QFrame#Tile {{
    background: {t.surface}; border: {border}px solid {t.line};
    border-radius: {card}px;
}}
QFrame#Sidebar {{ background: {t.surface}; border: 0; }}
QPushButton#Nav {{
    background: transparent; border: 0; border-radius: {control}px;
    padding: 9px 12px; text-align: left; color: {t.text_dim}; font-size: 13px;
}}
QPushButton#Nav:hover {{ background: {t.surface_alt}; color: {t.text}; }}
/* Day chips and the mode control: same shape, one filled when chosen. */
QPushButton#DayChip, QPushButton#Segment {{
    background: transparent; border: {border}px solid {t.line};
    border-radius: {control}px; padding: 5px 10px; color: {t.text_dim};
    font-size: 12px;
}}
QPushButton#DayChip:hover, QPushButton#Segment:hover {{
    background: {t.surface_alt}; color: {t.text};
}}
QPushButton#DayChip:checked, QPushButton#Segment:checked {{
    background: {t.accent}; border-color: {t.accent}; color: {t.accent_text};
    font-weight: 600;
}}
QPushButton#Nav:checked {{
    background: {t.surface_alt}; color: {t.accent}; font-weight: 600;
}}
QLabel#CardSub {{ color: {t.text_dim}; font-size: 11.5px; }}
QLabel#CardUsed {{ font-size: 15px; font-weight: 600; }}
QLabel#SecurityLine {{ font-size: 13px; }}

{line_rules}
QFrame#SecurityBanner {{ background: {t.surface_alt}; border-radius: {control}px; }}
QFrame#TourBubble {{
    background: {t.surface_alt}; border: {border}px solid {t.info};
    border-radius: {card}px;
}}

QFrame#Card {{
    background: {t.surface}; border: {border}px solid {t.line};
    border-radius: {card}px;
}}
QFrame#Panel {{
    background: {t.surface}; border: {border}px solid {t.line};
    border-radius: {card}px;
}}
QFrame#Separator {{ background: {t.line}; max-height: {border}px; border: 0; }}
/* One study sitting in the sessions list: a hairline between rows, no card
   per row, so a plan of ninety sittings still reads as one list. */
QFrame#SessionRow {{ background: transparent; border: 0; border-bottom: {border}px solid {t.line}; }}
QFrame#SessionRow QLabel {{ background: transparent; }}
/* The line that says a session is running (or which one is next). */
QFrame#StudyBanner {{
    background: {t.surface_alt}; border: {border}px solid {t.line};
    border-radius: {card}px;
}}

QProgressBar {{
    background: {t.track}; border: 0; border-radius: {max(1, control // 4)}px;
    height: 8px; text-align: center;
}}
QProgressBar::chunk {{ background: {t.info}; border-radius: {max(1, control // 4)}px; }}
{chunk_rules}

/* A button is neutral unless it is *the* action of the screen. Every button
   used to be accent-filled, which is how a colour stops being an accent and
   becomes the theme: a row of edit/delete/copy/close buttons all in violet.
   `#Primary` marks the one action a screen exists for (Save, New rule,
   Import), and that is the only filled button left. */
QPushButton {{
    background: {t.surface_alt}; color: {t.text};
    border: {border}px solid {t.line};
    border-radius: {control}px; padding: 7px 14px; font-size: 12.5px;
}}
QPushButton:hover {{ background: {t.line}; }}
QPushButton:disabled {{ background: {t.track}; color: {t.text_dim}; }}
QPushButton#Primary {{
    background: {t.accent}; color: {t.accent_text}; border: 0;
}}
QPushButton#Primary:hover {{ background: {t.accent_hover}; }}
QPushButton#Primary:disabled {{ background: {t.track}; color: {t.text_dim}; }}
QPushButton#Ghost {{
    background: transparent; border: {border}px solid {t.line}; color: {t.text};
}}
QPushButton#Ghost:hover {{ background: {t.surface_alt}; }}
QPushButton#Danger {{ background: {t.danger}; color: {t.danger_text}; }}
QPushButton#Danger:hover {{ background: {t.danger_hover}; }}
/* The remove-window button is a glyph in a small box: no padding, or the
   glyph has no room and the button reads as an empty square. */
QPushButton#WindowRemove {{
    background: transparent; border: {border}px solid {t.line};
    color: {t.text_dim}; padding: 0; font-size: 14px;
    border-radius: {control}px;
}}
QPushButton#WindowRemove:hover {{
    background: {t.surface_alt}; color: {t.text};
}}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTimeEdit {{
    background: {t.input_bg}; border: {border}px solid {t.line};
    border-radius: {control}px; padding: 6px 8px;
    selection-background-color: {t.accent}; selection-color: {t.accent_text};
}}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus,
QTimeEdit:focus {{ border: {border}px solid {t.accent}; }}
/* A platform stepper or drop-down arrow drawn inside a themed, rounded field
   lands half outside the border: two hairlines or a bracket on the edge,
   which reads as a stray mark and makes the field look unlike every other
   input. The stylesheet removes both; the widgets draw the one mark that
   belongs there, a chevron on the reading edge (see widgets.ComboBox). */
QSpinBox::up-button, QSpinBox::down-button,
QTimeEdit::up-button, QTimeEdit::down-button,
QComboBox::drop-down {{
    width: 0; border: 0; background: transparent;
}}
/* Room for that chevron, on the side the reading starts from. */
QComboBox {{ padding: 6px 22px 6px 8px; }}
QComboBox[rtl="true"] {{ padding: 6px 8px 6px 22px; }}
QComboBox QAbstractItemView {{
    background: {t.input_bg}; border: {border}px solid {t.line};
    selection-background-color: {t.accent};
    selection-color: {t.accent_text};
}}
QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; }}
QGroupBox {{
    border: {border}px solid {t.line}; border-radius: {card}px; margin-top: 14px;
    padding: 12px 10px 10px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 10px; padding: 0 4px;
    color: {t.text_dim}; font-size: 11.5px;
}}
QScrollArea {{ border: 0; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.scrollbar}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QMenu {{
    background: {t.surface}; border: {border}px solid {t.line}; padding: 6px;
}}
QMenu::item {{ padding: 6px 18px; border-radius: {max(2, control // 2)}px; }}
QMenu::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
QMenu::separator {{ height: 1px; background: {t.line}; margin: 5px 8px; }}
QStatusBar {{ color: {t.text_dim}; }}
QToolTip {{
    background: {t.surface_alt}; color: {t.text};
    border: {border}px solid {t.line}; padding: 5px;
}}
"""
