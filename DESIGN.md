# Design direction

Time Manager is a desk utility that runs all day next to someone's schoolwork or
job, so the interface is quiet: one column of rule cards, one column of status
panels, and colour spent only on state.

Design Read: a desktop dashboard for one person managing their own screen time,
in a calm, dense, informational style, dials ENERGY 1 / RHYTHM 1 / MOTION 1.

This file records the decisions that a later change must not undo by accident.
The rules that police it are the anti-slop checklist (no em dashes, real states,
WCAG AA contrast, every control does something).

## Palette

**Why this palette: one indigo accent marks the single thing to press on each
screen, and the four status colours keep their everyday meanings (green is fine,
amber warns, red is a limit) so a chip can be read without reading it.**

Two palettes ship, and both are complete:

| Role | Dark | Light |
| --- | --- | --- |
| window | `#12141f` | `#f5f6fa` |
| card / panel | `#191d2e` | `#ffffff` |
| chip, security banner, tour bubble | `#1e2337` | `#e9ecf5` |
| border and separator | `#2a3050` | `#cfd6e6` |
| body text | `#eef1fb` | `#14161f` |
| secondary text | `#98a0bd` | `#565e78` |
| accent (buttons, focus ring) | `#4f5fe0` | `#3f4fc4` |
| ok | `#43c59e` | `#26745a` |
| warn | `#f0b429` | `#875800` |
| bad | `#e05252` | `#be2b2b` |
| info | `#5a6ae8` | `#3d4dc3` |
| muted | `#98a0bd` | `#596179` |
| pause banner | `#3a2f14` on `#f6d98a` | `#fdf1d0` on `#6b4b00` |

The hues do not change between themes, only their lightness, so a red chip means
the same thing in both and the app does not become a different product at dusk.

Both themes are for the same person in two rooms: light for daylight next to a
textbook, dark for the evening, and `System` follows Windows so the app stops
being the brightest window on the desktop.

## Contrast, measured

`tests/test_theme_contrast.py` measures every pair the UI paints, in both
palettes: 4.5:1 for text, 3:1 for the non-text parts of a control.

| Pair | Dark | Light |
| --- | --- | --- |
| body text on a card | 14.81:1 | 18.04:1 |
| secondary text on a chip | 6.00:1 | 5.44:1 |
| bad on a chip | 4.89:1 | 4.98:1 |
| info on a chip | 4.84:1 | 5.83:1 |
| warn on a chip | 8.34:1 | 5.19:1 |
| ok on a chip | 7.19:1 | 4.77:1 |
| pause banner text | 9.53:1 | 7.09:1 |
| button label on the accent | 5.19:1 | 6.72:1 |
| bad progress bar on its track | 4.54:1 | 4.62:1 |

The dark chip used to fail: red measured 4.07:1 and indigo 3.45:1 against the
chip background (the audit quoted the indigo as 3.5). Both values moved, the
hues did not.

## Type and shape

- Segoe UI first, then the platform sans: this is a Windows app, and the same
  family carries the Arabic UI, which a second typeface would not.
- One radius scale, 8 px for controls and 12 px for cards and panels, so a
  rounded corner always means the same thing.
- The identity motif is a drawn clock face, the same one in the app icon and the
  tray icon; there is no logo and no illustration anywhere.

## Rules for later changes

1. No widget hardcodes a colour. A widget names a role (`role="bad"`,
   `level="warn"`) and `app/ui/qt/theme.py` supplies the value, which is what
   makes a theme switch one call and keeps both palettes honest.
2. A new colour needs a row in both palettes and a line in the contrast test.
3. A new screen is checked in both themes before it ships.
