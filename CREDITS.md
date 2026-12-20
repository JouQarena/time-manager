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

Nothing else in this repository is third-party material: the icons, the
browser extension and the fonts are the project's own.
