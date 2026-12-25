"""The eval script waits between turns so a provider's per-minute limit is not what gets measured."""

from evals.run_evals import Turn, pause_after


def _turn(*usage: tuple[int, int]) -> Turn:
    events = [("done", {"tokens_in": i, "tokens_out": o}) for i, o in usage]
    return Turn("hi", "", events, 0)


def test_pause_lets_the_used_tokens_refill():
    assert pause_after(_turn((6800, 200)), 7000) == 60


def test_no_limit_means_no_pause():
    assert pause_after(_turn((6800, 200)), 0) == 0
