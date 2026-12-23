from decimal import Decimal

import pytest

from niyukti.agent.sums import BadSum, numbers, shown, work_out

SEEN = numbers("dispatched 130, received 123 at Rs 239.25, limit Rs 25,000, 70% after expiry, claimed 7")


@pytest.mark.parametrize(
    ("formula", "result"),
    [
        ("130 - 123", "7"),
        ("min(7, 130 - 123) * 239.25", "1674.75"),
        ("percent(7 * 239.25, 70)", "1172.33"),  # 1172.325, and half a paisa goes up
        ("7 * 239.25 * 70 / 100", "1172.33"),
        ("-(7 - 130)", "123"),
        ("max(7, 123)", "123"),
    ],
)
def test_sums(formula, result):
    assert shown(work_out(formula, SEEN)) == result


@pytest.mark.parametrize(
    ("formula", "why"),
    [
        ("239.5 * 7", "not in the message"),  # misremembered by 25 paise
        ("130 - 122", "not in the message"),
        ("25,000 - 7", "not 20,000"),
        ("7 / (7 - 7)", "zero"),
        ("7 ** 130", "not allowed"),
        ("__import__('os').getcwd()", "not allowed"),
        ("min()", "not allowed"),
        ("True + 7", "only numbers"),
        ("7 +", "cannot read"),
        ("7 + " * 80 + "7", "too long"),
    ],
)
def test_what_a_sum_may_not_do(formula, why):
    with pytest.raises(BadSum, match=why):
        work_out(formula, SEEN)


def test_numbers_are_read_as_people_write_them():
    assert numbers("Rs 25,000 or 25000.00, not DP-80013") == {Decimal(25000)}
