"""The allow-list decision for a running study session.

Ordinary rules say "this app may be used for N minutes". A study session says
the opposite: while it runs, only the listed applications may be open, and
everything else the user owns is asked to close. That inversion is the whole
reason this module exists instead of reusing `KillPolicy`.

What can never be closed, whatever the allow-list says:

* Windows-critical images (`PROTECTED_EXES`) and pids 1-4,
* anything the user listed as extra-protected in Settings,
* Time Manager itself, its helpers and the study PDF reader it launches.

The decision is pure: a snapshot goes in, a plan comes out, nothing is killed
here. `app.core.study.runner` executes it through `ProcessCloser`.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from app.core.enforcement.policy import PROTECTED_EXES
from app.core.monitoring.processes import ProcessInfo, SystemSnapshot
from app.core.rules.matcher import normalize_executable


def _self_names() -> frozenset[str]:
    """Image names that are this application (frozen or scripted)."""
    names: set[str] = set()
    for candidate in (sys.executable, sys.argv[0] if sys.argv else ""):
        if candidate:
            names.add(Path(candidate).name.lower())
    return frozenset(names)


@dataclass(frozen=True)
class AllowlistDecision:
    """Who closes, and who is spared and why."""

    to_close: tuple[ProcessInfo, ...] = ()
    protected: tuple[tuple[ProcessInfo, str], ...] = ()
    allowed_running: tuple[ProcessInfo, ...] = ()

    def with_extra_targets(
        self, extra: tuple[ProcessInfo, ...]
    ) -> "AllowlistDecision":
        """Move processes the list had allowed into "close" as well.

        Used for the one case the allow-list cannot decide on its own: a
        sitting that restricts websites while the extension is not connected.
        The browser may well be on the application list (it usually is: he
        needs it to read the allowed sites), but with nothing able to enforce
        the site setting it has to close for the length of the sitting.

        Only processes this decision had *allowed* can be added; anything
        protected, or already being closed, is untouched.
        """
        allowed_pids = {process.pid for process in self.allowed_running}
        additions = tuple(process for process in extra if process.pid in allowed_pids)
        if not additions:
            return self
        added = {process.pid for process in additions}
        return AllowlistDecision(
            to_close=self.to_close + additions,
            protected=self.protected,
            allowed_running=tuple(
                process for process in self.allowed_running if process.pid not in added
            ),
        )

    @property
    def pids_to_close(self) -> tuple[int, ...]:
        return tuple(sorted(process.pid for process in self.to_close))

    @property
    def has_work(self) -> bool:
        return bool(self.to_close)


class AllowlistPolicy:
    """Decide which running processes are outside the session's allow-list."""

    def __init__(
        self,
        *,
        extra_protected: frozenset[str] = frozenset(),
        self_pid: int | None = None,
        always_allowed: tuple[str, ...] = (),
    ) -> None:
        self._extra = frozenset(str(name).lower() for name in extra_protected)
        self._self_pid = os.getpid() if self_pid is None else int(self_pid)
        #: Time Manager's own images: the agent, the tray and the PDF reader.
        self._own = _self_names()
        self._always = tuple(normalize_executable(name) for name in always_allowed)

    def decide(
        self,
        snapshot: SystemSnapshot,
        *,
        allowed_apps: tuple[str, ...] | list[str],
    ) -> AllowlistDecision:
        allowed = {normalize_executable(name) for name in allowed_apps}
        allowed.update(self._always)

        to_close: list[ProcessInfo] = []
        protected: list[tuple[ProcessInfo, str]] = []
        allowed_running: list[ProcessInfo] = []

        for process in snapshot.processes:
            exe = process.exe.lower()
            if process.pid <= 4:
                protected.append((process, "Windows system process"))
                continue
            if exe in PROTECTED_EXES or exe in self._extra:
                protected.append((process, "protected process"))
                continue
            if process.pid == self._self_pid or exe in self._own:
                protected.append((process, "Time Manager itself"))
                continue
            if exe in allowed:
                allowed_running.append(process)
                continue
            to_close.append(process)

        return AllowlistDecision(
            to_close=tuple(to_close),
            protected=tuple(protected),
            allowed_running=tuple(allowed_running),
        )
