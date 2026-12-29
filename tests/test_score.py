import pytest

from pitch_tracker.live import LiveTracker
from pitch_tracker.melody import Note
from pitch_tracker.score import HIT_CENTS, Score, summary
from pitch_tracker.song_view import SongView
from pitch_tracker.tone import make_tone
from test_live import wait_until

A3 = 57


def pitch(number, cents=0):
    return 440 * 2 ** ((number + cents / 100 - 69) / 12)


def score_of(*results, notes=(Note(0, 10, A3),)):
    """Each result is (song time, pitch)."""
    score = Score(notes)
    for seconds, sung in results:
        score.add(seconds, sung)
    return score


def counts(score):
    return score.hits, score.sung, score.results


@pytest.mark.parametrize("cents, hit", [
    (0, 1), (39, 1), (-39, 1), (40, 1), (-40, 1), (41, 0), (-41, 0),
])
def test_hit_limit_is_40_cents(cents, hit):
    assert HIT_CENTS == 40
    assert counts(score_of((1, pitch(A3, cents)))) == (hit, 1, 1)


@pytest.mark.parametrize("octave", [-12, 12])
def test_one_octave_off_is_a_miss(octave):
    assert counts(score_of((1, pitch(A3 + octave)))) == (0, 1, 1)


def test_accuracy_and_coverage():
    right, wrong = pitch(A3), pitch(A3 + 2)
    score = score_of((1, right), (2, right), (3, wrong), (4, None), (5, None))
    assert counts(score) == (2, 3, 5)
    assert score.text() == "Accuracy: 66%   Coverage: 60%"


def test_never_singing():
    score = score_of((1, None), (2, None))
    assert score.text() == "Accuracy: no singing heard   Coverage: 0%"


def test_no_results_at_all():
    assert score_of().text() == "Accuracy: no singing heard   Coverage: nothing to score"


def test_rests_and_time_outside_the_song_do_not_count():
    notes = [Note(0, 1, A3), Note(2, 3, A3)]
    in_rests = [(-0.5, pitch(A3)), (1.5, pitch(A3)), (1.7, None), (3.5, pitch(A3 + 5))]
    assert counts(score_of(*in_rests, notes=notes)) == (0, 0, 0)
    assert counts(score_of(*in_rests, (2.5, pitch(A3)), notes=notes)) == (1, 1, 1)


def test_note_edges_when_notes_touch():
    notes = [Note(0, 1, A3), Note(1, 2, A3 + 2)]
    # The moment a note ends belongs to the next one.
    assert counts(score_of((0, pitch(A3)), (0.999, pitch(A3)), notes=notes)) == (2, 2, 2)
    assert counts(score_of((1, pitch(A3)), notes=notes)) == (0, 1, 1)
    assert counts(score_of((1, pitch(A3 + 2)), notes=notes)) == (1, 1, 1)
    assert counts(score_of((2, pitch(A3 + 2)), notes=notes)) == (0, 0, 0)


def test_100_percent_only_when_perfect():
    right = [(n / 100, pitch(A3)) for n in range(999)]
    assert score_of(*right).text() == "Accuracy: 100%   Coverage: 100%"
    assert score_of(*right, (9.995, pitch(A3 + 1))).text() == "Accuracy: 99%   Coverage: 100%"
    assert score_of(*right, (9.995, None)).text() == "Accuracy: 100%   Coverage: 99%"


def test_voice_delay_moves_a_result_to_the_note_it_was_sung_for():
    notes = [Note(0, 1, A3), Note(1, 2, A3 + 2)]
    # Heard 0.1 s into the second note, but sung at the end of the first.
    for delay, hits in [(0, 0), (0.15, 1)]:
        view = SongView(notes, delay)
        view.clock.heard(0.05, 100.0)
        heard_at = 0.05 + 3 + 1.1
        assert counts(score_of((view.voice_time(heard_at), pitch(A3)), notes=notes)) == (hits, 1, 1)
        # The line is drawn at the same moment as it is scored.
        x, _ = view.voice([heard_at], [A3], now=1.5)
        assert x[0] + 1.5 == pytest.approx(view.voice_time(heard_at))


def test_lost_sound_counts_in_neither_number():
    blocks = make_tone(220, 1, 48000)[: 187 * 256].reshape(-1, 256)
    score = Score([Note(0, 100, A3)])
    tracker = LiveTracker(48000, lambda sung, note: score.add(tracker.chunk_time, sung))

    # 40 blocks overfill the queue before analysis starts, so the app drops all but the last.
    for block in blocks[:40]:
        tracker.add_block(block)
    tracker.start()
    try:
        wait_until(lambda: tracker.dropped_blocks == 39)
        # With 11 more there are 12 unbroken blocks, enough for 2 results.
        for block in blocks[40:51]:
            tracker.add_block(block)
        wait_until(lambda: score.results == 2)
        # Windows reports a loss, so 12 more blocks also make 2 results, not 3.
        for n, block in enumerate(blocks[51:63]):
            tracker.add_block(block, problem=(n == 0))
        wait_until(lambda: score.results == 4)
    finally:
        tracker.stop()
    # Every result that exists is a hit: the losses added no misses and no silence.
    assert counts(score) == (4, 4, 4)
    assert score.text() == "Accuracy: 100%   Coverage: 100%"


def test_summary():
    score = score_of((1, pitch(A3)))
    assert summary(score, 0.12) == "Accuracy: 100%   Coverage: 100%   (voice delay 120 ms)"
    assert summary(score, 0, stopped_at=5.9, song_length=28.8).endswith(
        "(voice delay 0 ms) (stopped early at 5 of 29 s)"
    )
    # Closed during the countdown.
    assert summary(score_of(), 0, stopped_at=-2, song_length=28.8) == (
        "Accuracy: no singing heard   Coverage: nothing to score"
        "   (voice delay 0 ms) (stopped early at 0 of 29 s)"
    )


def test_song_is_finished_once_the_last_note_can_be_scored():
    view = SongView([Note(0, 2, A3), Note(3, 4, A3)], voice_delay=0.2)
    assert view.length == 4
    assert not view.finished(4.1)
    assert view.finished(4.2)
    assert view.finished(view.stop_at)
