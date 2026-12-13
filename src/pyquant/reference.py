from datetime import date, time
from math import isfinite
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from pydantic import AwareDatetime, BaseModel, Field

from .contracts import LogicVersion, ReferenceDetail, ReferencePage
from .db import Problem, audit, encoded, js, now, one, page, rows, session, write
from .version import version

router = APIRouter()
REF_RULES = {
    "currencies": ["JPY"],
    "books": ["SYN-BOOK-1", "SYN-BOOK-2"],
    "issuers": ["SYN-ISSUER"],
    "scopes": [{"scope": "JPY_SYN"}],
    "calendar": {
        "key": "SYN-JPY",
        "start": "2020-01-01",
        "end": "2065-12-31",
        "holidays": [],
    },
    "payment_rules": ["MODIFIED_FOLLOWING"],
    "indices": ["JPY-ON-SYN"],
}
BUILD_RULES = {
    "units": {"JPY-OIS-SYN": "%", "ISSUER-Z-SYN": "bp"},
    "start": "2025-04-16",
    "end": "2026-04-15",
    "issuer_key": "SYN-ISSUER",
    "cf_ccy": "JPY",
    "collateral_ccy": "JPY",
    "qa_tolerance_bp": 0.000001,
}
PRICING_RULES = {
    "model": "DISCOUNT_BOND_Z",
    "ex_cf": True,
    "settlement": "VALUATION_DATE",
}
EXEC_RULES = {"aggregation": "ORIGINAL_CCY", "report_ccys": ["JPY"]}

# The synthetic index uses the same business calendar for observation and publication.
OVERNIGHT_INDEX = {
    "index_id": "SYN-ON",
    "tenor": "ON",
    "ccy": "JPY",
    "day_count": "ACT/365F",
    "observation_calendar": "SYN-JPY",
    "publication_calendar": "SYN-JPY",
    "publication_lag_business_days": 1,
    "publication_time": "10:00",
    "timezone": "Asia/Tokyo",
    "source": "SYNTHETIC",
}
REF_RULES_2 = {
    **REF_RULES,
    "indices": [*REF_RULES["indices"], "SYN-ON"],
    "scopes": [*REF_RULES["scopes"], {"scope": "JPY_IRS_SYN"}],
    "index_conventions": {"SYN-ON": OVERNIGHT_INDEX},
    "coupon_rules": {
        "SYN-365-P1": {
            "day_count": "ACT/365F",
            "calendar": "SYN-JPY",
            "business_day_rule": "MODIFIED_FOLLOWING",
            "payment_lag_business_days": 1,
            "lookback": 0,
            "lockout": 0,
            "observation_shift": 0,
        }
    },
}
BUILD_RULES_2 = {
    "format_version": 2,
    "scope": "JPY_IRS_SYN",
    "cf_ccy": "JPY",
    "collateral_ccy": "JPY",
    "qa_tolerance_bp": 0.000001,
    "units": {"JPY-OIS-SYN": "%", "SYN-ON-1D": "%", "JPY-OIS-STARTED-SYN": "%"},
    "components": {
        "JPY_DISCOUNT": {
            "type": "SINGLE_PERIOD_OIS",
            "index_id": "SYN-ON",
            "quotes": {
                "JPY-OIS-SYN": ["2025-04-22", "2026-04-21"],
                "JPY-OIS-STARTED-SYN": ["2025-04-18", "2025-04-22"],
            },
        },
        "SYN_ON_FORECAST": {
            "type": "SIMPLE_DEPOSIT",
            "index_id": "SYN-ON",
            "tenor": "ON",
            "quotes": {"SYN-ON-1D": ["2025-04-21", "2025-04-22"]},
        },
    },
    "interpolation": "LOG_LINEAR_DF",
    "extrapolation": "ERROR",
}
PRICING_RULES_2 = {
    "format_version": 2,
    "model": "OVERNIGHT_IRS",
    "ex_cf": True,
    "coupon_rule": "SYN-365-P1",
    "spread_method": "SIMPLE",
    "valuation_date_what_if": "CARRY",
}
EXEC_RULES_2 = {**EXEC_RULES, "format_version": 2, "period_cf_fx": "COMPARE_DATE"}
SETTINGS_2 = {
    "BUILD": BUILD_RULES_2,
    "PRICING": PRICING_RULES_2,
    "EXECUTION": EXEC_RULES_2,
}


class RefInput(BaseModel):
    set_key: str = "STANDARD"
    version_no: int = Field(gt=0)
    valid_from: AwareDatetime
    valid_to: AwareDatetime | None = None
    rules: dict
    reason: str = Field(min_length=1)


class SettingInput(BaseModel):
    kind: Literal["BUILD", "PRICING", "EXECUTION"]
    setting_key: str
    version_no: int = Field(gt=0)
    ref_id: UUID
    rules: dict
    reason: str = Field(min_length=1)


TERM_INDEX = {
    **OVERNIGHT_INDEX,
    "index_id": "SYN-TERM",
    "tenor": "3M",
    "day_count": "ACT/360",
    "value_lag_business_days": 2,
    "publication_lag_business_days": 0,
    "publication_time": "11:00",
}
TERM_REF = {
    **REF_RULES,
    "indices": ["SYN-ON", "SYN-TERM"],
    "scopes": [{"scope": "JPY_TERM_DISCOUNT"}, {"scope": "JPY_TERM_3M"}],
    "index_conventions": {"SYN-ON": OVERNIGHT_INDEX, "SYN-TERM": TERM_INDEX},
    "coupon_rules": {
        "SYN-360-P0": {
            **REF_RULES_2["coupon_rules"]["SYN-365-P1"],
            "day_count": "ACT/360",
            "payment_lag_business_days": 0,
        }
    },
}
TERM_OIS = {
    "OIS-1230-0402": ["2024-12-31", "2025-04-02"],
    "OIS-1231-0402": ["2025-01-01", "2025-04-02"],
    "OIS-0303-0402": ["2025-03-04", "2025-04-02"],
    "OIS-0328-0502": ["2025-03-31", "2025-05-02"],
}
TERM_FRA = {
    "TERM-0102-0402": ["2025-01-02", "2025-04-02"],
    "TERM-0402-0702": ["2025-04-02", "2025-07-02"],
}
TERM_DISCOUNT = {
    **BUILD_RULES_2,
    "scope": "JPY_TERM_DISCOUNT",
    "units": dict.fromkeys(TERM_OIS, "%"),
    "components": {
        "JPY_DISCOUNT": {
            "type": "SINGLE_PERIOD_OIS",
            "index_id": "SYN-ON",
            "quotes": TERM_OIS,
        }
    },
}
TERM_BUILD = {
    **TERM_DISCOUNT,
    "scope": "JPY_TERM_3M",
    "units": dict.fromkeys(TERM_OIS | TERM_FRA, "%"),
    "components": {
        **TERM_DISCOUNT["components"],
        "SYN_TERM_3M_FORECAST": {
            "type": "PAR_FRA",
            "index_id": "SYN-TERM",
            "tenor": "3M",
            "quotes": TERM_FRA,
        },
    },
}
TERM_PRICING = {**PRICING_RULES_2, "model": "TERM_IRS", "coupon_rule": "SYN-360-P0"}
TERM_SETTINGS = {
    "JPY_TERM_DISCOUNT": ("BUILD", TERM_DISCOUNT),
    "JPY_TERM_3M": ("BUILD", TERM_BUILD),
    "TERM_IRS": ("PRICING", TERM_PRICING),
    "JPY_TERM_EXEC": ("EXECUTION", EXEC_RULES_2),
}


def get_ref(c, ref_id):
    r = one(c, "SELECT * FROM reference_set WHERE ref_id=%s", (ref_id,))
    return {**r["rules"], **r}


def setting(c, setting_id, kind=None):
    r = one(c, "SELECT * FROM setting WHERE setting_id=%s", (setting_id,))
    if kind and (r["kind"] != kind or r["state"] != "PUBLISHED"):
        raise Problem("INVALID_SETTING", "設定版の種別・公開状態を確認してください")
    return r


@router.get("/system/version", operation_id="getApiVersion")
def api_version():
    return {**version(), "component": "api"}


@router.get("/reference-sets", operation_id="listRefSets", response_model=ReferencePage)
def refs(ref_as_of: AwareDatetime | None = None, set_key: str | None = None):
    with session() as c:
        if ref_as_of:
            items = rows(
                c,
                """SELECT * FROM reference_set WHERE state='PUBLISHED' AND set_key=%s AND published_at<=%s AND
                valid_from<=%s AND (valid_to IS NULL OR valid_to>%s) ORDER BY published_at DESC,version_no DESC""",
                (set_key or "STANDARD", ref_as_of, ref_as_of, ref_as_of),
            )
        else:
            items = rows(
                c,
                "SELECT * FROM reference_set WHERE set_key=coalesce(%s,set_key) ORDER BY version_no DESC,set_key",
                (set_key,),
            )
        return page(items)


@router.get(
    "/reference-sets/{ref_id}", operation_id="getRefSet", response_model=ReferenceDetail
)
def ref_detail(ref_id: UUID):
    with session() as c:
        detail = get_ref(c, ref_id)
        # Draft rules stay available verbatim even when their scope list has not passed validation.
        scopes = detail.get("scopes")
        detail["scopes"] = (
            [
                s
                for s in scopes
                if isinstance(s, dict) and isinstance(s.get("scope"), str)
            ]
            if isinstance(scopes, list)
            else []
        )
        return detail


@router.post("/reference-sets", operation_id="createRefSet", status_code=201)
def create_ref(request: Request, body: RefInput):
    def create(c):
        return one(
            c,
            """INSERT INTO reference_set(set_key,version_no,valid_from,valid_to,rules,reason,state)
            VALUES (%s,%s,%s,%s,%s,%s,'DRAFT') RETURNING *""",
            (
                body.set_key,
                body.version_no,
                body.valid_from,
                body.valid_to,
                js(body.rules),
                body.reason,
            ),
        )

    return write(request, body, 201, create)


def validate_irs_conventions(r, term):
    template = TERM_REF if term else REF_RULES_2
    if (
        r.keys() != template.keys()
        or r["calendar"].keys() != template["calendar"].keys()
        or r["index_conventions"].keys() != template["index_conventions"].keys()
        or r["coupon_rules"].keys() != template["coupon_rules"].keys()
    ):
        raise ValueError("unsupported IRS reference fields")
    if term:
        reset = r["index_conventions"]["SYN-TERM"]
        if (
            reset != TERM_INDEX
            or type(reset["value_lag_business_days"]) is not int
            or type(reset["publication_lag_business_days"]) is not int
            or "SYN-TERM" not in r["indices"]
            or r["scopes"] != TERM_REF["scopes"]
        ):
            raise ValueError("invalid term conventions")
    index = r["index_conventions"]["SYN-ON"]
    if (
        index.keys() != OVERNIGHT_INDEX.keys()
        or type(index["publication_lag_business_days"]) is not int
        or not isinstance(index["source"], str)
        or not index["source"].strip()
        or time.fromisoformat(index["publication_time"]).tzinfo is not None
    ):
        raise ValueError("invalid publication convention")
    ZoneInfo(index["timezone"])
    for key in (
        "index_id",
        "tenor",
        "ccy",
        "day_count",
        "publication_lag_business_days",
    ):
        if index[key] != OVERNIGHT_INDEX[key]:
            raise ValueError("unsupported index")
    rule_key = "SYN-360-P0" if term else "SYN-365-P1"
    rule = r["coupon_rules"][rule_key]
    if (
        index["observation_calendar"] != r["calendar"]["key"]
        or index["publication_calendar"] != r["calendar"]["key"]
        or rule != template["coupon_rules"][rule_key]
        or any(
            type(rule[key]) is not int
            for key in (
                "payment_lag_business_days",
                "lookback",
                "lockout",
                "observation_shift",
            )
        )
        or rule["calendar"] != r["calendar"]["key"]
        or "SYN-ON" not in r["indices"]
        or "JPY" not in r["currencies"]
        or (not term and {"scope": "JPY_IRS_SYN"} not in r["scopes"])
    ):
        raise ValueError("invalid IRS reference data")


def transition_ref(c, id, initial, target):
    ref = one(c, "SELECT * FROM reference_set WHERE ref_id=%s FOR UPDATE", (id,))
    if ref["state"] != initial:
        raise Problem("INVALID_STATE", "参照版の状態を確認してください", 409)
    r = ref["rules"]
    try:
        valid = all(
            isinstance(r[k], list) and r[k]
            for k in (
                "books",
                "issuers",
                "currencies",
                "payment_rules",
                "indices",
                "scopes",
            )
        )
        valid = valid and date.fromisoformat(
            r["calendar"]["start"]
        ) <= date.fromisoformat(r["calendar"]["end"])
        if not valid or not isinstance(r["calendar"]["holidays"], list):
            raise ValueError("invalid reference data")
        term = ref["set_key"] == "JPY_TERM"
        if (
            term
            or "index_conventions" in r
            or "coupon_rules" in r
            or "SYN-ON" in r["indices"]
        ):
            validate_irs_conventions(r, term)
    except (AttributeError, KeyError, TypeError, ValueError):
        raise Problem("INVALID_REFERENCE", "参照データの構成または日付が不正です")
    audit(c, id, target)
    return one(
        c,
        "UPDATE reference_set SET state=%s,published_at=%s WHERE ref_id=%s RETURNING *",
        (target, now() if target == "PUBLISHED" else None, id),
    )


@router.post("/reference-sets/{ref_id}/validate", operation_id="validateRefSet")
def validate_ref(request: Request, ref_id: UUID):
    return write(
        request, {}, 200, lambda c: transition_ref(c, ref_id, "DRAFT", "VALIDATED")
    )


@router.post("/reference-sets/{ref_id}/publish", operation_id="publishRefSet")
def publish_ref(request: Request, ref_id: UUID):
    return write(
        request, {}, 200, lambda c: transition_ref(c, ref_id, "VALIDATED", "PUBLISHED")
    )


@router.get("/settings", operation_id="listSettings")
def settings(kind: str | None = None, state: str | None = None):
    with session() as c:
        return page(
            rows(
                c,
                "SELECT * FROM setting WHERE kind=coalesce(%s,kind) AND state=coalesce(%s,state) ORDER BY kind,version_no DESC",
                (kind, state),
            )
        )


@router.get("/settings/{setting_id}", operation_id="getSetting")
def get_setting(setting_id: UUID):
    with session() as c:
        return setting(c, setting_id)


@router.post("/settings", operation_id="createSetting", status_code=201)
def create_setting(request: Request, body: SettingInput):
    return write(
        request,
        body,
        201,
        lambda c: one(
            c,
            """INSERT INTO setting(kind,setting_key,version_no,ref_id,rules,reason,state)
        VALUES (%s,%s,%s,%s,%s,%s,'DRAFT') RETURNING *""",
            (
                body.kind,
                body.setting_key,
                body.version_no,
                body.ref_id,
                js(body.rules),
                body.reason,
            ),
        ),
    )


def valid_irs_setting(kind, rules, ref):
    term = ref["set_key"] == "JPY_TERM"
    if term and kind == "BUILD":
        expected = (
            TERM_DISCOUNT if rules.get("scope") == "JPY_TERM_DISCOUNT" else TERM_BUILD
        )
    elif term and kind == "PRICING":
        expected = TERM_PRICING
    else:
        expected = SETTINGS_2[kind]
    if (
        "SYN-ON" not in ref.get("index_conventions", {})
        or rules.keys() != expected.keys()
        or type(rules["format_version"]) is not int
    ):
        return False
    if kind == "PRICING":
        return rules == expected and rules["ex_cf"] is True
    if kind == "EXECUTION":
        return rules == EXEC_RULES_2
    # Instrument roles and quote units define the supported format. Dates and
    # QA tolerance belong to the published build version.
    try:
        tolerance = rules["qa_tolerance_bp"]
        if (
            type(tolerance) not in (int, float)
            or not isfinite(tolerance)
            or tolerance < 0
        ):
            return False
        for key in expected.keys() - {"qa_tolerance_bp", "components"}:
            if rules[key] != expected[key]:
                return False
        if rules["components"].keys() != expected["components"].keys():
            return False
        for key, template in expected["components"].items():
            component = rules["components"][key]
            if component.keys() != template.keys():
                return False
            periods = component["quotes"]
            if any(
                component[field] != template[field]
                for field in template.keys() - {"quotes"}
            ):
                return False
            if periods.keys() != template["quotes"].keys():
                return False
            for period in periods.values():
                if not isinstance(period, list) or len(period) != 2:
                    return False
                start, end = period
                if date.fromisoformat(start) >= date.fromisoformat(end):
                    return False
        return True
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return False


@router.post("/settings/{setting_id}/publish", operation_id="publishSetting")
def publish_setting(request: Request, setting_id: UUID):
    def publish(c):
        current = one(
            c, "SELECT * FROM setting WHERE setting_id=%s FOR UPDATE", (setting_id,)
        )
        template = {
            "BUILD": BUILD_RULES,
            "PRICING": PRICING_RULES,
            "EXECUTION": EXEC_RULES,
        }[current["kind"]]
        if current["state"] != "DRAFT":
            raise Problem("INVALID_STATE", "下書きの設定を指定してください", 409)
        ref = get_ref(c, current["ref_id"])
        rules = current["rules"]
        if ref["state"] != "PUBLISHED":
            raise Problem("INVALID_SETTING", "設定または参照版が不足しています")
        if "format_version" in rules or ref["set_key"] == "JPY_TERM":
            if not valid_irs_setting(current["kind"], rules, ref):
                raise Problem(
                    "INVALID_SETTING",
                    "IRSの設定形式と対応する参照版を確認してください",
                )
        elif not template.keys() <= rules.keys():
            raise Problem("INVALID_SETTING", "設定または参照版が不足しています")
        elif current["kind"] == "BUILD":
            r = current["rules"]
            try:
                valid = (
                    r["units"] == template["units"]
                    and date.fromisoformat(r["start"]) < date.fromisoformat(r["end"])
                    and isfinite(r["qa_tolerance_bp"])
                    and r["qa_tolerance_bp"] >= 0
                )
            except (TypeError, ValueError):
                valid = False
            if not valid:
                raise Problem("INVALID_SETTING", "構築期間・単位・閾値が不正です")
        elif current["rules"] != template:
            raise Problem("INVALID_SETTING", "未対応の評価・集計方法です")
        audit(c, setting_id, "PUBLISHED")
        return one(
            c,
            "UPDATE setting SET state='PUBLISHED',published_at=%s WHERE setting_id=%s RETURNING *",
            (now(), setting_id),
        )

    return write(request, {}, 200, publish)


@router.get("/fixing-sets/{fixing_set_id}", operation_id="getFixingSet")
def fixing(fixing_set_id: UUID):
    with session() as c:
        members = rows(
            c,
            """SELECT k.index_id,k.tenor,k.observation_date,v.fixing_version_id,
                trim_scale(v.normalized_value) AS normalized_value,v.published_at,v.confirmed_at,v.source_kind,v.import_id,v.row_no
            FROM fixing_member m JOIN fixing_key k USING(fixing_key_id)
            JOIN fixing_version v USING(fixing_version_id)
            WHERE m.fixing_set_id=%s ORDER BY k.index_id,k.tenor,k.observation_date""",
            (fixing_set_id,),
        )
        return {
            **one(
                c,
                "SELECT fixing_set_id,cutoff FROM fixing_set WHERE fixing_set_id=%s",
                (fixing_set_id,),
            ),
            "count": len(members),
            "members": encoded(members),
        }


@router.get(
    "/logic-versions/{logic_id}",
    operation_id="getLogicVersion",
    response_model=LogicVersion,
)
def logic(logic_id: UUID):
    with session() as c:
        return one(c, "SELECT * FROM logic_version WHERE logic_id=%s", (logic_id,))
