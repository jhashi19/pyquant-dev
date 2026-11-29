from datetime import date
from decimal import Decimal

import pytest

from pyquant.reference import REF_RULES
from pyquant.valuation import Problem, adjust, calibrate, discount, price, schedule

t = date(2025, 4, 15)
a = date(2025, 4, 16)
T = date(2026, 4, 15)
calendar = REF_RULES["calendar"]


def test_independent_curve_and_price():
    spans = schedule(a, T, calendar)
    assert len(spans) == 260 and sum(spans) == 364 and 3 in spans
    df, _ = calibrate(t, a, T, 0.01, calendar)
    assert df == pytest.approx(0.990098876056846, abs=1e-12)
    z = Decimal("0.0102522412817563")
    assert discount(t, T, df, z, T) == pytest.approx(0.98, abs=1e-12)
    assert discount(t, T, df, z + Decimal(".001"), T) * 1e6 == pytest.approx(
        979020.489837, abs=0.000001
    )
    calls = []

    def lookup(d):
        calls.append(d)
        return 0.98, "Z1"

    payment = {"payment_date": T, "amount": 1000000, "event_key": "REDEEM"}
    trade = {"notional": 1000000}
    result = price(trade, [payment], t, lookup)
    assert result["pv"] == 980000 and result["bond_price"]["clean"] == 98
    assert result["cashflows"][0]["discount_artifact_id"] == "Z1"
    assert price(trade, [payment], T, lookup)["pv"] == 0
    assert calls == [T]


def test_boundaries():
    with pytest.raises(Problem, match="収録範囲外"):
        adjust(date(2066, 1, 1), calendar)
    with pytest.raises(Problem):
        discount(t, T, 0.99, 0.01, date(2026, 4, 16))
    with pytest.raises(Problem):
        calibrate(t, a, T, 1e300, calendar)


def test_curve_endpoints_and_missing_df():
    from pyquant.valuation import business

    assert business(date(2020, 1, 1), calendar)
    assert business(date(2065, 12, 31), calendar)
    df, _ = calibrate(t, a, T, -0.002, calendar)
    assert (
        df > 1
        and discount(t, T, df, 0, t) == 1
        and discount(t, T, df, 0, T) == pytest.approx(df)
    )
    with pytest.raises(Problem, match="Z1"):
        discount(t, T, 0.98, 0.01, date(2026, 4, 16), "Z1")
    with pytest.raises(Problem, match="割引係数"):
        price(
            {"notional": 1000000},
            [{"amount": 1000000, "event_key": "REDEEM", "payment_date": T}],
            t,
            lambda d: (None, "Z1"),
        )
