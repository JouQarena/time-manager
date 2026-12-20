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

ALLOWED_EXTENSIONS = (".mp3", ".wav", ".ogg", ".oga", ".flac", ".m4a", ".aac", ".opus")
MAX_SOUND_BYTES = 25 * 1024 * 1024

#: Settings key holding the stored sound, "" for silence.
SETTING_KEY = "study_sound_path"


class SoundLibrary:
    """Private, deduplicated storage for the one study sound."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser()

    def import_sound(self, source: str | Path) -> tuple[Path, str]:
        """Copy an audio file in; returns (stored path, sha256)."""
        src = Path(source).expanduser().resolve(strict=True)
        if not src.is_file() or src.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError(
                "Choose an audio file (mp3, wav, ogg, flac, m4a, aac, opus)."
            )
        size = src.stat().st_size
        if size == 0:
            raise ValueError("That audio file is empty.")
        if size > MAX_SOUND_BYTES:
            raise ValueError("That audio file is larger than 25 MB.")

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

    def remove_file(self, path: str | Path) -> None:
        """Delete a stored sound (never anything outside the library)."""
        target = Path(path).resolve()
        if self.root.resolve() in target.parents:
            target.unlink(missing_ok=True)
