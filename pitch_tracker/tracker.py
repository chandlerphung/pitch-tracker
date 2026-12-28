"""Follow the pitch of a longer sound, one chunk at a time."""

from .detector import detect_pitch

CHUNK_SIZE = 4096  # samples per chunk; longer is steadier but blurs quick changes
HOP = 2048         # samples between chunk starts; half a chunk, so chunks overlap


def split_into_chunks(samples, size=CHUNK_SIZE, hop=HOP):
    """Return a list of (start position, chunk). Leftover samples at the end are dropped."""
    return [
        (start, samples[start : start + size])
        for start in range(0, len(samples) - size + 1, hop)
    ]


def track_pitch(samples, sample_rate, size=CHUNK_SIZE, hop=HOP):
    """Return a list of (chunk start in seconds, pitch in Hz or None)."""
    results = []
    for start, chunk in split_into_chunks(samples, size, hop):
        try:
            pitch = detect_pitch(chunk, sample_rate)
        except ValueError as error:
            raise ValueError(
                f"{size}-sample chunks are too short at {sample_rate} Hz: {error}"
            ) from error
        results.append((start / sample_rate, pitch))
    return results
