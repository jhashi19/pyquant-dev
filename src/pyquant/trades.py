from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Request
from psycopg import sql
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from . import irs
from .contracts import RequiredReason, TradeVersion
from .db import (
    Problem,
    audit,
    encoded,
    history,
    now,
    one,
    page,
    query_page,
    require_reason,
    rows,
    session,
    write,
)
from .reference import get_ref
from .valuation import adjust

router = APIRouter()
PRODUCT = Literal["DISCOUNT_BOND"]


class Terms(BaseModel):
    model_config = ConfigDict(extra="forbid")
    side: Literal["BUY", "SELL"] | None = None
    book_key: str | None = None
    issuer_key: str | None = None
    ref_id: UUID | None = None
    cf_ccy: str | None = None
    collateral_ccy: str | None = None
    csa_id: str | None = None
    payment_rule: str | None = None
    notional: Decimal | None = None
    redemption_amount: Decimal | None = None
    purchase_amount: Decimal | None = None
    trade_date: date | None = None
    settlement_date: date | None = None
    maturity_date: date | None = None
    effective_from: AwareDatetime | None = None

    @field_validator("notional", "redemption_amount", "purchase_amount", mode="before")
    @classmethod
    def decimal_string(cls, v, info):
        return irs.decimal_input(v, info.field_name) if v is not None else None


class NewTrade(Terms):
    product: PRODUCT


class NewIrs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product: Literal["IRS"]
    trade_date: date | None = None
    effective_from: AwareDatetime | None = None
    ref_id: UUID | None = None
    book_key: str | None = None
    cf_ccy: str | None = None
    collateral_ccy: str | None = None
    notional: Decimal | None = None
    terms: irs.IrsInput = Field(default_factory=irs.IrsInput)

    @field_validator("notional", mode="before")
    @classmethod
    def decimal_string(cls, value):
        return irs.decimal_input(value, "notional") if value is not None else None


class EditTrade(Terms):
    terms: irs.IrsInput | None = None
    draft_token: UUID


class Commit(BaseModel):
    draft_token: UUID
    reason: str = Field(
        default_factory=str, description="初回確定時は任意。変更版の確定時は必須。"
    )


class Discard(BaseModel):
    draft_token: UUID
    reason: RequiredReason


def trade_detail(c, id, vid, lock=False):
    query = "SELECT * FROM trade_version WHERE trade_id=%s AND trade_version_id=%s"
    trade = one(c, query + (" FOR UPDATE" if lock else ""), (id, vid))
    trade["contract_state"] = "ACTIVE" if trade["committed_at"] else None
    trade["payments"] = rows(
        c,
        "SELECT * FROM payment WHERE trade_version_id=%s ORDER BY payment_date,event_key,payment_no",
        (vid,),
    )
    if trade["product"] == "IRS":
        trade["terms"] = irs.terms_detail(c, vid)
        for p in trade["payments"]:
            period = one(
                c,
                "SELECT start_date,end_date FROM irs_period WHERE trade_version_id=%s AND leg=%s AND period_no=%s",
                (vid, p["leg"], p["period_no"]),
            )
            p.update(period)
            formula = (
                irs.TERM_FORMULA
                if trade["terms"]["float_leg"]["tenor"] == "3M"
                else irs.FLOAT_FORMULA
            )
            p["formula"] = formula if p["leg"] == "FLOAT" else None
            p["observations"] = rows(
                c,
                "SELECT * FROM irs_observation WHERE trade_version_id=%s AND leg=%s AND period_no=%s ORDER BY observation_no",
                (vid, p["leg"], p["period_no"]),
            )
    trade["history"] = history(c, vid)
    trade["job_ids"] = [
        x["job_id"]
        for x in rows(
            c,
            "SELECT job_id FROM context_member JOIN evaluation USING(context_id) WHERE trade_version_id=%s",
            (vid,),
        )
    ]
    return trade


def draft(c, id, vid, token=None):
    t = trade_detail(c, id, vid, True)
    if t["version_state"] != "DRAFT" or (
        token is not None and t["draft_token"] != token
    ):
        raise Problem(
            "DRAFT_CONFLICT",
            "取引版が更新されています",
            409,
            conflict=encoded(
                {
                    "current_state": t["version_state"],
                    "current_draft_token": t["draft_token"]
                    if t["version_state"] == "DRAFT"
                    else None,
                }
            ),
        )
    return t


def contract(c, t):
    if t["product"] == "IRS":
        return irs.contract(c, t)
    for key in Terms.model_fields:
        if key != "csa_id" and t[key] is None:
            raise Problem("INVALID_FIELD", f"{key} を入力してください", field=key)
    r = get_ref(c, t["ref_id"])
    if r["state"] != "PUBLISHED":
        raise Problem(
            "INVALID_REFERENCE", "公開済みの参照データ版が必要です", field="ref_id"
        )
    for field, group in (
        ("book_key", "books"),
        ("issuer_key", "issuers"),
        ("payment_rule", "payment_rules"),
        ("cf_ccy", "currencies"),
        ("collateral_ccy", "currencies"),
    ):
        if t[field] not in r[group]:
            raise Problem("UNKNOWN_KEY", "参照データ版に存在しません", field=field)
    for key in ("notional", "redemption_amount", "purchase_amount"):
        if t[key] <= 0:
            raise Problem("INVALID_AMOUNT", "正の金額を入力してください", field=key)
    if not t["trade_date"] <= t["settlement_date"] <= t["maturity_date"]:
        raise Problem(
            "INVALID_SCHEDULE",
            "約定日・受渡日・償還日の順を確認してください",
            field="settlement_date",
        )
    sign = 1 if t["side"] == "BUY" else -1
    return [
        {
            "event_key": event,
            "payment_no": 1,
            "unadjusted_date": dt,
            "payment_date": adjust(dt, r["calendar"]),
            "ccy": t["cf_ccy"],
            "amount": str(amount * sign),
        }
        for event, dt, amount in (
            ("BUY_SETTLE", t["settlement_date"], -t["purchase_amount"]),
            ("REDEEM", t["maturity_date"], t["redemption_amount"]),
        )
    ]


@router.post(
    "/trades", operation_id="createTrade", response_model=TradeVersion, status_code=201
)
def create_trade(
    request: Request, body: Annotated[NewTrade | NewIrs, Body(discriminator="product")]
):
    def create(c):
        values = body.model_dump()
        irs.check_text(values, "")
        terms = values.pop("terms", None)
        if terms is not None:
            irs.validate_rate_inputs(terms)
        cols = sql.SQL(",").join(map(sql.Identifier, values))
        slots = sql.SQL(",").join(sql.Placeholder() for _ in values)
        t = one(
            c,
            sql.SQL("INSERT INTO trade_version({}) VALUES ({}) RETURNING *").format(
                cols, slots
            ),
            tuple(values.values()),
        )
        if terms is not None:
            irs.save_input(c, t["trade_version_id"], terms)
        audit(c, t["trade_version_id"], "DRAFT")
        return trade_detail(c, t["trade_id"], t["trade_version_id"])

    return write(request, body, 201, create)


PATH = "/trades/{trade_id}/versions/{version_id}"


@router.get(
    PATH,
    operation_id="getTradeVersion",
    response_model=TradeVersion,
    response_model_exclude_unset=True,
)
def get_trade(trade_id: UUID, version_id: UUID):
    with session() as c:
        return encoded(trade_detail(c, trade_id, version_id))


@router.patch(PATH, operation_id="updateTradeDraft", response_model=TradeVersion)
def edit_trade(request: Request, trade_id: UUID, version_id: UUID, body: EditTrade):
    def edit(c):
        t = draft(c, trade_id, version_id, body.draft_token)
        fields = body.model_dump(exclude_unset=True, exclude={"draft_token"})
        irs.check_text(fields, "")
        if "terms" in fields:
            if t["product"] != "IRS":
                irs.invalid("terms")
            patch = fields.pop("terms")
            irs.validate_rate_inputs(patch or {})
            irs.save_input(c, version_id, irs.merge_terms(t["terms"], patch))
        if t["product"] == "IRS":
            for key in fields.keys() - NewIrs.model_fields.keys():
                irs.invalid(key)
        setters = [sql.SQL("{}=%s").format(sql.Identifier(key)) for key in fields]
        setters.append(sql.SQL("draft_token=gen_random_uuid()"))
        c.execute(
            sql.SQL("UPDATE trade_version SET {} WHERE trade_version_id=%s").format(
                sql.SQL(",").join(setters)
            ),
            (*fields.values(), version_id),
        )
        audit(c, version_id, "UPDATED")
        return trade_detail(c, trade_id, version_id)

    # Earlier receipts expanded omitted fields to null. A new envelope prevents an
    # ambiguous pre-migration receipt from being mistaken for an exact retry.
    return write(request, {"patch": body.model_dump(exclude_unset=True)}, 200, edit)


@router.post(
    PATH + "/preview",
    operation_id="previewTrade",
    response_model=TradeVersion,
    response_model_exclude_unset=True,
)
def preview(trade_id: UUID, version_id: UUID):
    with session() as c:
        t = draft(c, trade_id, version_id)
        return encoded({**t, "payments": contract(c, t)})


def finish(c, id, vid, body, commit):
    t = draft(c, id, vid, body.draft_token)
    state = "COMMITTED" if commit else "DISCARDED"
    why = (
        body.reason.strip()
        if commit and t["version_no"] == 1
        else require_reason(body.reason)
    )
    if commit:
        payments = contract(c, t)
        if t["product"] == "IRS":
            irs.store_schedule(c, t, payments)
        for p in payments:
            c.execute(
                """INSERT INTO payment VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    vid,
                    *[
                        p[k]
                        for k in (
                            "event_key",
                            "payment_no",
                            "unadjusted_date",
                            "payment_date",
                            "ccy",
                            "amount",
                        )
                    ],
                    p.get("leg"),
                    p.get("period_no"),
                ),
            )
        c.execute(
            "INSERT INTO trade_effective_slice VALUES (%s,%s,%s,tstzrange(%s,NULL,'[)'))",
            (vid, id, vid, t["effective_from"]),
        )
    c.execute(
        "UPDATE trade_version SET version_state=%s,committed_at=%s WHERE trade_version_id=%s",
        (state, now() if commit else None, vid),
    )
    audit(c, vid, state, why)
    return trade_detail(c, id, vid)


@router.post(PATH + "/commit", operation_id="commitTrade", response_model=TradeVersion)
def commit_trade(request: Request, trade_id: UUID, version_id: UUID, body: Commit):
    return write(
        request, body, 200, lambda c: finish(c, trade_id, version_id, body, True)
    )


@router.post(
    PATH + "/discard", operation_id="discardTrade", response_model=TradeVersion
)
def discard_trade(request: Request, trade_id: UUID, version_id: UUID, body: Discard):
    return write(
        request, body, 200, lambda c: finish(c, trade_id, version_id, body, False)
    )


@router.get("/trades", operation_id="listTrades")
def list_trades(
    book_key: str | None = None,
    product: str | None = None,
    cf_ccy: str | None = None,
    version_state: str | None = None,
    business_at: AwareDatetime | None = None,
    record_cutoff: AwareDatetime | None = None,
    contract_state: str | None = None,
    sort: str = "trade_id",
    page_size: int = 50,
    page_number: int = 1,
):
    where, params = [], []
    if business_at or record_cutoff:
        source = sql.SQL("trade_terms_at(%s,%s)")
        stamp = now()
        params.extend((business_at or stamp, record_cutoff or stamp))
    else:
        # Pick the latest live version, or the last discarded version if it is all that exists.
        # A version-state search can explicitly select a draft or the current committed terms.
        source = sql.SQL("""(SELECT DISTINCT ON (trade_id) * FROM trade_version
            WHERE version_state=coalesce(%s,version_state)
            ORDER BY trade_id,(version_state='DISCARDED'),version_no DESC) AS displayed""")
        params.append(version_state)

    for key, val in (
        ("book_key", book_key),
        ("product", product),
        ("cf_ccy", cf_ccy),
        ("version_state", version_state),
    ):
        if val:
            where.append(sql.SQL("{}=%s").format(sql.Identifier(key)))
            params.append(val)
    if contract_state:
        if contract_state != "ACTIVE":
            return page([], page_number, page_size)
        where.append(sql.SQL("committed_at IS NOT NULL"))
    field = sort.removeprefix("-")
    if field not in (
        "trade_id",
        "notional",
        "book_key",
        "maturity_date",
        "committed_at",
        "trade_date",
    ):
        raise Problem("INVALID_SORT", "取引の並び順が不正です")
    query = sql.SQL(
        "SELECT *, CASE WHEN committed_at IS NOT NULL THEN 'ACTIVE' END AS contract_state FROM {} WHERE {} ORDER BY {} {} NULLS LAST,trade_id"
    ).format(
        source,
        sql.SQL(" AND ").join(where) if where else sql.SQL("true"),
        sql.Identifier(field),
        sql.SQL("DESC" if sort.startswith("-") else "ASC"),
    )
    with session() as c:
        return encoded(query_page(c, query, params, page_number, page_size))
