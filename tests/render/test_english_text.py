"""English text helpers."""

import pytest

from apollo_debrief.english_text import join_list


@pytest.mark.parametrize("items, expected", [
    ([], ""), (["A"], "A"), (["A", "B"], "A and B"), (["A", "B", "C"], "A, B and C"),
    (["A", "B", "C", "D"], "A, B, C and D"),
])
def test_join_list(items, expected):
    assert join_list(items) == expected
