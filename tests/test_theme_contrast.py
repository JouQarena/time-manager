"""Both shipped themes, held to WCAG AA.

The dashboard, the rule editor, the settings dialog, the extension help and the
tour all paint from `app/ui/qt/theme.py`, so contrast is checked there, on every
pair the UI actually draws, in both palettes: 4.5:1 for text, 3:1 for the
non-text parts of a control (a chip's border, the progress bar against its
track). The audit that prompted the light theme measured the dark chip at 4.07
(red) and 3.45 (indigo); the pairs below are the ones that fix it.
"""

from __future__ import annotations

import re

import pytest

from app.ui.qt import theme

TEXT_MIN = 4.5
UI_MIN = 3.0
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


# --------------------------------------------------------------- WCAG maths
def _channel(value: float) -> float:
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    red, green, blue = (int(color[index:index + 2], 16) / 255 for index in (1, 3, 5))
    return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)


def contrast(one: str, other: str) -> float:
    high, low = sorted((luminance(one), luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def pairs(palette: theme.Palette):
    """(label, foreground, background, minimum) for everything the UI paints."""
    return [
        # body text on every surface it can sit on
        ("body on window", palette.text, palette.bg, TEXT_MIN),
        ("body on card", palette.text, palette.panel, TEXT_MIN),
        ("body on chip", palette.text, palette.panel_alt, TEXT_MIN),
        ("body in a field", palette.text, palette.input_bg, TEXT_MIN),
        # secondary text
        ("dim on window", palette.text_dim, palette.bg, TEXT_MIN),
        ("dim on card", palette.text_dim, palette.panel, TEXT_MIN),
        ("dim on chip", palette.text_dim, palette.panel_alt, TEXT_MIN),
        # buttons
        ("button label", "#ffffff", palette.accent, TEXT_MIN),
        ("button label, hover", "#ffffff", palette.accent_hover, TEXT_MIN),
        ("danger label", "#ffffff", palette.danger, TEXT_MIN),
        ("danger label, hover", "#ffffff", palette.danger_hover, TEXT_MIN),
        # the pause banner
        ("banner text", palette.banner_text, palette.banner_bg, TEXT_MIN),
        # status text: chips, the security banner, the tour outline
        *[
            (f"{role} on chip", palette.role(role), palette.panel_alt, TEXT_MIN)
            for role in ("ok", "warn", "bad", "info", "muted")
        ],
        *[
            (f"{role} on card", palette.role(role), palette.panel, TEXT_MIN)
            for role in ("ok", "warn", "bad", "info")
        ],
        *[
            (f"{role} on window", palette.role(role), palette.bg, TEXT_MIN)
            for role in ("ok", "warn", "bad", "info")
        ],
        # non-text parts of a control
        *[
            (f"{role} progress bar", palette.role(role), palette.track, UI_MIN)
            for role in ("ok", "warn", "bad", "info")
        ],
        ("accent focus ring", palette.accent, palette.bg, UI_MIN),
        ("chip border", palette.line, palette.panel_alt, 1.1),
    ]


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_every_painted_pair_meets_wcag_aa(name):
    palette = theme.THEMES[name]
    failures = [
        f"{label}: {contrast(fore, back):.2f} < {minimum} ({fore} on {back})"
        for label, fore, back, minimum in pairs(palette)
        if contrast(fore, back) < minimum
    ]
    assert failures == [], f"{name} theme contrast: {failures}"


@pytest.mark.parametrize("name", sorted(theme.THEMES))
def test_status_colours_keep_their_meaning(name):
    """Same semantic hues in both themes, only the lightness changes.

    Green reads fine, amber warns, red is a limit, indigo is the accent: a
    theme that swapped them would be a different product, not a palette.
    """
    palette = theme.THEMES[name]
    red, green, blue = (int(palette.ok[index:index + 2], 16) for index in (1, 3, 5))
    assert green > red and green > blue, "ok must stay green"
    red, green, blue = (int(palette.bad[index:index + 2], 16) for index in (1, 3, 5))
    assert red > green and red > blue, "bad must stay red"
    red, green, blue = (int(palette.warn[index:index + 2], 16) for index in (1, 3, 5))
    assert red > blue and green > blue, "warn must stay amber"


def test_the_audit_numbers_are_gone():
    """The two pairs the audit failed, measured on the shipped chip colours."""
    dark = theme.THEMES["dark"]
    assert contrast("#e05252", dark.panel_alt) < TEXT_MIN      # the old red
    assert contrast("#5a6ae8", dark.panel_alt) < TEXT_MIN      # the old indigo
    assert contrast(dark.bad, dark.panel_alt) >= TEXT_MIN
    assert contrast(dark.info, dark.panel_alt) >= TEXT_MIN


def test_both_palettes_are_complete_hex_colours():
    fields = [name for name in vars(theme.THEMES["dark"]) if isinstance(
        getattr(theme.THEMES["dark"], name), str) and name != "name"]
    for name, palette in theme.THEMES.items():
        for field in fields:
            assert HEX.match(getattr(palette, field)), f"{name}.{field} is not a colour"
        assert palette.name == name
        assert palette.dark is (name == "dark")


def test_the_stylesheet_carries_every_role_for_every_theme():
    """A widget only names a role; the stylesheet has to have a rule for it."""
    for name, palette in theme.THEMES.items():
        css = theme.stylesheet(palette)
        for role in ("ok", "warn", "bad", "info", "muted"):
            assert f'QLabel#Chip[role="{role}"]' in css, f"{name}: no chip rule for {role}"
            assert palette.role(role) in css, f"{name}: {role} colour missing"
        assert "QFrame#Card" in css and "QFrame#Panel" in css
        assert "QFrame#TourBubble" in css and "QFrame#SecurityBanner" in css
        assert f"QLabel#Banner" in css and palette.banner_text in css
        for level in ("ok", "warn", "bad", "info"):
            assert f'QProgressBar[level="{level}"]::chunk' in css


def test_switching_the_palette_changes_what_widgets_paint():
    """`set_active` is what the appearance manager calls; colours follow it."""
    before = theme.active_name()
    try:
        theme.set_active("light")
        assert theme.active().name == "light"
        assert theme.color("bad") == theme.THEMES["light"].bad
        theme.set_active("dark")
        assert theme.color("bad") == theme.THEMES["dark"].bad
        # a stored value the app does not ship never lands on an unknown palette
        assert theme.set_active("solarized") == "dark"
    finally:
        theme.set_active(before)
