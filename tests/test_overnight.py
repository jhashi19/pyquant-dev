from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from pyquant.db import Problem
from pyquant.overnight import (
    CouponPeriod,
    calibrate_started_ois,
    coupon_period,
    fixing_status,
    floating_coupon,
    overnight_observations,
    price_overnight_irs,
)
from pyquant.reference import OVERNIGHT_INDEX, REF_RULES_2

FRIDAY, MONDAY, TUESDAY, WEDNESDAY = (date(2025, 4, n) for n in (18, 21, 22, 23))
JST = ZoneInfo("Asia/Tokyo")
NOON = datetime(2025, 4, 21, 12, tzinfo=JST)
CALENDAR = REF_RULES_2["calendar"]
PERIOD = coupon_period(FRIDAY, TUESDAY, CALENDAR, 1)


def snapshot(rate):
    return {
        ("SYN-ON", "ON", FRIDAY): {
            "fixing_version_id": "F1" if rate == "0.0365" else "F2",
            "normalized_value": Decimal(rate),
        }
    }


def forecast(d):
    return {MONDAY: 1.0, TUESDAY: 1 / 1.0002}[d], "Q"


def irs(fixings, **changes):
    inputs = {
        "notional": 1_000_000,
        "fixed_rate": 0.0365,
        "spread": 0,
        "receive_float": True,
        "fixed_periods": [PERIOD],
        "float_periods": [PERIOD],
        "calendar": CALENDAR,
        "index": OVERNIGHT_INDEX,
        "valuation_date": MONDAY,
        "cutoff": NOON,
        "snapshot": fixings,
        "forecast_df": forecast,
        "discount_df": lambda d: (1.0, "D"),
    }
    return price_overnight_irs(**(inputs | changes))


def test_deadline_holiday_and_partial_weekend():
    friday, monday = list(
        overnight_observations(FRIDAY, TUESDAY, CALENDAR, OVERNIGHT_INDEX)
    )
    assert friday.due_at == NOON - timedelta(hours=2)
    assert (
        fixing_status(friday, {}, friday.due_at - timedelta(microseconds=1))
        == "FORECAST"
    )
    assert fixing_status(friday, {}, friday.due_at) == "MISSING"
    assert fixing_status(friday, snapshot("0.0365"), NOON) == "ACTUAL"
    assert fixing_status(monday, {}, NOON) == "FORECAST"
    closed = {**CALENDAR, "holidays": [MONDAY.isoformat()]}
    (obs,) = overnight_observations(FRIDAY, TUESDAY, closed, OVERNIGHT_INDEX)
    assert obs.applied_from == FRIDAY and obs.applied_to == TUESDAY
    assert obs.due_at.date() == TUESDAY
    # Only Sunday accrues, but the forecast is the three-day Friday fixing.
    sunday = MONDAY - timedelta(days=1)
    coupon, used = floating_coupon(
        CouponPeriod(sunday, MONDAY, MONDAY),
        CALENDAR,
        OVERNIGHT_INDEX,
        NOON - timedelta(days=3),
        {},
        lambda d: ({FRIDAY: 1.0003, MONDAY: 1.0}[d], "Q"),
    )
    assert coupon == pytest.approx(0.0001, abs=1e-12)
    assert used[0]["days"] == 1 and used[0]["observation_date"] == FRIDAY


@pytest.mark.parametrize(
    "rate, expected, version", [("0.0365", 100.06, "F1"), ("0.073", 400.12, "F2")]
)
def test_irs_cashflows_and_attribution(rate, expected, version):
    assert PERIOD.payment_date == WEDNESDAY
    inputs = snapshot(rate)
    result = irs(inputs)
    assert result["pv"] == pytest.approx(expected, abs=1e-8)
    fixed, floating = result["cashflows"]
    assert fixed["amount"] == pytest.approx(-400)
    assert floating["amount"] == pytest.approx(400 + expected)
    actual, projected = floating["observations"]
    assert (actual["status"], actual["days"], actual["fixing_version_id"]) == (
        "ACTUAL",
        3,
        version,
    )
    assert (
        projected["status"],
        projected["days"],
        projected["forecast_artifact_id"],
    ) == ("FORECAST", 1, "Q")
    assert irs(inputs, receive_float=False)["pv"] == pytest.approx(-expected)
    assert irs(inputs, discount_df=lambda d: (0.99, "D2"))["pv"] == pytest.approx(
        0.99 * expected
    )
    assert irs(inputs, spread=0.01)["pv"] == pytest.approx(
        expected + 1e6 * 0.01 * 4 / 365
    )


def test_ex_cf_and_missing_observations():
    assert irs({}, valuation_date=WEDNESDAY, forecast_df=None, discount_df=None) == {
        "cashflows": [],
        "pv": 0,
    }
    with pytest.raises(Problem) as missing:
        irs({}, forecast_df=None)
    assert missing.value.body["code"] == "MISSING_FIXING"
    assert missing.value.body["observation_date"] == FRIDAY.isoformat()
    with pytest.raises(Problem, match="予測曲線"):
        irs(snapshot("0.0365"), forecast_df=None)
    with pytest.raises(Problem) as missing_monday:
        irs(snapshot("0.0365"), valuation_date=TUESDAY, cutoff=NOON + timedelta(days=1))
    assert missing_monday.value.body["observation_date"] == MONDAY.isoformat()
    all_known = snapshot("-0.0365")
    all_known[("SYN-ON", "ON", MONDAY)] = {
        "fixing_version_id": "FM",
        "normalized_value": 0,
    }
    assert irs(all_known, forecast_df=None)["pv"] == pytest.approx(-700)
    with pytest.raises(Problem, match="因子"):
        irs(snapshot("-365"))


def test_started_ois_uses_build_snapshot():
    def calibrate(fixings, cutoff=NOON):
        return calibrate_started_ois(
            MONDAY,
            FRIDAY,
            TUESDAY,
            0.045630475,
            CALENDAR,
            OVERNIGHT_INDEX,
            cutoff,
            fixings,
        )

    curve = calibrate(snapshot("0.0365"))
    assert curve == pytest.approx(1 / 1.0002, rel=0, abs=1e-12)
    assert ((1.0003 / curve - 1) * 365 / 4 - 0.045630475) * 10000 == pytest.approx(
        0, abs=1e-6
    )
    assert calibrate(snapshot("0.073")) == pytest.approx(1.0006 / 1.00050006)
    assert calibrate(snapshot("0.0365")) == curve
    with pytest.raises(Problem) as missing:
        calibrate({})
    assert missing.value.body["code"] == "MISSING_FIXING"
    with pytest.raises(Problem) as past:
        calibrate({}, cutoff=NOON - timedelta(hours=3))
    assert past.value.body["code"] == "CURVE_OUT_OF_RANGE"


def test_missing_fixing_precedes_curve_lookup_across_periods():
    def outside_curve(_):
        raise Problem("CURVE_OUT_OF_RANGE", "割引曲線の区間外")

    with pytest.raises(Problem) as missing:
        irs({}, discount_df=outside_curve)
    assert missing.value.body["code"] == "MISSING_FIXING"
    with pytest.raises(Problem) as missing:
        irs(
            {},
            float_periods=[
                CouponPeriod(MONDAY, TUESDAY, WEDNESDAY),
                CouponPeriod(FRIDAY, MONDAY, WEDNESDAY),
            ],
            forecast_df=None,
        )
    assert missing.value.body["code"] == "MISSING_FIXING"
    with pytest.raises(Problem) as missing:
        irs(snapshot("0.0365"), forecast_df=None)
    (issue,) = missing.value.body["issues"]
    assert (issue["code"], issue["index_id"], issue["tenor"]) == (
        "MISSING_CURVE",
        "SYN-ON",
        "ON",
    )
    with pytest.raises(Problem) as missing:
        irs(snapshot("0.0365"), discount_df=None)
    assert missing.value.body["code"] == "MISSING_CURVE"


def test_started_ois_price_and_df_domain_errors():
    with pytest.raises(Problem) as invalid:
        calibrate_started_ois(
            MONDAY,
            FRIDAY,
            TUESDAY,
            -365 / 4,
            CALENDAR,
            OVERNIGHT_INDEX,
            NOON,
            snapshot("0.0365"),
        )
    assert invalid.value.body["code"] == "INVALID_OIS"
    thursday = FRIDAY - timedelta(days=1)
    fixings = snapshot("0.0365")
    fixings[("SYN-ON", "ON", thursday)] = fixings[("SYN-ON", "ON", FRIDAY)]
    for fixed_rate, actual in [(1e300, "0.0365"), (0.03, "1e300")]:
        fixings[("SYN-ON", "ON", FRIDAY)] = snapshot(actual)[("SYN-ON", "ON", FRIDAY)]
        with pytest.raises(Problem) as domain:
            calibrate_started_ois(
                FRIDAY + timedelta(days=1),
                thursday,
                TUESDAY,
                fixed_rate,
                CALENDAR,
                OVERNIGHT_INDEX,
                NOON,
                fixings,
            )
        assert domain.value.body["code"] == "CURVE_DOMAIN"
