import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from pyquant import db, worker
from pyquant.version import register_logic, worker_identity


def test_archived_worker_restores_original_pv(
    flow, baseline, pgserver, wheel_archive, tmp_path, monkeypatch
):
    f = flow
    t, _, m = baseline
    monkeypatch.setenv("PYQUANT_WHEEL", str(wheel_archive))
    identity = worker_identity()
    with db.session() as c:
        c.execute(
            "UPDATE worker_runtime SET stopped_at=clock_timestamp() WHERE role='EVAL'"
        )
        logic = register_logic(c, identity)
        assert (
            logic != f.logic
        )  # market construction and evaluation can have different versions
        f.workers["EVAL"] = uuid4()
        worker.register(c, f.workers["EVAL"], "EVAL", logic)
    ctx = f.post("/contexts/pv", f.inputs(t["trade_id"]))
    j = f.post("/jobs/pv", dict(context_id=ctx["context_id"]), 202)["job_id"]
    f.tick("EVAL")
    path = "/jobs/" + j
    original = f.get(path + "/pv")
    pg = Path("/usr/lib/postgresql/18/bin")
    archive = tmp_path / "stage1.dump"
    subprocess.run([pg / "pg_dump", "-Fc", "-f", archive, db.dsn()], check=True)
    restored = "pyquant_restore_" + uuid4().hex[:10]
    with psycopg.connect(host=pgserver, dbname="postgres", autocommit=True) as admin:
        admin.execute("CREATE ROLE " + restored + " LOGIN")
        admin.execute("CREATE DATABASE " + restored + " OWNER " + restored)
    dsn = make_conninfo(db.dsn(), dbname=restored, user=restored)
    subprocess.run(
        [
            pg / "pg_restore",
            "--exit-on-error",
            "--single-transaction",
            "--no-owner",
            "-d",
            dsn,
            archive,
        ],
        check=True,
    )
    db.pool().close()
    db.pool.cache_clear()
    monkeypatch.setenv("PYQUANT_DSN", dsn)
    db.migrate()
    worker.prepare_restored_db()
    assert f.get(path + "/pv") == original
    assert f.post(path + "/replays", status=409)["status"] == "REJECTED"
    other = tmp_path / "other"
    other.mkdir()
    wheel = other / wheel_archive.name
    shutil.copy2(wheel_archive, wheel)
    (other / "requirements.lock").write_bytes(
        (wheel_archive.parent / "requirements.lock").read_bytes() + b"\n"
    )
    monkeypatch.setenv("PYQUANT_WHEEL", str(wheel))
    with pytest.raises(RuntimeError, match="dependency lock"):
        worker_identity()
    monkeypatch.setenv("PYQUANT_WHEEL", str(wheel_archive))
    with db.session() as c:
        assert register_logic(c, worker_identity()) == logic
        f.workers["EVAL"] = uuid4()
        worker.register(c, f.workers["EVAL"], "EVAL", logic)
    new = f.post(path + "/replays", status=202)["job_id"]
    f.tick("EVAL")
    assert new != j
    record = f.get("/jobs/" + new)
    assert (
        record["market_id"] == m["market_id"]
        and record["context_id"] == ctx["context_id"]
        and record["logic_id"] == str(logic)
    )
    assert f.get("/jobs/" + new + "/pv")["items"][0]["pv"] == pytest.approx(
        980000, abs=0.01
    )
    assert f.get("/runs?kind=BUILD")["total"] == 1
