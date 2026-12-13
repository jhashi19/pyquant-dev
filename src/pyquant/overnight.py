"""JPY IRS coupons and single-period OIS on resolved, in-memory inputs."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import exp, expm1, fsum, isfinite, log1p
from zoneinfo import ZoneInfo

from .valuation import Problem, adjust, checked, following

DAY_BASIS = {"ACT/360": 360, "ACT/365F": 365}


@dataclass(frozen=True)
class CouponPeriod:
    start: date
    end: date
    payment_date: date
    period_no: int | None = None

    def __post_init__(self):
        if not self.start < self.end <= self.payment_date:
            raise Problem(
                "INVALID_SCHEDULE", "利息期間と支払日の順序を確認してください"
            )


def coupon_period(start, end, calendar, payment_lag):
    """Adjust accrual boundaries before applying the payment lag."""
    if payment_lag < 0:
        raise Problem(
            "INVALID_SCHEDULE", "支払遅延には0以上の営業日数を指定してください"
        )
    start, end = adjust(start, calendar), adjust(end, calendar)
    payment = end
    for _ in range(payment_lag):
        payment = following(payment + timedelta(days=1), calendar)
    return CouponPeriod(start, end, payment)


@dataclass(frozen=True)
class Observation:
    index_id: str
    observation_date: date
    next_business_date: date
    applied_from: date
    applied_to: date
    due_at: datetime
    observation_no: int | None = None
    tenor: str = "ON"
    index_value_date: date | None = None
    index_maturity_date: date | None = None

    @property
    def key(self):
        return self.index_id, self.tenor, self.observation_date


def overnight_observations(start, end, calendar, index):
    """One fixing per business day. A partial weekend still uses the full index tenor."""
    if start >= end:
        raise Problem("INVALID_SCHEDULE", "観測の開始日は終了日より前にしてください")
    if (
        index["tenor"] != "ON"
        or index["day_count"] != "ACT/365F"
        or index["publication_lag_business_days"] != 1
        or index["observation_calendar"] != calendar["key"]
        or index["publication_calendar"] != calendar["key"]
    ):
        raise Problem(
            "INVALID_INDEX",
            "対応する翌日物指数・公表規約・カレンダーを指定してください",
        )
    obs = following(start, calendar, -1)
    clock = time.fromisoformat(index["publication_time"])
    zone = ZoneInfo(index["timezone"])
    while obs < end:
        nxt = following(obs + timedelta(days=1), calendar)
        yield Observation(
            index["index_id"],
            obs,
            nxt,
            max(obs, start),
            min(nxt, end),
            datetime.combine(nxt, clock, zone),
        )
        obs = nxt


def three_month_date(start, *, month_end=False):
    year, month = divmod(start.year * 12 + start.month - 1 + 3, 12)
    last = monthrange(year, month + 1)[1]
    return date(year, month + 1, last if month_end else min(start.day, last))


def term_observation(period, calendar, index):
    """Fix two business days before A. The index maturity is independent of B."""
    if (
        index["tenor"] != "3M"
        or index["day_count"] != "ACT/360"
        or index["value_lag_business_days"] != 2
        or index["publication_lag_business_days"] != 0
        or index["observation_calendar"] != calendar["key"]
        or index["publication_calendar"] != calendar["key"]
    ):
        raise Problem(
            "INVALID_INDEX", "3M指数の起算・公表規約とカレンダーを確認してください"
        )
    lag = index["value_lag_business_days"]
    obs = period.start
    for _ in range(lag):
        obs = following(obs - timedelta(days=1), calendar, -1)
    value = obs
    for _ in range(lag):
        value = following(value + timedelta(days=1), calendar)
    next_day = following(obs + timedelta(days=1), calendar)
    last = value.replace(day=monthrange(value.year, value.month)[1])
    eom = value == following(last, calendar, -1)
    maturity = adjust(three_month_date(value, month_end=eom), calendar)
    due = datetime.combine(
        obs, time.fromisoformat(index["publication_time"]), ZoneInfo(index["timezone"])
    )
    return Observation(
        index["index_id"],
        obs,
        next_day,
        period.start,
        period.end,
        due,
        tenor=index["tenor"],
        index_value_date=value,
        index_maturity_date=maturity,
    )


def fixing_status(observation, snapshot, cutoff):
    """snapshot contains only the versions eligible at its frozen information cutoff."""
    if cutoff.utcoffset() is None:
        raise Problem("INVALID_TIMESTAMP", "確定レートの締切には時差が必要です")
    if observation.key in snapshot:
        return "ACTUAL"
    return "MISSING" if observation.due_at <= cutoff else "FORECAST"


def require_observation(observation, snapshot, cutoff):
    status = fixing_status(observation, snapshot, cutoff)
    if status == "MISSING":
        raise Problem(
            "MISSING_FIXING",
            f"{observation.key} の確定レートが不足しています",
            index_id=observation.index_id,
            tenor=observation.tenor,
            observation_date=observation.observation_date.isoformat(),
            due_at=observation.due_at.isoformat(),
        )
    return status


def log_factor(rate, days):
    accrued = checked(rate * days / 365)
    if accrued <= -1:
        raise Problem("INVALID_COMPOUND_FACTOR", "日次複利の因子が正になりません")
    return log1p(accrued)


def classified_observations(period, calendar, index, cutoff, snapshot):
    return [
        (obs, require_observation(obs, snapshot, cutoff))
        for obs in overnight_observations(period.start, period.end, calendar, index)
    ]


def floating_coupon(period, calendar, index, cutoff, snapshot, forecast_df):
    classified = classified_observations(period, calendar, index, cutoff, snapshot)
    return compound_coupon(classified, snapshot, forecast_df)


def resolve_rate(obs, status, snapshot, forecast_df):
    fixing_id = curve_id = None
    if status == "ACTUAL":
        version = snapshot[obs.key]
        fixing_id = version["fixing_version_id"]
        rate = float(version["normalized_value"])
    else:
        if forecast_df is None:
            raise Problem(
                "MISSING_CURVE",
                f"{obs.index_id}/{obs.tenor} の予測曲線がありません",
                issue_details={"index_id": obs.index_id, "tenor": obs.tenor},
            )
        start = obs.index_value_date or obs.observation_date
        end = obs.index_maturity_date or obs.next_business_date
        q0, curve_id = forecast_df(start)
        q1, end_curve_id = forecast_df(end)
        if end_curve_id != curve_id:
            raise Problem("INCOMPATIBLE_CURVE", "予測係数の版が一致しません")
        basis = 360 if obs.tenor == "3M" else 365
        rate = (checked(q0, True) / checked(q1, True) - 1) * basis / (end - start).days
    return {
        "observation_no": obs.observation_no,
        "index_id": obs.index_id,
        "tenor": obs.tenor,
        "observation_date": obs.observation_date,
        "due_at": obs.due_at,
        "from_date": obs.applied_from,
        "to_date": obs.applied_to,
        "next_business_date": obs.next_business_date,
        "index_value_date": obs.index_value_date,
        "index_maturity_date": obs.index_maturity_date,
        "days": (obs.applied_to - obs.applied_from).days,
        "rate": checked(rate),
        "status": status,
        "fixing_version_id": fixing_id,
        "forecast_artifact_id": curve_id,
    }


def compound_coupon(classified, snapshot, forecast_df):
    logs, observations = [], []
    for obs, status in classified:
        resolved = resolve_rate(obs, status, snapshot, forecast_df)
        logs.append(log_factor(resolved["rate"], resolved["days"]))
        observations.append(resolved)
    try:
        return checked(expm1(fsum(logs))), observations
    except OverflowError as exc:
        raise Problem("NON_FINITE_RESULT", "後決め複利が数値の範囲外です") from exc


def price_irs(
    *,
    notional,
    fixed_rate,
    spread,
    receive_float,
    fixed_periods,
    float_periods,
    calendar,
    index,
    valuation_date,
    cutoff,
    snapshot,
    forecast_df,
    discount_df,
    contract_observations=None,
):
    """Amounts are in the contract currency. Both signed legs remain visible after netting."""
    n = checked(float(notional), True)
    float_sign = 1 if receive_float else -1
    tenor = index["tenor"]
    day_basis = DAY_BASIS[index["day_count"]]
    # Resolve every remaining fixing before consulting either curve. Preserve
    # contract period numbers even when earlier coupons have already settled.
    remaining = [
        (leg, period.period_no or number, period)
        for leg, periods in (("FIXED", fixed_periods), ("FLOAT", float_periods))
        for number, period in enumerate(periods, 1)
        if period.payment_date > valuation_date
    ]
    classified = {}
    for leg, number, period in remaining:
        if leg != "FLOAT":
            continue
        if contract_observations is not None:
            resets = contract_observations[number]
        elif tenor == "3M":
            resets = [term_observation(period, calendar, index)]
        else:
            resets = overnight_observations(period.start, period.end, calendar, index)
        classified[number] = [
            (o, require_observation(o, snapshot, cutoff)) for o in resets
        ]
    if remaining and discount_df is None:
        raise Problem("MISSING_CURVE", "支払日の割引曲線がありません")
    cashflows = []
    for leg, number, period in remaining:
        alpha = (period.end - period.start).days / day_basis
        observations = []
        if leg == "FLOAT" and tenor == "3M":
            ((obs, status),) = classified[number]
            rate = resolve_rate(obs, status, snapshot, forecast_df)
            observations = [rate]
            amount = float_sign * n * (rate["rate"] + float(spread)) * alpha
        elif leg == "FLOAT":
            compound, observations = compound_coupon(
                classified[number], snapshot, forecast_df
            )
            amount = float_sign * n * (compound + float(spread) * alpha)
        else:
            amount = -float_sign * n * float(fixed_rate) * alpha
        df, artifact = discount_df(period.payment_date)
        cashflows.append(
            {
                "leg": leg,
                "period_no": number,
                "payment_date": period.payment_date,
                "amount": checked(amount),
                "observations": observations,
                "discount_factor": checked(df, True),
                "discount_artifact_id": artifact,
                "discounted_amount": checked(amount * df),
            }
        )
    return {
        "cashflows": cashflows,
        "pv": checked(fsum(row["discounted_amount"] for row in cashflows)),
    }


# Preserve the public entry point for earlier numerical callers.
price_overnight_irs = price_irs


def calibrate_started_ois(
    origin, start, end, fixed_rate, calendar, index, cutoff, snapshot
):
    """End-date DF of a started, single-payment ACT/365F par OIS with a log-linear curve."""
    start, end = adjust(start, calendar), adjust(end, calendar)
    if not start < origin < end:
        raise Problem(
            "INVALID_OIS", "開始済みOISの開始日・市場日・終了日を確認してください"
        )
    return ois_terminal_df(
        origin,
        start,
        end,
        fixed_rate,
        classified_observations(
            CouponPeriod(start, end, end), calendar, index, cutoff, snapshot
        ),
        snapshot,
    )


def ois_terminal_df(origin, start, end, fixed_rate, classified, snapshot):
    """Fit the one unknown log-DF slope after compounding all frozen observations."""
    known_logs = []
    forecast_days = 0
    for obs, status in classified:
        days = (obs.applied_to - obs.applied_from).days
        if status == "ACTUAL":
            known_logs.append(
                log_factor(float(snapshot[obs.key]["normalized_value"]), days)
            )
        elif obs.observation_date < origin:
            raise Problem(
                "CURVE_OUT_OF_RANGE",
                f"{obs.index_id} の予測始点 {obs.observation_date} は市場日前です",
            )
        else:
            forecast_days += days
    if not forecast_days:
        raise Problem("INVALID_OIS", "未知ノードを決める予測区間がありません")
    # Every forecast factor spans whole index days between the adjusted endpoints.
    accrued = float(fixed_rate) * ((end - start).days / 365)
    if not isfinite(accrued) or accrued <= -1:
        raise Problem("INVALID_OIS", "OISの固定金利が定義域外です")
    fixed_log = log1p(accrued)
    log_df = (fsum(known_logs) - fixed_log) * (end - origin).days / forecast_days
    try:
        return checked(exp(log_df), True)
    except (OverflowError, Problem) as exc:
        raise Problem("CURVE_DOMAIN", "OISの終端係数が数値の範囲外です") from exc
