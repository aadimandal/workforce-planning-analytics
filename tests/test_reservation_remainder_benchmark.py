from collections import Counter

import pandas as pd
import pytest

from examples import benchmark_reservation_remainder as study


def test_temporal_snapshot_and_final_outcomes_are_disjoint_and_reconcile():
    grid,ledger = study.generate(study.SETTINGS[-1])
    known,arrived,remainder=Counter(),Counter(),Counter()
    for event in ledger.itertuples(index=False):
        assert event.created_at < event.bucket_start
        assert pd.isna(event.cancelled_at) or event.created_at < event.cancelled_at < event.bucket_start
        visible = event.created_at <= event.issue_time
        if visible and pd.notna(event.cancelled_at) and event.cancelled_at <= event.issue_time:
            visible = False
        if visible:
            known[event.bucket_start] += 1
            arrived[event.bucket_start] += event.attended
        else:
            remainder[event.bucket_start] += event.attended
    for row in grid.itertuples(index=False):
        assert row.bucket_start > row.issue_time
        assert row.known_bookings == known[row.bucket_start]
        assert row.known_attended == arrived[row.bucket_start]
        assert row.remaining_arrived == remainder[row.bucket_start]+row.walk_ins
        assert row.actual_arrivals == arrived[row.bucket_start]+remainder[row.bucket_start]+row.walk_ins


def test_features_never_use_later_cancellations_attendance_or_remaining_arrivals():
    grid,_ = study.generate(study.SETTINGS[2])
    splits = study.partitions(grid)
    params,pseudo,weight,*_ = study.train(splits)
    held = splits['holdout']
    original = study.predict(held[study.FEATURES],params,pseudo,weight)
    assert all(original['decomposition'].eq(original['expected_known_arrivals']+original['expected_remaining_arrivals']))
    updated = held.assign(known_attended=999,remaining_arrived=999,actual_arrivals=999)
    pd.testing.assert_frame_equal(original,study.predict(updated[study.FEATURES],params,pseudo,weight))
    with pytest.raises(ValueError,match='visible at issue'):
        study.predict(updated,params,pseudo,weight)
    with pytest.raises(ValueError,match='exclude final'):
        study.train({**splits,'fit':pd.concat((splits['fit'],held))})


def test_fixture_hash_changes_after_one_held_observation_is_edited():
    case = study.SETTINGS[0]
    grid,ledger = study.generate(case)
    before = study.manifest({case:(grid,ledger)})
    grid.loc[grid.index[-1],'actual_arrivals'] += 1
    after = study.manifest({case:(grid,ledger)})
    expected = before['cases'][case.name]['inputs_and_outcomes']
    actual = after['cases'][case.name]['inputs_and_outcomes']
    assert [name for name in study.PARTITIONS if expected[name] != actual[name]] == ['holdout']
