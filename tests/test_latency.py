import pytest

from pitch_tracker.latency import (
    BlockTimes, Measurement, count_bad_captures, latencies_ms, make_report, summarize,
)

BLOCK = 0.005  # seconds in one block: 240 samples at 48,000 Hz


def measure(captured, arrived, shown, has_note=True):
    return Measurement(BlockTimes(captured, arrived), shown, has_note)


def report(measurements):
    return make_report(measurements, 12.34, 48000, "Test API", block_size=240, chunk_size=2048)


def row(text, label):
    line = next(line for line in text.splitlines() if line.startswith(label))
    return [float(number) for number in line[len(label):].split()]


def test_latency_starts_at_the_newest_sample():
    # First sample at 10.000, so the newest is at 10.005. Arrives at 10.008, shown at 10.020.
    one = [measure(10.000, 10.008, 10.020)]
    assert latencies_ms(one, BLOCK, use_capture=True) == [pytest.approx(15)]
    assert latencies_ms(one, BLOCK, use_capture=False) == [pytest.approx(12)]


def test_summary_numbers():
    assert summarize(list(range(100, -1, -1))) == (101, 50, 50, 95, 100)
    # One slow result moves the average but not the median.
    assert summarize([10, 10, 10, 50])[:3] == (4, 20, 10)
    assert summarize([]) is None


@pytest.mark.parametrize("captured, arrived", [
    (0, 11.008),       # missing
    (0.0058, 11.008),  # on a different clock, as MME reported on a real microphone
    (10.0, 10.008),    # same as the one before
    (9.9, 10.008),     # goes backwards
    (11.004, 11.008),  # newest sample captured after it arrived
])
def test_bad_capture_times_are_found(captured, arrived):
    good = measure(10.0, 10.008, 10.02)
    assert count_bad_captures([good], BLOCK) == 0
    assert count_bad_captures([good, measure(captured, arrived, 11.02)], BLOCK) == 1


def test_report_with_good_capture_times():
    text = report([
        measure(10.0, 10.008, 10.025),
        measure(11.0, 11.008, 11.035),
        measure(12.0, 12.008, 12.010, has_note=False),
    ])
    assert row(text, "Chunks with a note") == [2, 25, 25, 29.5, 30]
    assert row(text, "All chunks") == [3, 18.3, 20, 29, 30]
    assert "arrival time" not in text
    assert "Run length: 12.3 s" in text
    assert "Sample rate: 48000 Hz" in text
    assert "Audio system: Test API" in text
    assert "Time to fill one chunk: 42.7 ms" in text
    assert "not the total latency" in text


def test_one_bad_capture_time_switches_every_measurement():
    text = report([measure(10.0, 10.008, 10.025), measure(0, 11.008, 11.035)])
    assert "1 of 2 bad" in text
    assert "arrival time was used" in text
    assert "waited in Windows" in text
    assert row(text, "Chunks with a note") == [2, 22, 22, 26.5, 27]


def test_report_without_notes_or_measurements():
    assert row(report([measure(10.0, 10.008, 10.02, has_note=False)]), "Chunks with a note") == [0]
    assert "no measurements" in report([])
