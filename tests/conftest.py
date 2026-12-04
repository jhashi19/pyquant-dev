import subprocess
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from helpers import send
from workflow import baseline as baseline
from workflow import flow as flow

from pyquant import cli, db
from pyquant.app import app
from pyquant.reference import BUILD_RULES, EXEC_RULES, PRICING_RULES, REF_RULES


@pytest.fixture(scope="session")
def pgserver(tmp_path_factory):
    # A private socket and a unique cluster keep parallel verification independent.
    root = tmp_path_factory.mktemp("pg")
    data = root / "data"
    bin = Path("/usr/lib/postgresql/18/bin")

    def run(name, *args):
        subprocess.run([bin / name, *args], check=True, stdout=subprocess.DEVNULL)

    run(
        "initdb",
        "-D",
        data,
        "--no-sync",
        "-A",
        "trust",
        "--locale=C",
        "--encoding=UTF8",
    )
    with (data / "postgresql.conf").open("a") as f:
        f.write(f"\nlisten_addresses=''\nunix_socket_directories='{root}'\n")
    run("pg_ctl", "-D", data, "-l", root / "log", "-w", "start")
    try:
        yield str(root)
    finally:
        run("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


@pytest.fixture
def database(pgserver, monkeypatch, tmp_path):
    import psycopg

    name = "pyquant_test_" + uuid4().hex[:10]
    with psycopg.connect(host=pgserver, dbname="postgres", autocommit=True) as admin:
        admin.execute("CREATE ROLE " + name + " LOGIN")
        admin.execute("CREATE DATABASE " + name + " OWNER " + name)
    monkeypatch.setenv("PYQUANT_DSN", f"host={pgserver} dbname={name} user={name}")
    clock = tmp_path / "clock"
    clock.write_text("2025-04-09T12:00:00+09:00")
    monkeypatch.setenv("PYQUANT_CLOCK_FILE", str(clock))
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


@pytest.fixture
def seed(client):
    ref = send(
        client,
        "/reference-sets",
        {
            "set_key": "STANDARD",
            "version_no": 1,
            "valid_from": "2020-01-01T00:00:00+09:00",
            "rules": REF_RULES,
            "reason": "seed",
        },
    )
    assert ref.status_code == 201, ref.text
    rid = ref.json()["ref_id"]
    for event in ("validate", "publish"):
        assert send(client, f"/reference-sets/{rid}/{event}").status_code == 200
    out = {"ref_id": rid}
    for kind, rules in [
        ("BUILD", BUILD_RULES),
        ("PRICING", PRICING_RULES),
        ("EXECUTION", EXEC_RULES),
    ]:
        resp = send(
            client,
            "/settings",
            {
                "kind": kind,
                "setting_key": kind,
                "version_no": 1,
                "ref_id": rid,
                "rules": rules,
                "reason": "seed",
            },
        )
        sid = resp.json()["setting_id"]
        assert send(client, f"/settings/{sid}/publish").status_code == 200
        out[kind] = sid
    return out


@pytest.fixture(scope="session")
def wheel_archive(tmp_path_factory):
    import shutil
    import sys

    root = Path(__file__).resolve().parents[1]
    folder = tmp_path_factory.mktemp("artifacts")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--wheel",
            "--no-isolation",
            "--outdir",
            folder,
        ],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    shutil.copy2(root / "requirements.lock", folder / "requirements.lock")
    return next(folder.glob("*.whl"))


@pytest.fixture
def seed_stage(client, monkeypatch):
    def open_request(req, timeout):
        resp = client.post(
            req.full_url, content=req.data, headers=dict(req.header_items())
        )
        resp.raise_for_status()
        return BytesIO(resp.content)

    monkeypatch.setattr(cli, "urlopen", open_request)
    return lambda stage: cli.seed("http://testserver", stage)
