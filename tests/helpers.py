from uuid import uuid4


def send(client, path, body=None, method="POST", key=None):
    key = str(key or uuid4())
    return client.request(
        method,
        "/api/v1" + path,
        json=body,
        headers={"X-Operation-Id": key, "Idempotency-Key": key},
    )


def terms(rid):
    return dict(
        product="DISCOUNT_BOND",
        side="BUY",
        book_key="SYN-BOOK-1",
        issuer_key="SYN-ISSUER",
        ref_id=rid,
        cf_ccy="JPY",
        collateral_ccy="JPY",
        payment_rule="MODIFIED_FOLLOWING",
        trade_date="2025-04-10",
        settlement_date="2025-04-14",
        maturity_date="2026-04-15",
        effective_from="2025-04-10T00:00:00+09:00",
        notional="1000000",
        redemption_amount="1000000",
        purchase_amount="975000",
    )
