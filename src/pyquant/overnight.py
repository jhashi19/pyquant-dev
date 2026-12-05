"""JPY overnight coupons and single-period OIS on resolved, in-memory inputs."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import exp, expm1, fsum, isfinite, log1p
from zoneinfo import ZoneInfo

from .valuation import Problem, adjust, checked, following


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
    """SYN-365-P1 uses adjusted accrual dates, Modified Following, ACT/365F."""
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

    @property
    def key(self):
        return self.index_id, "ON", self.observation_date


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
            tenor="ON",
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


def compound_coupon(classified, snapshot, forecast_df):
    logs, observations = [], []
    for obs, status in classified:
        fixing_id = curve_id = None
        if status == "ACTUAL":
            version = snapshot[obs.key]
            fixing_id = version["fixing_version_id"]
            rate = float(version["normalized_value"])
        else:
            if forecast_df is None:
                raise Problem(
                    "MISSING_CURVE",
                    f"{obs.index_id}/ON の予測曲線がありません",
                    issue_details={"index_id": obs.index_id, "tenor": "ON"},
                )
            q0, curve_id = forecast_df(obs.observation_date)
            q1, end_curve_id = forecast_df(obs.next_business_date)
            if end_curve_id != curve_id:
                raise Problem("INCOMPATIBLE_CURVE", "予測係数の版が一致しません")
            index_days = (obs.next_business_date - obs.observation_date).days
            rate = (checked(q0, True) / checked(q1, True) - 1) * 365 / index_days
        days = (obs.applied_to - obs.applied_from).days
        logs.append(log_factor(rate, days))
        observations.append(
            {
                "observation_no": obs.observation_no,
                "index_id": obs.index_id,
                "tenor": "ON",
                "observation_date": obs.observation_date,
                "due_at": obs.due_at,
                "from_date": obs.applied_from,
                "to_date": obs.applied_to,
                "next_business_date": obs.next_business_date,
                "days": days,
                "rate": rate,
                "status": status,
                "fixing_version_id": fixing_id,
                "forecast_artifact_id": curve_id,
            }
        )
    try:
        return checked(expm1(fsum(logs))), observations
    except OverflowError as exc:
        raise Problem("NON_FINITE_RESULT", "後決め複利が数値の範囲外です") from exc


def price_overnight_irs(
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
    # Resolve every remaining fixing before consulting either curve. Preserve
    # contract period numbers even when earlier coupons have already settled.
    remaining = [
        (leg, period.period_no or number, period)
        for leg, periods in (("FIXED", fixed_periods), ("FLOAT", float_periods))
        for number, period in enumerate(periods, 1)
        if period.payment_date > valuation_date
    ]
    classified = {
        number: [
            (o, require_observation(o, snapshot, cutoff))
            for o in contract_observations[number]
        ]
        if contract_observations is not None
        else classified_observations(period, calendar, index, cutoff, snapshot)
        for leg, number, period in remaining
        if leg == "FLOAT"
    }
    if remaining and discount_df is None:
        raise Problem("MISSING_CURVE", "支払日の割引曲線がありません")
    cashflows = []
    for leg, number, period in remaining:
        alpha = (period.end - period.start).days / 365
        observations = []
        if leg == "FLOAT":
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
