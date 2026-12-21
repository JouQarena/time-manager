"""Prevent, don't kill: which foreground app a session covers right now.

A study session used to close whatever was outside its allow-list. That is
more than he asked for: preventing is enough, and a closed app can lose work.
So the session now covers the offending window instead of terminating it.

The rule is narrow on purpose. Only the app **in the foreground** is blocked:
it is the one he is looking at, and it is the only one a surface can cover
meaningfully. Everything else keeps running behind, untouched.

What is never blocked, however the allow-list reads:

* Windows-critical images and pids 1-4 (`PROTECTED_EXES`),
* anything he marked extra-protected in Settings,
* Time Manager itself, its tray and its reader — the way back must always be
  open, or the block would trap him.

The decision is pure: a snapshot and an allow-list decision go in, one target
or nothing comes out.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.monitoring.processes import ProcessInfo, SystemSnapshot
from app.core.study.policy import AllowlistDecision


@dataclass(frozen=True)
class BlockTarget:
    """The window a running session is covering, and why."""

    pid: int
    exe: str
    subject: str
    remaining_seconds: int
    interval_remaining_seconds: int | None = None

    @property
    def key(self) -> str:
        return f"{self.pid}:{self.exe.lower()}"

    def to_dict(self) -> dict:
        return {
            "pid": self.pid,
            "exe": self.exe,
            "subject": self.subject,
            "remaining_seconds": self.remaining_seconds,
            "interval_remaining_seconds": self.interval_remaining_seconds,
        }


def blocked_target(
    snapshot: SystemSnapshot,
    decision: AllowlistDecision,
    *,
    subject: str,
    remaining_seconds: int,
    interval_remaining_seconds: int | None = None,
) -> BlockTarget | None:
    """The foreground process to cover, or None when nothing needs covering.

    A process the policy protected is never returned even if it is somehow
    also on the close list: the protected list is the stronger statement.
    """
    foreground = getattr(snapshot, "foreground_pid", None)
    if foreground is None:
        return None
    process: ProcessInfo | None = None
    for candidate in decision.to_close:
        if candidate.pid == foreground:
            process = candidate
            break
    if process is None:
        return None
    if any(item.pid == process.pid for item, _why in decision.protected):
        return None
    return BlockTarget(
        pid=process.pid,
        exe=process.exe,
        subject=subject,
        remaining_seconds=max(0, int(remaining_seconds)),
        interval_remaining_seconds=(
            None if interval_remaining_seconds is None
            else max(0, int(interval_remaining_seconds))
        ),
    )
