from uuid import uuid4

from helpers import send, terms


def test_draft_commit_and_conflicts(client, seed, database):
    database.write_text("2025-04-10T12:00:00+09:00")
    body = terms(seed["ref_id"])
    body["redemption_amount"] = None
    key = uuid4()
    a = send(client, "/trades", body, key=key)
    assert a.status_code == 201, a.text
    t = a.json()
    assert send(client, "/trades", body, key=key).json() == t
    path = f"/trades/{t['trade_id']}/versions/{t['trade_version_id']}"
    assert (
        send(client, path + "/preview").json()["issues"][0]["field"]
        == "redemption_amount"
    )
    change = {"draft_token": t["draft_token"], "redemption_amount": "1000000"}
    b = send(client, path, change, "PATCH")
    assert b.status_code == 200
    assert send(client, path, change, "PATCH").status_code == 409
    assert [
        p["amount"] for p in send(client, path + "/preview").json()["payments"]
    ] == ["-975000", "1000000"]
    result = send(
        client,
        path + "/commit",
        {"draft_token": b.json()["draft_token"]},
    )
    assert result.json()["version_state"] == "COMMITTED", result.text
    assert result.json()["history"][-1]["reason"] == ""
    assert client.get("/api/v1" + path).json()["ref_id"] == seed["ref_id"]


def test_patch_idempotency_distinguishes_omitted_and_null(client, seed):
    t = send(client, "/trades", terms(seed["ref_id"])).json()
    path = f"/trades/{t['trade_id']}/versions/{t['trade_version_id']}"
    change = {"draft_token": t["draft_token"], "redemption_amount": "500000"}
    key = uuid4()
    saved = send(client, path, change, "PATCH", key=key)
    assert saved.status_code == 200
    assert send(client, path, change, "PATCH", key=key).json() == saved.json()
    conflict = send(client, path, {**change, "notional": None}, "PATCH", key=key)
    assert (
        conflict.status_code == 409 and conflict.json()["code"] == "OPERATION_CONFLICT"
    )
    assert client.get("/api/v1" + path).json()["notional"] == "1000000"
