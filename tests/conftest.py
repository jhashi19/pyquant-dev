import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from pyquant import db
from pyquant.app import app
from pyquant.reference import REF_RULES, BUILD_RULES, PRICING_RULES, EXEC_RULES


@pytest.fixture(scope="session")
def pgserver(tmp_path_factory):
    # A private socket and a unique cluster keep parallel verification independent.
    root=tmp_path_factory.mktemp("pg")
    data=root/"data"
    bin=Path("/usr/lib/postgresql/18/bin")
    def run(name,*args):
        subprocess.run([bin/name,*args],check=True,stdout=subprocess.DEVNULL)
    run("initdb","-D",data,"--no-sync","-A","trust","--locale=C","--encoding=UTF8")
    with (data/"postgresql.conf").open("a") as f:
        f.write(f"\nlisten_addresses=''\nunix_socket_directories='{root}'\n")
    run("pg_ctl","-D",data,"-l",root/"log","-w","start")
    try:
        yield str(root)
    finally:
        run("pg_ctl","-D",data,"-m","fast","-w","stop")


@pytest.fixture
def database(pgserver,monkeypatch,tmp_path):
    import psycopg
    import getpass
    name="pyquant_test_"+uuid4().hex[:10]
    with psycopg.connect(host=pgserver,dbname="postgres",autocommit=True) as admin:
        admin.execute('CREATE DATABASE '+name)
    monkeypatch.setenv("PYQUANT_DSN",f"host={pgserver} dbname={name} user={getpass.getuser()}")
    clock=tmp_path/"clock"
    clock.write_text("2025-04-09T12:00:00+09:00")
    monkeypatch.setenv("PYQUANT_CLOCK_FILE",str(clock))
    db.migrate()
    try:
        yield clock
    finally:
        db.pool().close()
        db.pool.cache_clear()


@pytest.fixture
def client(database):
    with TestClient(app) as client:
        yield client


def send(client,path,body=None,method="POST",key=None):
    key=str(key or uuid4())
    return client.request(method,"/api/v1"+path,json=body,headers={"X-Operation-Id":key,"Idempotency-Key":key})


@pytest.fixture
def seed(client):
    ref=send(client,"/reference-sets",{"set_key":"STANDARD","version_no":1,"valid_from":"2020-01-01T00:00:00+09:00","rules":REF_RULES,"reason":"seed"})
    assert ref.status_code==201,ref.text
    rid=ref.json()["ref_id"]
    for event in ("validate","publish"):
        assert send(client,f"/reference-sets/{rid}/{event}").status_code==200
    out={"ref_id":rid}
    for kind,rules in [("BUILD",BUILD_RULES),("PRICING",PRICING_RULES),("EXECUTION",EXEC_RULES)]:
        resp=send(client,"/settings",{"kind":kind,"setting_key":kind,"version_no":1,"ref_id":rid,"rules":rules,"reason":"seed"})
        sid=resp.json()["setting_id"]
        assert send(client,f"/settings/{sid}/publish").status_code==200
        out[kind]=sid
    return out


def terms(rid):
    return dict(product="DISCOUNT_BOND",side="BUY",book_key="SYN-BOOK-1",issuer_key="SYN-ISSUER",ref_id=rid,
      cf_ccy="JPY",collateral_ccy="JPY",payment_rule="MODIFIED_FOLLOWING",trade_date="2025-04-10",
      settlement_date="2025-04-14",maturity_date="2026-04-15",effective_from="2025-04-10T00:00:00+09:00",
      notional="1000000",redemption_amount="1000000",purchase_amount="975000")
