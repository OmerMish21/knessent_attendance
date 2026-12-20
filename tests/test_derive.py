from datetime import datetime, timedelta, timezone

from knesset_pipeline.presence.derive import Run, derive_intervals

T0 = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)
GAP = timedelta(minutes=20)


def run(i, minutes, *present):
    return Run(i, T0 + timedelta(minutes=minutes), frozenset(present))


def test_enter_and_exit():
    ivs = derive_intervals([run(1, 0), run(2, 5, 7), run(3, 10, 7), run(4, 15)], GAP)
    assert len(ivs) == 1
    iv = ivs[0]
    assert (iv.mk_id, iv.entered_run_id, iv.exited_run_id, iv.exit_censored) == (7, 2, 4, False)
    assert iv.exited_at - iv.entered_at == timedelta(minutes=10)


def test_still_inside_is_open():
    ivs = derive_intervals([run(1, 0, 7), run(2, 5, 7)], GAP)
    assert ivs[0].exited_at is None


def test_gap_closes_as_censored_at_last_sighting():
    ivs = derive_intervals([run(1, 0, 7), run(2, 5, 7), run(3, 60, 7)], GAP)
    assert len(ivs) == 2
    first, second = ivs
    assert first.exit_censored and first.exited_run_id == 2
    assert second.entered_run_id == 3 and second.exited_at is None


def test_lone_sighting_before_gap_is_dropped():
    ivs = derive_intervals([run(1, 0, 7), run(2, 60)], GAP)
    assert ivs == []


def test_multiple_mks_independent():
    ivs = derive_intervals([run(1, 0, 1, 2), run(2, 5, 2), run(3, 10)], GAP)
    by_mk = {iv.mk_id: iv for iv in ivs}
    assert by_mk[1].exited_run_id == 2
    assert by_mk[2].exited_run_id == 3
