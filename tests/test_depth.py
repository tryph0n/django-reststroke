from reststroke.utils.depth import MAX_DEPTH, is_too_deep


def nested_lists(depth):
    value = "x"
    for _ in range(depth):
        value = [value]
    return value


def test_the_limit_is_the_deepest_level_that_passes():
    assert not is_too_deep({"a": nested_lists(MAX_DEPTH - 1)})
    assert is_too_deep({"a": nested_lists(MAX_DEPTH)})


def test_a_nesting_far_above_the_recursion_limit_is_measured_with_no_error():
    assert is_too_deep(nested_lists(100_000))
