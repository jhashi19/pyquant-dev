"""Fixing requirements shared by market construction and valuation contexts."""

from .contracts import FixingRequirement
from .db import Problem, one, rows
from .overnight import Observation, fixing_status, overnight_observations
from .valuation import adjust, day


def trade_uses(c, versions, valuation_date):
    records = rows(
        c,
        """SELECT o.* FROM irs_observation o JOIN irs_period p USING(trade_version_id,leg,period_no)
        WHERE trade_version_id=ANY(%s) AND payment_date>%s ORDER BY trade_version_id,period_no,observation_no""",
        (versions, valuation_date),
    )
    for r in records:
        yield (
            Observation(**{k: r[k] for k in Observation.__dataclass_fields__}),
            {
                "trade_version_id": r["trade_version_id"],
                "leg": r["leg"],
                "period": r["period_no"],
                "purpose": "COUPON",
            },
        )


def build_uses(rules, ref, quotes, selected=None):
    for key, spec in rules.get("components", {}).items():
        if selected is not None and key not in selected:
            continue
        matches = spec["quotes"].keys() & quotes.keys()
        if len(matches) > 1:
            raise Problem(
                "DUPLICATE_COMPONENT_INPUT", f"{key} のクォートは1件を選択してください"
            )
        if not matches or spec["type"] != "SINGLE_PERIOD_OIS":
            continue
        calendar = ref["calendar"]
        start, end = (adjust(day(d), calendar) for d in spec["quotes"][matches.pop()])
        for obs in overnight_observations(
            start, end, calendar, ref["index_conventions"][spec["index_id"]]
        ):
            yield obs, {"component_key": key, "purpose": "BUILD"}


def snapshot(c, id):
    members = rows(
        c,
        """SELECT k.index_id,k.tenor,k.observation_date,v.fixing_version_id,v.normalized_value
        FROM fixing_member m JOIN fixing_version v USING(fixing_version_id) JOIN fixing_key k ON k.fixing_key_id=m.fixing_key_id
        WHERE m.fixing_set_id=%s""",
        (id,),
    )
    return {(r["index_id"], r["tenor"], r["observation_date"]): r for r in members}


def live(c, keys, cutoff):
    if not keys:
        return {}, {}
    indices, tenors, dates = map(list, zip(*keys))
    data = rows(
        c,
        """SELECT k.index_id,k.tenor,k.observation_date,v.fixing_version_id,v.normalized_value,
        latest.fixing_version_id later_id, latest.confirmed_at later_at
        FROM unnest(%s::text[],%s::text[],%s::date[]) AS wanted(index_id,tenor,observation_date)
        JOIN fixing_key k USING(index_id,tenor,observation_date) LEFT JOIN fixings_at(%s) v USING(fixing_key_id)
        LEFT JOIN fixing_version latest ON latest.fixing_key_id=k.fixing_key_id AND latest.state='CONFIRMED' AND latest.confirmed_at>%s""",
        (indices, tenors, dates, cutoff, cutoff),
    )
    actual, later = {}, {}
    for r in data:
        key = (r["index_id"], r["tenor"], r["observation_date"])
        if r["fixing_version_id"]:
            actual[key] = r
        if r["later_id"]:
            later[key] = r
    return actual, later


def requirements(c, uses, cutoff, frozen=None, hints=True, *, before=None):
    grouped = {}
    for obs, use in uses:
        grouped.setdefault(obs.key, []).append((obs, use))
    if frozen is None or hints:
        actual, later = live(c, grouped, cutoff)
    else:
        actual, later = {}, {}
    if frozen is not None:
        actual = frozen
    items = []
    affected = set()
    for key, entries in sorted(grouped.items()):
        obs = entries[0][0]
        status = fixing_status(obs, actual, cutoff)
        if before is not None and status != "ACTUAL":
            status = "MISSING" if obs.due_at < before else "FORECAST"
        hint = later.get(key, {}) if status == "MISSING" else {}
        locations = []
        for obs, use in entries:
            locations.append(
                {
                    **use,
                    **(
                        {
                            "index_value_date": obs.index_value_date,
                            "index_maturity_date": obs.index_maturity_date,
                        }
                        if obs.tenor == "3M"
                        else {}
                    ),
                    "from_date": obs.applied_from,
                    "to_date": obs.applied_to,
                    "days": (obs.applied_to - obs.applied_from).days,
                }
            )
            if status == "MISSING" and "trade_version_id" in use:
                affected.add(use["trade_version_id"])
        items.append(
            {
                "index_id": key[0],
                "tenor": key[1],
                "observation_date": key[2],
                "due_at": obs.due_at,
                "status": status,
                "fixing_version_id": actual.get(key, {}).get("fixing_version_id"),
                "later_confirmed_version_id": hint.get("later_id"),
                "later_confirmed_at": hint.get("later_at"),
                "uses": locations,
            }
        )
    return {
        "fixing_cutoff": cutoff,
        "items": items,
        "required_keys": len(items),
        "affected_trades": len(affected),
        "actual_keys": sum(r["status"] == "ACTUAL" for r in items),
        "forecast_keys": sum(r["status"] == "FORECAST" for r in items),
        "missing_keys": sum(r["status"] == "MISSING" for r in items),
    }


def require_complete(report):
    issues = [
        {
            "code": "MISSING_FIXING",
            "message": "期限到来済みの確定レートが不足しています",
            "fixing_requirement": FixingRequirement.model_validate(r).model_dump(
                mode="json", exclude_unset=True
            ),
        }
        for r in report["items"]
        if r["status"] == "MISSING"
    ]
    if issues:
        raise Problem(
            "MISSING_FIXING",
            issues[0]["message"],
            issues=issues,
            fixing_cutoff=report["fixing_cutoff"],
        )


def freeze(c, report):
    versions = [
        r["fixing_version_id"] for r in report["items"] if r["status"] == "ACTUAL"
    ]
    id = one(
        c,
        "INSERT INTO fixing_set(cutoff,sealed) VALUES (%s,false) RETURNING fixing_set_id",
        (report["fixing_cutoff"],),
    )["fixing_set_id"]
    c.execute(
        """INSERT INTO fixing_member SELECT %s,fixing_key_id,fixing_version_id FROM fixing_version WHERE fixing_version_id=ANY(%s)""",
        (id, versions),
    )
    c.execute("UPDATE fixing_set SET sealed=true WHERE fixing_set_id=%s", (id,))
    return id
