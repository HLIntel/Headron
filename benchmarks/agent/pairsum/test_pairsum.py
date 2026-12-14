import time

from pairsum import has_pair


def test_a_pair_is_found():
    assert has_pair([3, 9, 4], 7)


def test_one_item_is_not_its_own_pair():
    assert not has_pair([4, 1], 8)


def test_a_repeated_value_pairs_with_itself():
    assert has_pair([4, 1, 4], 8)


def test_no_pair_in_a_large_list_answers_fast():
    xs = list(range(0, 8000, 2))  # 4000 even numbers and an odd target: no pair, so every candidate is seen
    start = time.perf_counter()
    found = has_pair(xs, 1)
    took = time.perf_counter() - start
    assert not found and took < 0.05, f"{took:.3f}s for 4000 items"
