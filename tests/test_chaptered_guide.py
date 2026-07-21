from learn import (
    CHAPTER_THRESHOLD_WORDS,
    TranscriptSegment,
    flatten_transcript,
    format_timestamp,
    is_long_transcript,
    render_timestamped,
    slice_transcript,
)


def _segments():
    return [
        TranscriptSegment(0.0, "Welcome to the course."),
        TranscriptSegment(5.0, "Today we cover Python basics."),
        TranscriptSegment(12.0, "Let's start with variables."),
        TranscriptSegment(20.0, "Now let's look at functions."),
    ]


def test_flatten_transcript_joins_all_text_with_spaces():
    assert flatten_transcript(_segments()) == (
        "Welcome to the course. Today we cover Python basics. "
        "Let's start with variables. Now let's look at functions."
    )


def test_flatten_transcript_empty_list_is_empty_string():
    assert flatten_transcript([]) == ""


def test_slice_transcript_returns_segments_in_range():
    assert slice_transcript(_segments(), 5.0, 20.0) == (
        "Today we cover Python basics. Let's start with variables."
    )


def test_slice_transcript_end_none_runs_to_end():
    assert slice_transcript(_segments(), 12.0, None) == (
        "Let's start with variables. Now let's look at functions."
    )


def test_slice_transcript_boundary_mid_segment_uses_segment_start_only():
    # A chapter boundary at t=10 falls inside the segment starting at t=5
    # (which keeps playing until the next segment at t=12). Since matching
    # is by segment start time only, that segment stays with the earlier
    # slice — it is never split mid-text.
    assert slice_transcript(_segments(), 0.0, 10.0) == (
        "Welcome to the course. Today we cover Python basics."
    )
    assert slice_transcript(_segments(), 10.0, None) == (
        "Let's start with variables. Now let's look at functions."
    )


def test_slice_transcript_single_segment():
    single = [TranscriptSegment(0.0, "Just one line.")]
    assert slice_transcript(single, 0.0, None) == "Just one line."


def test_format_timestamp_under_a_minute():
    assert format_timestamp(0) == "0:00:00"


def test_format_timestamp_minutes_and_seconds():
    assert format_timestamp(65) == "0:01:05"


def test_format_timestamp_over_an_hour():
    assert format_timestamp(3661) == "1:01:01"


def test_format_timestamp_multiple_hours():
    assert format_timestamp(7325) == "2:02:05"


def test_render_timestamped_produces_one_line_per_segment():
    segments = [
        TranscriptSegment(0.0, "Hello"),
        TranscriptSegment(65.0, "World"),
    ]
    assert render_timestamped(segments) == "[0:00:00] Hello\n[0:01:05] World"


def test_is_long_transcript_below_threshold():
    short = [TranscriptSegment(0.0, "word " * 100)]
    assert is_long_transcript(short) is False


def test_is_long_transcript_at_or_above_threshold():
    long_ = [TranscriptSegment(0.0, "word " * CHAPTER_THRESHOLD_WORDS)]
    assert is_long_transcript(long_) is True
