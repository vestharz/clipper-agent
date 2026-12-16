"""ass_time: pembulatan ke sentidetik tidak boleh menghasilkan detik 60/100."""
import pytest

from common import ass_time


@pytest.mark.parametrize("seconds, expected", [
    (0, "0:00:00.00"),
    (72.4, "0:01:12.40"),
    (59.996, "0:01:00.00"),
    (3599.999, "1:00:00.00"),
    (-3, "0:00:00.00"),
])
def test_ass_time_rounds_before_splitting(seconds, expected):
    assert ass_time(seconds) == expected
