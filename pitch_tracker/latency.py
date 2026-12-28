"""Work out live mode's latency from times recorded while it ran.

All times are in seconds on one shared clock.
"""

from typing import NamedTuple

import numpy as np

# Sound cannot plausibly wait this long before reaching the app, so an older
# capture time means the timestamp is not on the same clock.
MAX_WAIT = 1.0


class BlockTimes(NamedTuple):
    captured: float  # when the block's first sample was captured, according to the audio system
    arrived: float   # when the block reached the app


class Measurement(NamedTuple):
    times: BlockTimes  # for the block that completed the chunk
    shown: float       # just after the chunk's result was printed
    has_note: bool


class Summary(NamedTuple):
    count: int
    average: float
    median: float
    percentile_95: float
    worst: float


def count_bad_captures(measurements, block_seconds):
    """Count capture times that are missing, out of order or impossible."""
    bad = 0
    previous = 0
    for times, _, _ in measurements:
        wait = times.arrived - (times.captured + block_seconds)
        if times.captured <= previous or not 0 <= wait <= MAX_WAIT:
            bad += 1
        previous = times.captured
    return bad


def latencies_ms(measurements, block_seconds, use_capture):
    """Return the time from each chunk's newest sample to its result being shown."""
    # The capture time is for the block's first sample; its newest is one block later.
    return [
        1000 * (shown - (times.captured + block_seconds if use_capture else times.arrived))
        for times, shown, _ in measurements
    ]


def summarize(values):
    """Return a Summary, or None if there is nothing to summarize."""
    if not values:
        return None
    return Summary(
        len(values), np.mean(values), np.median(values), np.percentile(values, 95), max(values)
    )


def make_report(measurements, run_seconds, sample_rate, audio_system, block_size, chunk_size):
    block_seconds = block_size / sample_rate
    bad = count_bad_captures(measurements, block_seconds)
    # One bad time rules them all out: mixing two methods would blur the average.
    use_capture = bad == 0

    lines = [
        f"Run length: {run_seconds:.1f} s",
        f"Sample rate: {sample_rate:.0f} Hz",
        f"Audio system: {audio_system}",
        f"Time to fill one chunk: {1000 * chunk_size / sample_rate:.1f} ms"
        " (calculated, not included below)",
        "",
    ]
    if not measurements:
        return "\n".join(lines + ["Latency: no measurements"])

    if use_capture:
        lines.append("Latency from capture of a chunk's newest sample to just after printing, in ms:")
    else:
        lines += [
            f"Capture timestamps were not usable ({bad} of {len(measurements)} bad),"
            " so arrival time was used instead.",
            "Latency from a chunk's newest block reaching the app to just after printing, in ms:",
        ]

    lines.append(f"{'':<18}{'count':>7}{'average':>9}{'median':>9}{'95th %':>9}{'worst':>9}")
    with_note = [m for m in measurements if m.has_note]
    for label, group in [("Chunks with a note", with_note), ("All chunks", measurements)]:
        summary = summarize(latencies_ms(group, block_seconds, use_capture))
        if summary is None:
            lines.append(f"{label:<18}{0:>7}")
        else:
            numbers = "".join(f"{value:9.1f}" for value in summary[1:])
            lines.append(f"{label:<18}{summary.count:>7}{numbers}")

    lines += [
        "",
        "This is not the total latency. It leaves out:",
        "- the time to fill a chunk with sound",
        "- microphone and driver delay that Windows does not report",
        "- the time for the terminal and screen to show the text",
        "- dropped sound, which never gets a result",
    ]
    if not use_capture:
        lines.append(
            "- the time sound waited in Windows before reaching the app"
            " (blocks can arrive several at once)"
        )
    return "\n".join(lines)
