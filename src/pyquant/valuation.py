"""Stage 1 conventions. No database or wall-clock dependencies."""

from datetime import date, timedelta
from math import exp, expm1, fsum, isfinite, log, log1p

from .db import Problem


def day(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


def business(d, calendar):
    if not day(calendar["start"]) <= d <= day(calendar["end"]):
        raise Problem(
            "CALENDAR_OUT_OF_RANGE",
            f"{calendar['key']} 営業日判定: カレンダーの収録範囲外です {d} ({calendar['start']}〜{calendar['end']})",
        )
    return d.weekday() < 5 and d.isoformat() not in calendar["holidays"]


def following(d, calendar, direction=1):
    while not business(d, calendar):
        d += timedelta(days=direction)
    return d


def adjust(d, calendar):
    after = following(d, calendar)
    return after if after.month == d.month else following(d, calendar, -1)


def schedule(start, end, calendar):
    spans = []
    current = adjust(start, calendar)
    end = adjust(end, calendar)
    while current < end:
        nxt = min(end, following(current + timedelta(days=1), calendar))
        spans.append((nxt - current).days)
        current = nxt
    return spans


def checked(value, positive=False):
    if value is None:
        raise Problem("MISSING_DISCOUNT_FACTOR", "対象CFの割引係数がありません")
    if not isfinite(value) or (positive and value <= 0):
        raise Problem("NON_FINITE_RESULT", "係数または評価額が数値の範囲外です")
    return value


def calibrate(origin, start, end, rate, calendar):
    start, end = adjust(start, calendar), adjust(end, calendar)
    spans = schedule(start, end, calendar)
    total = (end - origin).days
    alpha = sum(spans) / 365
    if not origin <= start < end or 1 + rate * alpha <= 0:
        raise Problem("INVALID_OIS", "OISの日付または金利の定義域が不正です")

    def residual(x):
        try:
            checked(exp(x), True)
            logs = []
            for days in spans:
                delta = days / 365
                forward = expm1(-x * days / total) / delta
                checked(1 + forward * delta, True)
                logs.append(log1p(forward * delta))
            return checked(expm1(fsum(logs)) - rate * alpha)
        except (ValueError, OverflowError, Problem) as exc:
            raise Problem(
                "CURVE_DOMAIN",
                f"JPY-OIS-SYN の探索区間 [{lo}, {hi}] が数値の範囲外です log DF={x}",
            ) from exc

    lo, hi = -0.02, 0.02
    for _ in range(33):
        lower, upper = residual(lo), residual(hi)
        if lower == 0:
            return exp(lo), 0
        if upper == 0:
            return exp(hi), 0
        if lower >= 0 >= upper:
            break
        lo, hi = lo * 2, hi * 2
    else:
        raise Problem("NO_BRACKET", "OISの解を挟めません")
    for iteration in range(1, 97):
        mid = (lo + hi) / 2
        error = residual(mid)
        if error == 0 or hi - lo <= 1e-13:
            return exp(mid), iteration
        if error > 0:
            lo = mid
        else:
            hi = mid
    raise Problem("NO_CONVERGENCE", "OISが収束しません")


def discount(origin, end, terminal_df, spread, target, artifact_id=None):
    if not origin <= target <= end:
        raise Problem(
            "CURVE_OUT_OF_RANGE",
            f"{target} はカーブ {artifact_id or 'JPY'} の区間 {origin}〜{end} の外です",
        )
    try:
        days = (target - origin).days
        return checked(
            exp(
                log(terminal_df) * days / (end - origin).days
                - float(spread) * days / 365
            ),
            True,
        )
    except (ValueError, OverflowError, ZeroDivisionError) as exc:
        raise Problem("NON_FINITE_RESULT", "割引係数を計算できません") from exc


def price(trade, payments, valuation_date, lookup):
    cashflows = []
    for payment in payments:
        if payment["payment_date"] <= valuation_date:
            continue
        if payment["event_key"] != "REDEEM":
            raise Problem("UNSETTLED_BOND", "受渡済み債券を指定してください")
        df, artifact = lookup(payment["payment_date"])
        cashflows.append(
            {
                **payment,
                "discount_factor": checked(df, True),
                "discount_artifact_id": artifact,
                "discounted_amount": checked(float(payment["amount"]) * df),
            }
        )
    pv = checked(fsum(row["discounted_amount"] for row in cashflows))
    dirty = checked(abs(pv) / float(trade["notional"]) * 100)
    return {
        "pv": pv,
        "cashflows": cashflows,
        "bond_price": {
            "settlement_date": valuation_date,
            "clean": dirty,
            "dirty": dirty,
            "accrued": 0.0,
            "unit": "PER_100",
        },
    }
