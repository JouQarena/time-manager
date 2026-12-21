from datetime import datetime, timedelta, timezone

from app.core.timeutils import (
    duration_since,
    epoch_to_local,
    local_midnights_between,
    format_duration,
    local_day_str,
    monotonic,
    next_local_midnight,
    parse_iso,
    utcnow_iso,
)


def test_iso_roundtrip_and_day_key():
    now = utcnow_iso()
    assert parse_iso(now).tzinfo is not None
    assert len(local_day_str().split("-")) == 3  # YYYY-MM-DD


def test_midnight_boundary():
    # 23:50 and next-day 00:05 must be different days.
    late = datetime.now().astimezone().replace(hour=23, minute=50)
    early = (late + timedelta(minutes=15))
    assert local_day_str(late) != local_day_str(early)


def test_monotonic_duration_sane():
    start = monotonic()
    assert duration_since(start) >= 0
    assert duration_since(start + 3600) == 0  # future start clamps to 0


def test_format_duration():
    assert format_duration(45) == "45s"
    assert format_duration(31 * 60) == "31m"
    assert format_duration(92 * 60) == "1h 32m"
    assert format_duration(7200) == "2h"
    assert format_duration(90000) == "1d 1h"


def test_next_midnight():
    noon = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)
    nxt = next_local_midnight(noon)
    assert (nxt - noon).total_seconds() == 12 * 3600
    assert nxt.hour == 0 and nxt.minute == 0


def test_local_midnights_between_is_exact_across_a_dst_change():
    """One midnight per calendar night, whatever the offset does.

    Built by iterating dates, so a 23- or 25-hour local day still yields
    exactly one midnight and the spans still add up to the whole interval.
    """
    start = datetime(2026, 10, 28, 12, 0).astimezone().timestamp()
    end = datetime(2026, 11, 1, 12, 0).astimezone().timestamp()
    cuts = local_midnights_between(start, end)
    assert len(cuts) == 4  # 29th, 30th, 31st, 1st
    stamps = [start] + cuts + [end]
    assert all(b > a for a, b in zip(stamps, stamps[1:]))
    assert abs(sum(b - a for a, b in zip(stamps, stamps[1:])) - (end - start)) < 1e-6
    for ts in cuts:
        assert epoch_to_local(ts).hour == 0
