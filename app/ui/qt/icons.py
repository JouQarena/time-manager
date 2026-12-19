"""Icons: the ones drawn here, and the real ones a target brings with it.

The drawn icons are the app's own identity (tray, window). `IconCache` is for
the rule rows: a website's favicon as the browser reported it, or an
executable's own icon, both cached under the profile. Nothing is fetched.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
from pathlib import Path

from PySide6.QtCore import QFileInfo, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QPainter, QPen,
                           QPixmap)
from PySide6.QtWidgets import QFileIconProvider

from app.config.settings import profile_dir
from app.ui.qt.theme import TRAY_ICON_COLORS

log = logging.getLogger(__name__)


def app_icon(size: int = 128, role: str = "ok", badge: str = "") -> QIcon:
    """A rounded square with a clock face (and an optional status dot)."""
    return QIcon(pixmap(size, role=role, badge=badge))


def pixmap(size: int = 64, *, role: str = "ok", badge: str = "") -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing, True)

    base = QColor(TRAY_ICON_COLORS.get(role, TRAY_ICON_COLORS["ok"]))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(base))
    margin = size * 0.06
    painter.drawRoundedRect(
        QRectF(margin, margin, size - 2 * margin, size - 2 * margin),
        size * 0.22, size * 0.22,
    )

    # clock face
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 235), max(1.4, size * 0.075)))
    radius = size * 0.28
    painter.drawEllipse(QRectF(size / 2 - radius, size / 2 - radius, radius * 2, radius * 2))
    # hands (10:10)
    painter.drawLine(
        int(size / 2), int(size / 2), int(size / 2), int(size / 2 - radius * 0.6)
    )
    painter.drawLine(
        int(size / 2), int(size / 2),
        int(size / 2 + radius * 0.5), int(size / 2 + radius * 0.28),
    )

    if badge:
        font = QFont()
        font.setBold(True)
        font.setPixelSize(int(size * 0.42))
        painter.setFont(font)
        painter.setPen(QPen(QColor(255, 255, 255)))
        painter.drawText(
            QRectF(0, size * 0.52, size, size * 0.42),
            Qt.AlignHCenter | Qt.AlignVCenter, badge,
        )
    painter.end()
    return pix


# --------------------------------------------------------------- real icons
class IconCache:
    """The target's own icon, cached in the profile.

    Website icons arrive from the extension as a data: URL (the browser reads
    the favicon of the tab it is already on, so nothing is fetched by the
    agent). Application icons are read from the executable with Qt's
    QFileIconProvider. Both are written to `icons/` under the profile, keyed by
    target, so a restart reads a file instead of re-reading the executable, and
    a changed icon replaces it. Nothing is invented: a target with no icon gets
    the rule's initial from the widget, never a stand-in brand mark.
    """

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or (profile_dir() / "icons")
        self._memory: dict[str, QPixmap] = {}

    def _file(self, key: str) -> Path:
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
        return self.directory / f"{digest}.png"

    def get(self, key: str) -> QPixmap | None:
        if key in self._memory:
            return self._memory[key]
        path = self._file(key)
        if path.is_file():
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self._memory[key] = pixmap
                return pixmap
        return None

    def _store(self, key: str, pixmap: QPixmap | None) -> QPixmap | None:
        if pixmap is None or pixmap.isNull():
            return None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            pixmap.save(str(self._file(key)), "PNG")
        except OSError:
            log.debug("Could not cache the icon for %s.", key, exc_info=True)
        self._memory[key] = pixmap
        return pixmap

    def store_data_url(self, key: str, data_url: str) -> QPixmap | None:
        """A browser's favicon, already validated as an inline image."""
        if not data_url:
            return None
        _, _, payload = data_url.partition(",")
        try:
            raw = base64.b64decode(payload, validate=False)
        except (ValueError, binascii.Error):
            return None
        pixmap = QPixmap()
        if not pixmap.loadFromData(raw):
            return None
        return self._store(key, pixmap)

    def store_executable(self, key: str, executable_path: str) -> QPixmap | None:
        """The executable's own icon, as Windows draws it."""
        if not executable_path:
            return None
        path = Path(executable_path)
        if not path.is_file():
            return None
        try:
            icon = QFileIconProvider().icon(QFileInfo(str(path)))
        except Exception:  # noqa: BLE001 - a missing shell is not an error here
            log.debug("No icon provider for %s.", executable_path, exc_info=True)
            return None
        if icon.isNull():
            return None
        return self._store(key, icon.pixmap(64, 64))


def running_executable_paths() -> dict[str, str]:
    """Image name (lowercase) -> full path, for what is running right now."""
    try:
        import psutil
    except ImportError:  # pragma: no cover - psutil is a hard dependency
        return {}
    out: dict[str, str] = {}
    for process in psutil.process_iter(["exe"]):
        try:
            path = process.info.get("exe") or ""
        except (psutil.Error, OSError):  # pragma: no cover - races are normal
            continue
        if not path:
            continue
        name = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
        out.setdefault(name, path)
    return out
