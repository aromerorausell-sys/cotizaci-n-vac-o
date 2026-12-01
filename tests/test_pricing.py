"""Casos 'golden' del descuento en cascada, calculados a mano."""
from decimal import Decimal

import pytest

from core import pricing


@pytest.mark.parametrize("rrp, discounts, expected", [
    (302, [40, 24], "137.71"),       # 302 × 0,60 × 0,76 = 137,712
    (340, [40, 20], "163.20"),       # 340 × 0,60 × 0,80
    (418, [40, 22], "195.62"),       # 418 × 0,468 = 195,624
    (299, [40], "179.40"),
    (530, [40, 20, 10], "228.96"),   # 530 × 0,432
    (225, [], "225.00"),             # sin descuento = PVP
    (100.005, [0], "100.01"),        # redondeo comercial (no bancario)
    (0.1, [0], "0.10"),
])
def test_net_unit(rrp, discounts, expected):
    assert pricing.net_unit(rrp, discounts) == Decimal(expected)


def test_effective_discount():
    assert pricing.effective_discount([40, 24]) == Decimal("0.544")
    assert pricing.effective_discount([40, 32]) == Decimal("0.592")


def test_warning_only_above_40_32():
    assert not any("supera" in w for w in pricing.discount_warnings([40, 32]))
    assert any("supera" in w for w in pricing.discount_warnings([40, 33]))
    assert any("supera" in w for w in pricing.discount_warnings([40, 20, 20]))


def test_warns_if_first_step_not_40():
    assert any("habitual" in w for w in pricing.discount_warnings([35, 20]))


@pytest.mark.parametrize("bad", [[40, 20, 10, 5], [100], [-5], [40, 120]])
def test_invalid_discounts(bad):
    with pytest.raises(pricing.DiscountError):
        pricing.net_unit(100, bad)


def test_line_total_uses_rounded_net():
    net = pricing.net_unit(418, [40, 22])           # 195,62 (no 195,624)
    assert pricing.line_total(net, 3) == Decimal("586.86")
