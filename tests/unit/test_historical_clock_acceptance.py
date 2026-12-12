import pytest

from indicator_lab.historical_clock import ClockInterval, HistoricalClockMap


def interval(start, end, offset):
    return ClockInterval(start, end, offset,
                         ((start, start-offset), (end-1, end-1-offset)),
                         "Synthetic anchor fixture only")


def test_spring_gap_and_exact_evidence_boundaries():
    a = interval(100000, 110000, 7200)
    b = interval(113600, 123600, 10800)
    clock = HistoricalClockMap("feed", "source clock", [a, b])
    result = clock.assess("feed", "source clock", [109999, 113600])
    assert [row["utc_timestamp"] for row in result["rows"]] == [102799, 102800]
    assert result["native_utc_verified"] is False
    for value in (99999, 110000, 113599, 123600):
        with pytest.raises(ValueError):
            clock.to_utc(value)
    with pytest.raises(ValueError):
        clock.assess("different feed", "source clock", [100000])


def test_fallback_ambiguous_source_coordinates_rejected():
    with pytest.raises(ValueError, match="Overlapping source"):
        HistoricalClockMap("feed", "source clock", [
            interval(100000, 110000, 10800),
            interval(106400, 120000, 7200),
        ])
