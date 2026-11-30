from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import AwareDatetime, BaseModel, Field

from .contracts import LogicVersion, ReferenceDetail, ReferencePage
from .db import Problem, audit, js, now, one, page, rows, session, write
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
def refs(ref_as_of: AwareDatetime | None = None):
    with session() as c:
        if ref_as_of:
            items = rows(
                c,
                """SELECT * FROM reference_set WHERE state='PUBLISHED' AND set_key='STANDARD' AND published_at<=%s AND
                valid_from<=%s AND (valid_to IS NULL OR valid_to>%s) ORDER BY published_at DESC,version_no DESC""",
                (ref_as_of,) * 3,
            )
        else:
            items = rows(c, "SELECT * FROM reference_set ORDER BY version_no DESC")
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


def transition_ref(c, id, initial, target):
    ref = one(c, "SELECT * FROM reference_set WHERE ref_id=%s FOR UPDATE", (id,))
    if ref["state"] != initial:
        raise Problem("INVALID_STATE", "参照版の状態を確認してください", 409)
    r = ref["rules"]
    try:
        from datetime import date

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
    except (KeyError, TypeError, ValueError):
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
        if (
            get_ref(c, current["ref_id"])["state"] != "PUBLISHED"
            or not template.keys() <= current["rules"].keys()
        ):
            raise Problem("INVALID_SETTING", "設定または参照版が不足しています")
        if current["kind"] == "BUILD":
            r = current["rules"]
            from datetime import date
            from math import isfinite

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
        return {
            **one(
                c, "SELECT * FROM fixing_set WHERE fixing_set_id=%s", (fixing_set_id,)
            ),
            "count": 0,
            "members": [],
        }


@router.get(
    "/logic-versions/{logic_id}",
    operation_id="getLogicVersion",
    response_model=LogicVersion,
)
def logic(logic_id: UUID):
    with session() as c:
        return one(c, "SELECT * FROM logic_version WHERE logic_id=%s", (logic_id,))
