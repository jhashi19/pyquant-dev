"""Resolve overnight IRS draft terms to immutable contract payments and observations."""

from calendar import monthrange
from dataclasses import asdict
from datetime import date
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict

from . import irs_curves, requirements
from .db import Problem, js, one, rows
from .overnight import CouponPeriod, coupon_period, overnight_observations
from .reference import get_ref
import itertools

FLOAT_FORMULA = "符号 × N × (複利因子 − 1 ＋ spread × ACT/365F)"


class DraftFields(BaseModel):
    # Preserve unrecognised conventions in drafts so preview can identify the exact field.
    model_config = ConfigDict(extra="allow")


class ScheduleInput(DraftFields):
    start: str | None = None
    end: str | None = None
    frequency: str | None = None
    rule_key: str | None = None
    roll_day: int | str | None = None
    stub: str | None = None
    payment_lag_business_days: int | None = None


class FixedLeg(DraftFields):
    direction: str | None = None
    rate: str | None = None
    schedule: ScheduleInput | None = None


class FloatingLeg(DraftFields):
    direction: str | None = None
    index_id: str | None = None
    tenor: str | None = None
    spread: str | None = None
    schedule: ScheduleInput | None = None


class IrsInput(DraftFields):
    fixed_leg: FixedLeg | None = None
    float_leg: FloatingLeg | None = None


def invalid(field, message="契約条件を確認してください"):
    raise Problem("INVALID_FIELD", message, field=field)


def keys(value, allowed, path):
    if not isinstance(value, dict):
        invalid(path)
    for name in sorted(value.keys() - set(allowed)):
        invalid(f"{path}.{name}", "この契約条件には対応していません")


def rate(value, path):
    try:
        if not isinstance(value, str):
            invalid(path)
        number = Decimal(value)
        if (
            not number.is_finite()
            or number.adjusted() > 131071
            or number.as_tuple().exponent < -16383
        ):
            invalid(path)
        return number
    except InvalidOperation:
        invalid(path)


def terms_detail(c, vid):
    term = c.execute(
        "SELECT * FROM irs_terms WHERE trade_version_id=%s", (vid,)
    ).fetchone()
    if not term:
        return {}
    if term["entered_terms"] is not None:
        return term["entered_terms"]
    receive = term["receive_float"]
    return {
        "fixed_leg": {
            "direction": "PAY" if receive else "RECEIVE",
            "rate": str(term["fixed_rate"]),
            "schedule": term["fixed_schedule"],
        },
        "float_leg": {
            "direction": "RECEIVE" if receive else "PAY",
            "spread": str(term["spread"]),
            "index_id": term["index_id"],
            "tenor": term["tenor"],
            "schedule": term["float_schedule"],
        },
    }


def save_input(c, vid, terms):
    c.execute(
        """INSERT INTO irs_terms(trade_version_id, entered_terms) VALUES (%s,%s)
        ON CONFLICT(trade_version_id) DO UPDATE SET entered_terms=excluded.entered_terms""",
        (vid, js(terms or {})),
    )


def contract_periods(schedule, ref, path):
    keys(schedule, ScheduleInput.model_fields, path)
    rule = ref.get("coupon_rules", {}).get(schedule.get("rule_key"))
    if not rule:
        invalid(path + ".rule_key")
    calendar = ref["calendar"]
    dates = {}
    for key in ("start", "end"):
        try:
            value = date.fromisoformat(schedule[key])
            if (
                value.isoformat() != schedule[key]
                or not calendar["start"] <= schedule[key] <= calendar["end"]
            ):
                invalid(path + "." + key)
            dates[key] = value
        except (ValueError, TypeError, KeyError):
            invalid(path + "." + key)
    start, end = dates["start"], dates["end"]
    if start >= end:
        invalid(path + ".end")
    lag = schedule.get("payment_lag_business_days")
    if lag is None:
        lag = rule["payment_lag_business_days"]
    if lag < 0:
        invalid(path + ".payment_lag_business_days")
    frequency = schedule.get("frequency")
    boundaries = [start, end]
    if frequency == "TERM":
        if schedule.get("stub") or schedule.get("roll_day") is not None:
            invalid(path + ".frequency", "単一期のロール日・スタブは省略してください")
    else:
        months = {"1M": 1, "3M": 3, "6M": 6, "1Y": 12}.get(frequency)
        if months is None:
            invalid(path + ".frequency")
        stub = schedule.get("stub") or "SHORT_FINAL"
        if stub not in ("SHORT_INITIAL", "LONG_INITIAL", "SHORT_FINAL", "LONG_FINAL"):
            invalid(path + ".stub")
        backwards = stub.endswith("INITIAL")
        anchor, limit = (end, start) if backwards else (start, end)
        roll = (
            schedule["roll_day"] if schedule.get("roll_day") is not None else anchor.day
        )
        if roll != "EOM" and str(roll) not in {str(d) for d in range(1, 32)}:
            invalid(path + ".roll_day")
        regular = [anchor]
        month_index = anchor.year * 12 + anchor.month - 1
        while True:
            month_index += -months if backwards else months
            year, month = divmod(month_index, 12)
            last_day = monthrange(year, month + 1)[1]
            candidate = date(
                year, month + 1, last_day if roll == "EOM" else min(int(roll), last_day)
            )
            if candidate <= limit if backwards else candidate >= limit:
                break
            regular.append(candidate)
        if candidate != limit and stub.startswith("LONG") and len(regular) > 1:
            regular.pop()
        boundaries = sorted([*regular, limit])
    for left, right in itertools.pairwise(boundaries):
        try:
            period = coupon_period(left, right, calendar, lag)
        except Problem as exc:
            raise Problem(exc.body["code"], str(exc), field=path) from exc
        yield period, right


def contract(c, t):
    for key in (
        "ref_id",
        "trade_date",
        "effective_from",
        "book_key",
        "cf_ccy",
        "collateral_ccy",
        "notional",
    ):
        if t[key] is None:
            invalid(key)
    if t["notional"] <= 0:
        invalid("notional")
    ref = get_ref(c, t["ref_id"])
    if ref["state"] != "PUBLISHED":
        invalid("ref_id")
    for field, group in (
        ("book_key", "books"),
        ("cf_ccy", "currencies"),
        ("collateral_ccy", "currencies"),
    ):
        if t[field] not in ref[group]:
            invalid(field)
    terms = t["terms"]
    keys(terms, ("fixed_leg", "float_leg"), "terms")
    payments = []
    for leg in ("fixed_leg", "float_leg"):
        fixed = leg == "fixed_leg"
        path = "terms." + leg
        value = terms.get(leg)
        keys(
            value,
            ("direction", "schedule", "rate")
            if fixed
            else ("direction", "schedule", "index_id", "tenor", "spread"),
            path,
        )
        if value.get("direction") not in ("RECEIVE", "PAY") or (
            not fixed and value["direction"] == terms["fixed_leg"]["direction"]
        ):
            invalid(path + ".direction")
        number = rate(
            value.get("rate" if fixed else "spread"),
            path + (".rate" if fixed else ".spread"),
        )
        periods = contract_periods(value.get("schedule"), ref, path + ".schedule")
        if not fixed:
            idx = ref.get("index_conventions", {}).get(value.get("index_id"))
            if not idx or idx["ccy"] != t["cf_ccy"]:
                invalid(path + ".index_id")
            if value.get("tenor") != "ON" or value["tenor"] != idx["tenor"]:
                invalid(path + ".tenor")
        for no, (period, unadjusted_end) in enumerate(periods, 1):
            observations = []
            if not fixed:
                observations = [
                    dict(asdict(o), observation_no=i)
                    for i, o in enumerate(
                        overnight_observations(
                            period.start, period.end, ref["calendar"], idx
                        ),
                        1,
                    )
                ]
            name = "FIXED" if fixed else "FLOAT"
            payments.append(
                {
                    "event_key": name + "_COUPON",
                    "payment_no": no,
                    "leg": name,
                    "period_no": no,
                    "start_date": period.start,
                    "end_date": period.end,
                    "unadjusted_date": unadjusted_end,
                    "payment_date": period.payment_date,
                    "ccy": t["cf_ccy"],
                    "amount": t["notional"]
                    * number
                    * (period.end - period.start).days
                    / 365
                    * (1 if value["direction"] == "RECEIVE" else -1)
                    if fixed
                    else None,
                    "formula": None if fixed else FLOAT_FORMULA,
                    "observations": observations,
                }
            )
    return payments


def store_schedule(c, t, payments):
    vid = t["trade_version_id"]
    fixed, floating = t["terms"]["fixed_leg"], t["terms"]["float_leg"]
    c.execute(
        """UPDATE irs_terms SET receive_float=%s,fixed_rate=%s,spread=%s,index_id=%s,tenor=%s,
                 fixed_schedule=%s,float_schedule=%s WHERE trade_version_id=%s""",
        (
            floating["direction"] == "RECEIVE",
            fixed["rate"],
            floating["spread"],
            floating["index_id"],
            floating["tenor"],
            js(fixed["schedule"]),
            js(floating["schedule"]),
            vid,
        ),
    )
    for p in payments:
        c.execute(
            "INSERT INTO irs_period VALUES (%s,%s,%s,%s,%s,%s)",
            (
                vid,
                p["leg"],
                p["period_no"],
                p["start_date"],
                p["end_date"],
                p["payment_date"],
            ),
        )
        for i, o in enumerate(p["observations"], 1):
            c.execute(
                """INSERT INTO irs_observation VALUES (%s,'FLOAT',%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    vid,
                    p["period_no"],
                    i,
                    o["index_id"],
                    o["observation_date"],
                    o["next_business_date"],
                    o["applied_from"],
                    o["applied_to"],
                    o["due_at"],
                ),
            )


def valuation_inputs(c, trade, context, artifacts):
    vid = trade["trade_version_id"]
    terms = one(c, "SELECT * FROM irs_terms WHERE trade_version_id=%s", (vid,))
    periods = {"FIXED": [], "FLOAT": []}
    for p in rows(
        c,
        "SELECT * FROM irs_period WHERE trade_version_id=%s ORDER BY leg,period_no",
        (vid,),
    ):
        periods[p["leg"]].append(
            CouponPeriod(
                p["start_date"], p["end_date"], p["payment_date"], p["period_no"]
            )
        )
    observations = {}
    for obs, use in requirements.trade_uses(c, [vid], context["valuation_date"]):
        observations.setdefault(use["period"], []).append(obs)
    return {
        "notional": trade["notional"],
        "fixed_rate": terms["fixed_rate"],
        "spread": terms["spread"],
        "receive_float": terms["receive_float"],
        "fixed_periods": periods["FIXED"],
        "float_periods": periods["FLOAT"],
        "contract_observations": observations,
        "valuation_date": context["valuation_date"],
        "cutoff": context["fixing_cutoff"],
        "calendar": None,
        "index": None,
        "forecast_df": irs_curves.lookup(artifacts.get("SYN_ON_FORECAST")),
        "discount_df": irs_curves.lookup(artifacts.get("JPY_DISCOUNT")),
    }
