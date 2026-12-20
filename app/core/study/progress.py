"""Where he stopped: the page a session opens at, and remembering it.

Two jobs, both Qt-free so they can be tested without a display:

* read the page range out of a sitting's name, because that is where the plan
  carries it ("فلسفة عامة · صفحة 29 لصفحة 56" or "page 29 to 56");
* keep the last page he actually reached, per subject and file, so the next
  sitting on that subject opens where the last one stopped instead of at page
  one.

The stored page always wins over the plan's range: the range says where the
sitting was meant to start, the stored page says where he actually is. When
there is no stored page yet, the plan's first page is the honest default, and
when the name carries no range at all the file opens at page 1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: "صفحة 29 لصفحة 56", "صفحة 29 إلى 56", "صفحة 29-56", "page 29 to 56".
_RANGE_PATTERNS = (
    re.compile(r"صفحة\s*(\d+)\s*(?:لصفحة|إلى|الى|ل|ـ|-)\s*(\d+)"),
    re.compile(r"pages?\s*(\d+)\s*(?:to|-|–|—)\s*(\d+)", re.IGNORECASE),
)
#: A single page: "صفحة 12" or "page 12".
_SINGLE_PATTERNS = (
    re.compile(r"صفحة\s*(\d+)"),
    re.compile(r"pages?\s*(\d+)", re.IGNORECASE),
)


@dataclass(frozen=True)
class PageRange:
    first: int
    last: int | None = None

    def __post_init__(self) -> None:
        if self.first < 1:
            raise ValueError("Page numbers start at 1.")
        if self.last is not None and self.last < self.first:
            object.__setattr__(self, "last", self.first)


def parse_page_range(name: str) -> PageRange | None:
    """The page range a sitting's name carries, or None when it carries none."""
    text = str(name or "")
    for pattern in _RANGE_PATTERNS:
        match = pattern.search(text)
        if match:
            first, last = int(match.group(1)), int(match.group(2))
            if first < 1:
                continue
            return PageRange(first=first, last=max(first, last))
    for pattern in _SINGLE_PATTERNS:
        match = pattern.search(text)
        if match:
            first = int(match.group(1))
            if first >= 1:
                return PageRange(first=first)
    return None


def opening_page(session, stored_page: int | None) -> int:
    """The page a sitting should open at: where he stopped, else the plan."""
    if stored_page is not None and stored_page >= 1:
        return int(stored_page)
    plan = parse_page_range(getattr(session, "name", ""))
    return plan.first if plan is not None else 1


def resolve_session_file(session, db) -> str | None:
    """The file a sitting should open, or None when the app must ask once.

    The plan carries a name ("المنطق.pdf"), not a path, so this tries, in
    order: the file he pointed this subject at before, then the plan's own
    value when it is already a path that exists. Nothing is guessed from a
    filename: a wrong guess would open the wrong book silently.
    """
    from pathlib import Path

    subject = str(getattr(session, "subject", "") or "")
    stored = db.get_study_file(subject) if subject else None
    if stored and Path(stored).is_file():
        return stored
    raw = str(getattr(session, "pdf_path", "") or "")
    if raw:
        candidate = Path(raw).expanduser()
        if candidate.is_absolute() and candidate.is_file():
            return str(candidate)
    return None
