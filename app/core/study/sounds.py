"""The study sound: one file he picks, kept in a private library.

He asked for rain while he studies. No audio ships with the app: nothing is
bundled, downloaded or synthesised into a fake rain loop, because a sound is a
thing he chooses, not a thing the app decides for him. This module is the
plumbing that makes that choice stick:

* copy the file he picks into the profile's `sound-library` folder, named by a
  hash of its contents, so moving or deleting the original later changes
  nothing and picking the same file twice does not double the disk;
* refuse anything that is not an audio file, is empty, or is absurdly large;
* remember the stored path in settings; an empty path means silence, which is
  the default.

Playback itself lives in the Qt layer, because that is the only place with an
audio device.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

AUDIO_EXTENSIONS = (".mp3", ".wav", ".ogg", ".oga", ".flac", ".m4a", ".aac", ".opus")
#: An ordinary video is an acceptable source: only its audio track is played,
#: and its picture is never shown. The file is copied whole, because the app
#: has no audio extractor of its own and a video he moves later must not break
#: the session sound.
VIDEO_EXTENSIONS = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi")
ALLOWED_EXTENSIONS = AUDIO_EXTENSIONS + VIDEO_EXTENSIONS
MAX_SOUND_BYTES = 25 * 1024 * 1024
MAX_VIDEO_BYTES = 512 * 1024 * 1024

#: Settings key holding a sound he chose himself. "" means "use the built-in".
SETTING_KEY = "study_sound_path"
#: Settings key for the on/off switch. Default on: a session has rain without
#: him choosing anything, which is what he asked for.
ENABLED_KEY = "study_sound_enabled"
#: The built-in sound's file name inside `assets/`.
BUILTIN_NAME = "rain-loop.wav"


def sound_backend(path: str | Path) -> str:
    """Which player this file goes through: "effect" or "media".

    A WAV plays through QSoundEffect, which repeats the sample buffer in the
    audio thread with no gap between passes, so the built-in rain's crossfaded
    loop point stays seamless. Everything else — compressed audio and any video
    container — goes through QMediaPlayer, whose looping can leave a short gap
    at the loop point on some formats; that is the honest trade for playing a
    file Qt's effect player cannot take at all.
    """
    return "effect" if str(path).lower().endswith(".wav") else "media"


def builtin_sound_path() -> Path:
    """Where the bundled rain loop lives, from source or from a frozen build."""
    from app.resources import rain_loop_path

    return rain_loop_path()


class SoundLibrary:
    """Private, deduplicated storage for the one study sound."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser()

    def import_sound(self, source: str | Path) -> tuple[Path, str]:
        """Copy an audio or video file in; returns (stored path, sha256)."""
        src = Path(source).expanduser().resolve(strict=True)
        if not src.is_file() or src.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError(
                "Choose an audio or video file (mp3, wav, ogg, flac, m4a, aac, "
                "opus, mp4, m4v, mov, mkv, webm, avi)."
            )
        size = src.stat().st_size
        if size == 0:
            raise ValueError("That file is empty.")
        limit = (MAX_VIDEO_BYTES if src.suffix.lower() in VIDEO_EXTENSIONS
                 else MAX_SOUND_BYTES)
        if size > limit:
            raise ValueError(
                f"That file is larger than {limit // (1024 * 1024)} MB."
            )

        digest = hashlib.sha256()
        with src.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        sha = digest.hexdigest()

        self.root.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", src.stem).strip("._-")[:60] or "sound"
        target = self.root / f"{stem}-{sha[:12]}{src.suffix.lower()}"
        if target.is_file():
            return target, sha

        fd, temp_name = tempfile.mkstemp(prefix=".import-", suffix=src.suffix.lower(),
                                         dir=self.root)
        os.close(fd)
        temp = Path(temp_name)
        try:
            shutil.copy2(src, temp)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
        return target, sha

    def bundled_copy(self, destination: Path | None = None) -> Path | None:
        """Copy the built-in rain into the library (None when it is missing)."""
        source = builtin_sound_path()
        if not source.is_file():
            return None
        target = destination or (self.root / BUILTIN_NAME)
        self.root.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            shutil.copy2(source, target)
        return target

    def remove_file(self, path: str | Path) -> None:
        """Delete a stored sound (never anything outside the library)."""
        target = Path(path).resolve()
        if self.root.resolve() in target.parents:
            target.unlink(missing_ok=True)
