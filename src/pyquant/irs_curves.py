"""Calibration and independent coupon repricing for the R2 market components."""

from .db import Problem
from .overnight import (
    CouponPeriod,
    classified_observations,
    compound_coupon,
    ois_terminal_df,
)
from .valuation import adjust, calibrate, checked, day, discount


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


def instrument(spec, quotes, ref):
    matches = spec["quotes"].keys() & quotes.keys()
    if len(matches) != 1:
        raise Problem("MISSING_QUOTE", "構成ごとに1件の構築入力を採用してください")
    key = matches.pop()
    start, end = (adjust(day(d), ref["calendar"]) for d in spec["quotes"][key])
    return quotes[key], CouponPeriod(start, end, end)


def calibrate_component(spec, quotes, ref, origin, cutoff, snapshot):
    quote, p = instrument(spec, quotes, ref)
    rate = float(quote["normalized_value"])
    alpha = (p.end - p.start).days / 365
    iterations = 0
    if spec["type"] == "SIMPLE_DEPOSIT":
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
    quote, p = instrument(spec, quotes, ref)
    curve = lookup(artifact)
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
