"""The docs must not claim gates that do not exist.

Three review items came from this: the README advertised a test count that had
rotted, and docs/TESTING.md promised a `compileall` CI gate the workflow never
ran. Both are cheap to keep true and expensive to notice by hand, so they are
pinned here.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: The live claims: the README and the guides. `docs/PHASE*.md` are dated
#: records of what was true when that phase closed ("342 tests pass"), and a
#: historical record is allowed - required, even - to keep its own number.
DOCS = [ROOT / "README.md",
        *sorted(p for p in (ROOT / "docs").glob("*.md") if not p.name.startswith("PHASE"))]


def test_no_doc_promises_a_test_count():
    """A number in the docs is a promise to update it on every new test."""
    offenders = []
    for path in DOCS:
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\b\d{3,}\s+(?:fast\s+)?tests?\b", text, re.I):
            offenders.append(f"{path.name}: {match.group(0)!r}")
    assert not offenders, offenders


def test_testing_doc_claims_are_in_the_workflow():
    """Every gate docs/TESTING.md names must actually run in CI."""
    testing = (ROOT / "docs" / "TESTING.md").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    for claim in ("compileall", "ruff"):
        if claim in testing:
            assert claim in workflow, f"docs/TESTING.md claims {claim}, workflow does not run it"


def test_workflow_runs_the_static_job_on_every_platform_it_tests():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert "static:" in workflow
    assert "compileall" in workflow
    # The suites still run on both platforms.
    assert "ubuntu-latest" in workflow and "windows-latest" in workflow
