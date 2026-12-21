"""Does this file carry an audio track at all?

He wants to use an ordinary video as the study sound: the app plays its audio
track and never shows the picture. That only works if the file has an audio
track, so the picker asks Qt once, before the file is copied anywhere, and
refuses a silent video with a plain reason instead of playing nothing.

Qt's media backend (FFmpeg in the packaged build) reports `hasAudio()` once the
file is loaded. Loading is asynchronous, so this waits briefly on a local event
loop; a file that never loads is reported as unreadable rather than guessed at.
"""

from __future__ import annotations

from PySide6.QtCore import QEventLoop, QTimer, QUrl


def audio_problem(path: str, *, timeout_ms: int = 2500) -> str | None:
    """None when the file has an audio track, else the i18n key to show."""
    from PySide6.QtMultimedia import QMediaPlayer

    player = QMediaPlayer()
    loop = QEventLoop()
    state = {"status": None}

    def on_status(status) -> None:
        if status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia,
                      QMediaPlayer.InvalidMedia):
            state["status"] = status
            loop.quit()

    player.mediaStatusChanged.connect(on_status)
    player.setSource(QUrl.fromLocalFile(path))
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)
    if state["status"] is None:
        loop.exec()
    timer.stop()
    status = state["status"]
    has_audio = False
    try:
        has_audio = bool(player.hasAudio())
    except Exception:  # noqa: BLE001 - an unloaded player cannot answer
        has_audio = False
    error = player.error()
    player.setSource(QUrl())
    player.deleteLater()

    if status is None or error not in (QMediaPlayer.NoError,):
        return "set.study_sound_unreadable"
    if status == QMediaPlayer.InvalidMedia:
        return "set.study_sound_unreadable"
    if not has_audio:
        return "set.study_sound_no_audio"
    return None
