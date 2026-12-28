"""Find the pitch of a short chunk of sound using autocorrelation."""

import numpy as np

SILENCE_LEVEL = 0.01  # average loudness below this counts as silence
MIN_MATCH = 0.8       # how closely the wave must match its delayed copy (max 1)


def detect_pitch(samples, sample_rate=44100, min_hz=70, max_hz=1100):
    """Return the pitch in Hz, or None if there is no clear pitch."""
    samples = np.asarray(samples, dtype=float)
    longest = int(sample_rate / min_hz) + 1
    if len(samples) < 2 * longest:
        raise ValueError(f"Need at least {2 * longest} samples")

    samples = samples - samples.mean()
    if np.sqrt(np.mean(samples**2)) < SILENCE_LEVEL:
        return None

    # Score how well the wave matches itself at each delay (1 = perfect).
    shortest = int(sample_rate / max_hz)
    scores = np.zeros(longest + 2)
    for delay in range(shortest - 1, longest + 2):
        original, delayed = samples[:-delay], samples[delay:]
        energy = np.sqrt(np.sum(original**2) * np.sum(delayed**2))
        scores[delay] = np.sum(original * delayed) / energy if energy else 0

    peaks = [
        d for d in range(shortest, longest + 1)
        if scores[d] >= scores[d - 1] and scores[d] > scores[d + 1]
    ]
    if not peaks or max(scores[d] for d in peaks) < MIN_MATCH:
        return None

    # Two or three repeats also line up well, which would sound octaves too low.
    # So take the first peak that is nearly as good as the best one.
    best = max(scores[d] for d in peaks)
    delay = next(d for d in peaks if scores[d] >= 0.95 * best)

    # The true peak usually falls between two samples, so fit a curve through
    # the three nearest scores to locate it.
    left, middle, right = scores[delay - 1 : delay + 2]
    shift = 0.5 * (left - right) / (left - 2 * middle + right)
    return sample_rate / (delay + shift)
