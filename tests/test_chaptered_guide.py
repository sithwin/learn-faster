from learn import TranscriptSegment, flatten_transcript, slice_transcript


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
