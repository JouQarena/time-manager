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

**Why this palette: one accent marks the single thing to press on each screen,
and the four status colours keep their everyday meanings (green is fine, amber
warns, red is a limit), so a chip can be read without reading it.**

Three themes ship, all complete, all selectable from Settings, Appearance or
the header button. They are the owner's three directions:

| | Light and airy | Deep navy | Windows Fluent (light) |
| --- | --- | --- | --- |
| page | `#FFFFFF` | `#0E1220` | `#F3F3F3` |
| surface (card) | `#F6F7FB` | `#171C2C` | `#FFFFFF` |
| chip / banner surface | `#ECEFF6` | `#1F2536` | `#F3F3F3` |
| border | `#E2E5EE` | `#2A3247` | `#D6D6D6` |
| text | `#161A22` | `#EDF0F7` | `#1A1A1A` |
| secondary text | `#5B6478` | `#98A2B8` | `#5D5D5D` |
| accent | `#2A63F2` | `#5B8CFF` | `#0067C0` |
| label on accent | `#FFFFFF` | `#0E1220` | `#FFFFFF` |
| radii (control / card) | 12 / 12 px | 10 / 10 px | 4 / 4 px |

Two deviations from the given tokens, both forced by contrast and both recorded
here rather than hidden in code:

- The airy accent is `#2A63F2`, not `#2F6BFF`: white text on `#2F6BFF` measures
  4.499:1, under the 4.5:1 floor, and the nudge keeps the hue.
- The navy accent takes dark text (`#0E1220`) instead of white: white on
  `#5B8CFF` is 3.16:1, dark is 5.90:1.

Status colours are set per theme so they clear 4.5:1 on the chip surface of
that theme: ok `#287A4C` / `#349E63` / `#2A7E4F`, warn `#9B5C00` / `#CC7900` /
`#A05F00`, bad `#C42828` / `#E06565` / `#C42828`, info `#3E50B3` / `#7A87D1` /
`#3E50B3` for airy / navy / fluent.

Every colour and radius lives in `app/ui/qt/theme.py` as one `Tokens` record per
theme. Components hold no value: they name a role, so replacing a palette is a
change to that file and nothing else.

## Contrast, measured

`tests/test_theme_contrast.py` measures every pair the UI paints, in all three
themes: 4.5:1 for text, 3:1 for the non-text parts of a control.

| Pair | Airy | Navy | Fluent |
| --- | --- | --- | --- |
| body text on a card | 16.28:1 | 14.86:1 | 17.40:1 |
| secondary text on a chip | 5.16:1 | 5.96:1 | 5.93:1 |
| bad on a chip | 4.96:1 | 4.52:1 | 5.14:1 |
| info on a chip | 6.07:1 | 4.52:1 | 6.30:1 |
| ok on a chip | 4.59:1 | 4.52:1 | 4.51:1 |
| warn on a chip | 4.65:1 | 4.58:1 | 4.58:1 |
| pause banner text | 7.49:1 | 11.17:1 | 7.84:1 |
| label on the accent | 5.04:1 | 5.90:1 | 5.67:1 |

The dark chip this replaced measured 4.07:1 (red) and 3.45:1 (indigo) on its own
background; those two values are asserted as failures in the test so the fix
cannot silently regress.

## Type and shape

- Segoe UI first, then the platform sans: this is a Windows app, and the same
  family carries the Arabic UI, which a second typeface would not.
- Radii come from the theme (12 / 10 / 4 px), so a rounded corner means the
  same thing within a theme and nothing is hand-set in a widget.
- The identity motif is a drawn clock face, the same one in the app icon and the
  tray icon; there is no logo and no illustration anywhere.

## Rules for later changes

1. No widget hardcodes a colour. A widget names a role (`role="bad"`,
   `level="warn"`) and `app/ui/qt/theme.py` supplies the value, which is what
   makes a theme switch one call and keeps both palettes honest.
2. A new colour or radius needs a field in `Tokens`, a value in all three
   themes, and a line in the contrast test.
3. A new screen is checked in all three themes before it ships.
4. Dialog button text comes from the catalog (`dlg.save`, `dlg.cancel`,
   `dlg.close`). Qt's own Save/Cancel/Close stay English under an Arabic
   locale, so a button labelled by Qt is a bug.
5. Under RTL a progress bar fills from the right (`sync_bar_direction`), and
   every table column carries a minimum width, because a grid clips its last
   column when the layout is mirrored.
6. No platform sub-control is painted inside a field. A stepper or a
   drop-down arrow drawn in a themed, rounded field lands half outside the
   border as two hairlines or a bracket, which reads as a stray mark and makes
   the field look unlike every other input. A spin box shows its value and its
   unit (typing, the arrow keys and the wheel still change it); a combo draws
   its own chevron from the theme's text colour, on the reading edge, so the
   mark is the same in all three themes and flips with the layout direction
   (`widgets.ComboBox`). Every input in a dialog then takes one measured
   height (`widgets.match_input_height`): Qt's own hint reserves stepper and
   arrow space, which left those fields a few pixels taller than the text
   fields beside them even with an identical border and padding.
