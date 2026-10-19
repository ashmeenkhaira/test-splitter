from pytest_timesplit.merge import find_duplicates, merge_durations


def test_new_timings_win_and_unseen_tests_survive():
    old = {"a": 1.0, "b": 2.0, "c": 3.0}
    merged = merge_durations(old, [{"a": 1.5}, {"b": 2.2, "d": 0.9}])
    # a and b were re-measured, d is new, c did not run and keeps its old time
    assert merged == {"a": 1.5, "b": 2.2, "c": 3.0, "d": 0.9}


def test_old_is_not_mutated():
    old = {"a": 1.0}
    merge_durations(old, [{"a": 9.9}])
    assert old == {"a": 1.0}


def test_no_old_file_yet():
    assert merge_durations({}, [{"a": 1.0}, {"b": 2.0}]) == {"a": 1.0, "b": 2.0}


def test_a_correct_split_has_no_duplicates():
    assert find_duplicates([{"a": 1.0}, {"b": 2.0}]) == set()


def test_duplicates_are_reported():
    assert find_duplicates([{"a": 1.0}, {"a": 1.1}, {"b": 2.0}]) == {"a"}
