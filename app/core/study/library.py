"""The study PDF library: one private copy of every document a plan needs.

A plan names a document per subject ("المنطق.pdf"). Opening whatever path the
user picked that afternoon is fragile in three ways that all cost him work:

* he moves, renames or deletes the file and the sitting opens nothing,
* two subjects can point at two different copies of the same book, and the page
  he stopped at is remembered per path,
* a backup restores the database, so progress rows come back pointing at files
  the backup never contained.

So a chosen PDF is copied once into `study/` inside the profile, named after its
content (a short SHA-256 prefix), and the database points at that copy. The
copy is what the backup includes, what the reader opens, and what the page
counter is keyed by. The user's original is left exactly where it was; its path
is remembered as `source_path` only so the screen can say where it came from.

The copy is atomic (write a temp file in the same directory, then rename) and
deduplicated by digest, so importing the same book twice costs one file.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

PDF_MAGIC = b"%PDF-"
#: How much of the file to read to find the header. The specification allows
#: leading junk before `%PDF-`, but every real document has it in the first
#: kilobyte, and scanning a whole book for a header is not worth it.
HEADER_BYTES = 4096


class LibraryError(ValueError):
    """The chosen file cannot be added to the library."""


@dataclass(frozen=True)
class LibraryCopy:
    """Where a document now lives, and where it came from."""

    path: Path
    source: Path
    digest: str
    copied: bool  # False when the library already had this exact file

    @property
    def label(self) -> str:
        return self.path.name


def _safe_stem(stem: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return (cleaned or "study-document")[:80]


def looks_like_pdf(path: Path) -> bool:
    """True when the file starts with a PDF header (never raises)."""
    try:
        with path.open("rb") as stream:
            return PDF_MAGIC in stream.read(HEADER_BYTES)
    except OSError:
        return False


def digest_of(path: Path) -> str:
    """SHA-256 of the whole file, read in chunks so a big book stays cheap."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class StudyLibrary:
    """A directory of PDFs the app owns, plus the rules for adding to it."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    # ------------------------------------------------------------------ reads
    def exists(self) -> bool:
        return self.root.is_dir()

    def path_for(self, source: str | Path) -> Path:
        """The library path a given file would get, without copying it."""
        source_path = Path(source).expanduser()
        digest = digest_of(source_path)
        return self.root / f"{_safe_stem(source_path.stem)}-{digest[:16]}.pdf"

    def is_inside(self, path: str | Path) -> bool:
        try:
            Path(path).resolve().relative_to(self.root.resolve())
        except (OSError, ValueError):
            return False
        return True

    def files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(self.root.glob("*.pdf"))

    # ----------------------------------------------------------------- writes
    def import_pdf(self, source: str | Path) -> LibraryCopy:
        """Copy `source` into the library and return the stable copy.

        Raises LibraryError for anything the reader could not open later: a
        missing file, a directory, or something that is not a PDF at all.
        """
        source_path = Path(source).expanduser()
        if not source_path.exists():
            raise LibraryError("That file is not there any more.")
        if not source_path.is_file():
            raise LibraryError("Choose a PDF file, not a folder.")
        if source_path.suffix.lower() != ".pdf":
            raise LibraryError("The session file must be a PDF.")
        if not looks_like_pdf(source_path):
            raise LibraryError("The selected file does not appear to be a PDF.")

        if self.is_inside(source_path):
            # Already ours: keep it, so re-saving a sitting does not copy the
            # file onto itself under a second name.
            return LibraryCopy(
                path=source_path, source=source_path,
                digest=digest_of(source_path), copied=False,
            )

        digest = digest_of(source_path)
        target = self.root / f"{_safe_stem(source_path.stem)}-{digest[:16]}.pdf"
        if target.is_file():
            return LibraryCopy(path=target, source=source_path, digest=digest, copied=False)

        self.root.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(prefix=".import-", suffix=".pdf", dir=self.root)
        os.close(handle)
        temp_path = Path(temp_name)
        try:
            shutil.copy2(source_path, temp_path)
            if not looks_like_pdf(temp_path):
                raise LibraryError("The copy is not readable as a PDF.")
            os.replace(temp_path, target)
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass
        return LibraryCopy(path=target, source=source_path, digest=digest, copied=True)

    def adopt_existing(self, path: str | Path) -> LibraryCopy:
        """Bring a path that is already stored in the database into the library.

        Older profiles hold the absolute path of the file the user picked. The
        first time such a path is used it is copied in, and the caller moves
        the stored path (and the page progress with it) to the copy.
        """
        return self.import_pdf(path)

    def prune(self, keep: set[str]) -> list[Path]:
        """Delete library files not in `keep` (absolute paths as strings)."""
        wanted = {str(Path(item)) for item in keep}
        removed: list[Path] = []
        for path in self.files():
            if str(path) not in wanted:
                try:
                    path.unlink()
                    removed.append(path)
                except OSError:
                    continue
        return removed
