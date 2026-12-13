"""Resolve IRS draft terms to immutable contract payments and observations."""

import re
from calendar import monthrange
from dataclasses import asdict
from datetime import UTC, date
from decimal import Decimal, InvalidOperation
from itertools import pairwise

from pydantic import BaseModel, ConfigDict, StrictInt, field_validator, model_serializer

from . import irs_curves, requirements
from .db import Problem, js, one, rows
from .overnight import (
    DAY_BASIS,
    CouponPeriod,
    coupon_period,
    overnight_observations,
    term_observation,
    three_month_date,
)
from .reference import get_ref

FLOAT_FORMULA = "符号 × N × (複利因子 − 1 ＋ spread × ACT/365F)"
TERM_FORMULA = "符号 × N × (3M金利 ＋ spread) × ACT/360"


DECIMAL_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
OBSERVATION_OPTIONS = ("observation_shift", "lookback", "lockout")


class DraftFields(BaseModel):
    # Preserve unrecognised conventions in drafts so preview can identify the exact field.
    model_config = ConfigDict(extra="allow")


class ScheduleInput(DraftFields):
    start: str | None = None
    end: str | None = None
    frequency: str | None = None
    rule_key: str | None = None
    roll_day: StrictInt | str | None = None
    stub: str | None = None
    payment_lag_business_days: StrictInt | None = None

    @field_validator("roll_day", mode="before")
    @classmethod
    def roll_type(cls, value):
        if value is not None and type(value) not in (int, str):
            raise ValueError("ロール日には1〜31またはEOMを指定してください")
        return value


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
    stub_rate_rule: str | None = None
    observation_shift: StrictInt | None = None
    lookback: StrictInt | None = None
    lockout: StrictInt | None = None

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        # Existing createTrade receipts include these optional inputs only when supplied.
        data = handler(self)
        for name in (*OBSERVATION_OPTIONS, "stub_rate_rule"):
            if name not in self.model_fields_set:
                data.pop(name, None)
        return data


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


def storable_decimal(number, path):
    if (
        not number.is_finite()
        or number.adjusted() > 131071
        or number.as_tuple().exponent < -16383
    ):
        invalid(path, "PostgreSQLのnumericに保存できる範囲を超えています")
    return number


def decimal_input(value, path):
    if not isinstance(value, str) or DECIMAL_TEXT.fullmatch(value) is None:
        invalid(path, "ASCIIの十進文字列を指定してください")
    try:
        return storable_decimal(Decimal(value), path)
    except InvalidOperation:
        invalid(path)


def fixed_coupon_amount(notional, rate, period, direction, basis=365):
    amount = notional * rate * (period.end - period.start).days / basis
    if direction == "PAY":
        amount = -amount
    storable_decimal(amount, "terms.fixed_leg.rate")
    # Match the sign of zero and scale returned by PostgreSQL numeric.
    return Decimal(format(amount.copy_abs() if amount.is_zero() else amount, "f"))


def check_text(value, path):
    """PostgreSQL text and jsonb reject NUL, including inside unknown draft fields."""
    if isinstance(value, str) and "\x00" in value:
        invalid(path, "NUL文字を含む値は保存できません")
    if isinstance(value, dict):
        for key, child in value.items():
            if "\x00" in key:
                invalid(path, "項目名にNUL文字は使用できません")
            check_text(child, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            check_text(child, f"{path}[{index}]")


def merge_terms(previous, patch):
    if not isinstance(patch, dict):
        return patch
    result = previous.copy() if isinstance(previous, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        else:
            result[key] = merge_terms(result.get(key), value)
    return result


def validate_rate_inputs(terms):
    for leg, name in (("fixed_leg", "rate"), ("float_leg", "spread")):
        value = (terms.get(leg) or {}).get(name)
        if value is not None:
            decimal_input(value, f"terms.{leg}.{name}")


def terms_detail(c, vid):
    term = c.execute(
        "SELECT * FROM irs_terms WHERE trade_version_id=%s", (vid,)
    ).fetchone()
    if not term:
        return {}
    if term["entered_terms"] is not None:
        entered = term["entered_terms"]
        if term["tenor"] == "3M":
            entered["float_leg"]["stub_rate_rule"] = term["stub_rate_rule"]
        return entered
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
            "stub_rate_rule": term["stub_rate_rule"],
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
    if type(lag) is not int or lag < 0:
        invalid(path + ".payment_lag_business_days")
    frequency = schedule.get("frequency")
    boundaries = [start, end]
    stub_boundary = None
    if frequency == "TERM":
        for name in ("stub", "roll_day"):
            if schedule.get(name) is not None:
                invalid(path + "." + name, "単一期のロール日・スタブは省略してください")
    else:
        months = {"1M": 1, "3M": 3, "6M": 6, "1Y": 12}.get(frequency)
        if months is None:
            invalid(path + ".frequency")
        stub = schedule.get("stub")
        if stub is None:
            stub = "SHORT_FINAL"
        if stub not in ("SHORT_INITIAL", "LONG_INITIAL", "SHORT_FINAL", "LONG_FINAL"):
            invalid(path + ".stub")
        backwards = stub.endswith("INITIAL")
        anchor, limit = (end, start) if backwards else (start, end)
        roll = (
            schedule["roll_day"] if schedule.get("roll_day") is not None else anchor.day
        )
        if roll != "EOM" and str(roll) not in {str(d) for d in range(1, 32)}:
            invalid(path + ".roll_day")
        # Only the designated end may be a stub. Anchor the opposite end
        # on the unadjusted roll date, clipping 29..31 in shorter months.
        roll = 31 if roll == "EOM" else int(roll)
        if anchor.day != min(roll, monthrange(anchor.year, anchor.month)[1]):
            invalid(
                path + ".roll_day",
                "スタブと反対側の契約境界をロール日に合わせてください",
            )
        regular = [anchor]
        month_index = anchor.year * 12 + anchor.month - 1
        while True:
            month_index += -months if backwards else months
            year, month = divmod(month_index, 12)
            last_day = monthrange(year, month + 1)[1]
            candidate = date(year, month + 1, min(roll, last_day))
            if candidate <= limit if backwards else candidate >= limit:
                break
            regular.append(candidate)
        if candidate != limit:
            stub_boundary = limit
            if stub.startswith("LONG") and len(regular) > 1:
                regular.pop()
        boundaries = sorted([*regular, limit])
    for left, right in pairwise(boundaries):
        try:
            period = coupon_period(left, right, calendar, lag)
        except Problem as exc:
            raise Problem(exc.body["code"], str(exc), field=path) from exc
        yield period, right, stub_boundary in (left, right)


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
            ("direction", "schedule", "rate") if fixed else FloatingLeg.model_fields,
            path,
        )
        if value.get("direction") not in ("RECEIVE", "PAY") or (
            not fixed and value["direction"] == terms["fixed_leg"]["direction"]
        ):
            invalid(path + ".direction")
        number = decimal_input(
            value.get("rate" if fixed else "spread"),
            path + (".rate" if fixed else ".spread"),
        )
        periods = contract_periods(value.get("schedule"), ref, path + ".schedule")
        if not fixed:
            for name in OBSERVATION_OPTIONS:
                option = value.get(name)
                if option is not None and (type(option) is not int or option != 0):
                    invalid(path + "." + name, "観測の調整日数は0を指定してください")
            idx = ref.get("index_conventions", {}).get(value.get("index_id"))
            if not idx or idx["ccy"] != t["cf_ccy"]:
                invalid(path + ".index_id")
            if value.get("tenor") not in ("ON", "3M") or value["tenor"] != idx["tenor"]:
                invalid(path + ".tenor")
            stub_rule = value.get("stub_rate_rule")
            if stub_rule is not None and (
                idx["tenor"] == "ON" or stub_rule != "REGULAR_TENOR"
            ):
                invalid(path + ".stub_rate_rule")
            if idx["tenor"] == "3M" and (value.get("schedule") or {}).get(
                "frequency"
            ) not in ("TERM", "3M"):
                invalid(
                    path + ".schedule.frequency", "単一期または3Mを指定してください"
                )
        for no, (period, unadjusted_end, stub) in enumerate(periods, 1):
            rule = ref["coupon_rules"][value["schedule"]["rule_key"]]
            basis = DAY_BASIS[rule["day_count"]]
            observations = []
            if not fixed:
                if idx["day_count"] != rule["day_count"]:
                    invalid(path + ".index_id", "指数と利息の規約を確認してください")
                if idx["tenor"] == "3M":
                    reset = term_observation(period, ref["calendar"], idx)
                    if value["schedule"]["frequency"] == "TERM":
                        start = date.fromisoformat(value["schedule"]["start"])
                        stub = (
                            unadjusted_end != three_month_date(start)
                            and period.end != reset.index_maturity_date
                        )
                    if stub and not stub_rule:
                        invalid(
                            path + ".stub_rate_rule",
                            "端数期に使用する金利を指定してください",
                        )
                    resets = [reset]
                else:
                    resets = overnight_observations(
                        period.start, period.end, ref["calendar"], idx
                    )
                observations = [
                    dict(
                        asdict(o),
                        observation_no=i,
                        due_at=o.due_at.astimezone(UTC),
                        trade_version_id=t["trade_version_id"],
                        leg="FLOAT",
                        period_no=no,
                    )
                    for i, o in enumerate(resets, 1)
                ]
            name = "FIXED" if fixed else "FLOAT"
            payments.append(
                {
                    "trade_version_id": t["trade_version_id"],
                    "event_key": name + "_COUPON",
                    "payment_no": no,
                    "leg": name,
                    "period_no": no,
                    "start_date": period.start,
                    "end_date": period.end,
                    "unadjusted_date": unadjusted_end,
                    "payment_date": period.payment_date,
                    "ccy": t["cf_ccy"],
                    "amount": fixed_coupon_amount(
                        t["notional"], number, period, value["direction"], basis
                    )
                    if fixed
                    else None,
                    "formula": None
                    if fixed
                    else TERM_FORMULA
                    if idx["tenor"] == "3M"
                    else FLOAT_FORMULA,
                    "observations": observations,
                }
            )
    return sorted(
        payments, key=lambda p: (p["payment_date"], p["event_key"], p["payment_no"])
    )


def store_schedule(c, t, payments):
    vid = t["trade_version_id"]
    fixed, floating = t["terms"]["fixed_leg"], t["terms"]["float_leg"]
    c.execute(
        """UPDATE irs_terms SET receive_float=%s,fixed_rate=%s,spread=%s,index_id=%s,tenor=%s,
                 fixed_schedule=%s,float_schedule=%s,stub_rate_rule=%s WHERE trade_version_id=%s""",
        (
            floating["direction"] == "RECEIVE",
            Decimal(fixed["rate"]),
            Decimal(floating["spread"]),
            floating["index_id"],
            floating["tenor"],
            js(fixed["schedule"]),
            js(floating["schedule"]),
            floating.get("stub_rate_rule"),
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
                """INSERT INTO irs_observation (
                    trade_version_id,leg,period_no,observation_no,index_id,observation_date,next_business_date,
                    applied_from,applied_to,due_at,tenor,index_value_date,index_maturity_date)
                    VALUES (%s,'FLOAT',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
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
                    o["tenor"],
                    o["index_value_date"],
                    o["index_maturity_date"],
                ),
            )


def valuation_inputs(c, trade, context, artifacts):
    vid = trade["trade_version_id"]
    terms = one(c, "SELECT * FROM irs_terms WHERE trade_version_id=%s", (vid,))
    ref = get_ref(c, trade["ref_id"])
    index = ref["index_conventions"][terms["index_id"]]
    component = irs_curves.FORECAST_KEYS[terms["index_id"], terms["tenor"]]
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
        "calendar": ref["calendar"],
        "index": index,
        "forecast_df": irs_curves.lookup(artifacts.get(component)),
        "discount_df": irs_curves.lookup(artifacts.get("JPY_DISCOUNT")),
    }
