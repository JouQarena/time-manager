# Credits

## Study sound: rain loop

`assets/rain-loop.wav` is the sound a study session plays by default.

| | |
| --- | --- |
| Title | Rain on concrete (BigSoundBank sound #1289) |
| Author | Joseph SARDIN |
| Source | https://bigsoundbank.com/rain-on-concrete-s1289.html |
| Licence | CC0 1.0 Universal (public domain dedication) |
| Licence pages | https://bigsoundbank.com/rain-on-concrete-s1289.html (the sound's own page: "CC0 (public domain)") and https://bigsoundbank.com/licenses.html (CC0 1.0 Universal: copy, share, distribute in any format, adapt, remix, commercial use, no permission needed) |

Attribution is not required under CC0. The author asks only that a credit is
given where it is easy, so here it is: **Additional sounds: Joseph SARDIN -
BigSoundBank.com**.

What was changed: the original field recording (WAV, 24-bit mono, 48 kHz,
80.776 s) was trimmed to 76.776 s and made into a seamless loop by folding its
last 4 seconds back over its first 4 seconds with an equal-power crossfade,
given a slow level ride of under 3 dB, gently compressed and peak-limited, and
loudness-normalised to about -25 LUFS integrated with a -1.6 dBTP true peak.
It ships as PCM 16-bit mono 48 kHz WAV (7.0 MiB) so no codec delay sits at the
head of the loop: the first sample a player decodes is the first audio sample.
The loop point is smooth (the jump from the last sample to the first is well
under the signal's own sample-to-sample steps), and it is played through
`QSoundEffect`, which repeats the loaded buffer in the audio thread without a
gap.

## Typefaces

`assets/fonts/` carries four Arabic-capable faces, offered as a choice in
Settings. Each was downloaded from the Google Fonts repository folder that
holds the family's own licence file, and each licence file ships beside the
font in `assets/fonts/licenses/`.

| Family | Files | Source (font + licence) | Licence |
| --- | --- | --- | --- |
| Noto Sans Arabic | `NotoSansArabic.ttf` (variable) | https://github.com/google/fonts/tree/main/ofl/notosansarabic | SIL Open Font License 1.1 |
| IBM Plex Sans Arabic | `IBMPlexSansArabic-Regular.ttf`, `-Bold.ttf` | https://github.com/google/fonts/tree/main/ofl/ibmplexsansarabic | SIL Open Font License 1.1 |
| Tajawal | `Tajawal-Regular.ttf`, `-Bold.ttf` | https://github.com/google/fonts/tree/main/ofl/tajawal | SIL Open Font License 1.1 |
| Almarai | `Almarai-Regular.ttf`, `-Bold.ttf` | https://github.com/google/fonts/tree/main/ofl/almarai | SIL Open Font License 1.1 |
| Cairo | `Cairo.ttf` (variable) | https://github.com/google/fonts/tree/main/ofl/cairo | SIL Open Font License 1.1 |

The OFL allows redistribution, including inside a packaged application, with
the licence text and the copyright notice kept alongside the font, and with
the font not sold on its own. Nothing here is modified: the files ship byte
for byte as published, and the app only names them.

Nothing else in this repository is third-party material: the icons and the
browser extension are the project's own.
