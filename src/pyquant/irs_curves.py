"""Calibration and independent repricing of IRS market components."""

from math import exp, isfinite, log1p

from .db import Problem
from .overnight import (
    CouponPeriod,
    classified_observations,
    compound_coupon,
    ois_terminal_df,
)
from .valuation import adjust, calibrate, checked, day, discount

FORECAST_KEYS = {
    ("SYN-ON", "ON"): "SYN_ON_FORECAST",
    ("SYN-TERM", "3M"): "SYN_TERM_3M_FORECAST",
}


def lookup(artifact):
    if artifact is None:
        return None

    def value(d):
        return discount(
            artifact["origin"],
            artifact["end_date"],
            artifact["terminal_df"],
            0,
            d,
            artifact["artifact_id"],
        ), artifact["artifact_id"]

    return value


def instrument(spec, quotes, ref, origin):
    matches = spec["quotes"].keys() & quotes.keys()
    if len(matches) != 1:
        raise Problem("MISSING_QUOTE", "構成ごとに1件の構築入力を採用してください")
    key = matches.pop()
    start, end = (adjust(day(d), ref["calendar"]) for d in spec["quotes"][key])
    if spec["type"] == "PAR_FRA" and start >= end:
        raise Problem(
            "INVALID_FRA",
            f"{FORECAST_KEYS[spec['index_id'], spec['tenor']]} {key} {origin} {start}→{end} の日程が不正です",
        )
    return quotes[key], CouponPeriod(start, end, end)


def fra_terminal_df(origin, start, end, rate):
    """Solve Q(U)/Q(V) = 1 + rate * delta on a single log-linear segment."""
    if not origin <= start < end:
        raise Problem("INVALID_FRA", "市場日・指数価値日・満期の順序が不正です")
    accrued = rate * ((end - start).days / 360)
    if not isfinite(accrued):
        raise Problem("CURVE_DOMAIN", "FRAの利息が数値の範囲外です")
    if accrued <= -1:
        raise Problem("INVALID_FRA", "FRAの元利係数が正になりません")
    try:
        return checked(
            exp(-log1p(accrued) * (end - origin).days / (end - start).days), True
        )
    except (Problem, OverflowError) as exc:
        raise Problem("CURVE_DOMAIN", "FRAの終端係数が数値の範囲外です") from exc


def calibrate_component(spec, quotes, ref, origin, cutoff, snapshot):
    quote, p = instrument(spec, quotes, ref, origin)
    rate = float(quote["normalized_value"])
    alpha = (p.end - p.start).days / 365
    iterations = 0
    if spec["type"] == "PAR_FRA":
        try:
            df = fra_terminal_df(origin, p.start, p.end, rate)
        except Problem as exc:
            key = FORECAST_KEYS[spec["index_id"], spec["tenor"]]
            raise Problem(
                exc.body["code"],
                f"{key} {quote['quote_key']} {origin} {p.start}→{p.end} {exc}",
            ) from exc
    elif spec["type"] == "SIMPLE_DEPOSIT":
        if p.start != origin:
            raise Problem("INVALID_DEPOSIT", "預金開始日と市場日を確認してください")
        df = 1 / checked(1 + rate * alpha, True)
    else:
        classified = classified_observations(
            p,
            ref["calendar"],
            ref["index_conventions"][spec["index_id"]],
            cutoff,
            snapshot,
        )
        if all(status == "FORECAST" for _, status in classified) and p.start >= origin:
            df, iterations = calibrate(origin, p.start, p.end, rate, ref["calendar"])
        else:
            df = ois_terminal_df(origin, p.start, p.end, rate, classified, snapshot)
    return quote, p.end, df, iterations


def reprice(spec, quotes, ref, cutoff, snapshot, artifact):
    quote, p = instrument(spec, quotes, ref, artifact["origin"])
    curve = lookup(artifact)
    if spec["type"] == "PAR_FRA":
        return quote, (curve(p.start)[0] / curve(p.end)[0] - 1) * 360 / (
            p.end - p.start
        ).days
    if spec["type"] == "SIMPLE_DEPOSIT":
        compound = curve(p.start)[0] / curve(p.end)[0] - 1
    else:
        obs = classified_observations(
            p,
            ref["calendar"],
            ref["index_conventions"][spec["index_id"]],
            cutoff,
            snapshot,
        )
        compound, _ = compound_coupon(obs, snapshot, curve)
    return quote, compound * 365 / (p.end - p.start).days
