import os
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def service(cmd, env, log):
    with log.open("w") as output:
        process = subprocess.Popen(
            cmd, env=env, stdout=output, stderr=subprocess.STDOUT
        )
        try:
            yield process
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def wait_for(url, process, log):
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError(log.read_text())
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"Server failed to start {url}: {log.read_text()}")


def environment(wheel_archive):
    api_port, ui_port = port(), port()
    return {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "PYQUANT_WHEEL": str(wheel_archive),
        "PYQUANT_API_PORT": str(api_port),
        "PYQUANT_UI_PORT": str(ui_port),
        "PYQUANT_API_URL": f"http://127.0.0.1:{api_port}",
        "PYQUANT_UI_URL": f"http://127.0.0.1:{ui_port}",
    }


def start_servers(stack, env, tmp_path):
    def start(name, command, url):
        log = tmp_path / (name + ".log")
        process = stack.enter_context(service(command, env, log))
        wait_for(url, process, log)

    start(
        "api",
        [
            sys.executable,
            "-m",
            "uvicorn",
            "pyquant.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            env["PYQUANT_API_PORT"],
        ],
        env["PYQUANT_API_URL"] + "/api/v1/system/version",
    )
    start(
        "ui",
        [
            ROOT / "frontend/node_modules/.bin/vite",
            "--config",
            ROOT / "frontend/vite.config.ts",
            ROOT / "frontend",
            "--port",
            env["PYQUANT_UI_PORT"],
        ],
        env["PYQUANT_UI_URL"],
    )


def run_browser(case, env, tmp_path, when_ready=None):
    command = [
        ROOT / "frontend/node_modules/.bin/playwright",
        "test",
        "--grep",
        case,
        "--workers=1",
        "--reporter=line",
        "--output",
        tmp_path / "results",
    ]
    log = tmp_path / "browser.log"
    with log.open("w") as output:
        with subprocess.Popen(
            command,
            cwd=ROOT / "frontend",
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
        ) as browser:
            try:
                if when_ready:
                    deadline = time.monotonic() + 45
                    while (
                        browser.poll() is None
                        and not (tmp_path / "switch-requested").exists()
                    ):
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Browser did not reach the context")
                        time.sleep(0.05)
                    if browser.poll() is None:
                        when_ready()
                        (tmp_path / "switch-complete").touch()
                rc = browser.wait(timeout=160)
            finally:
                if browser.poll() is None:
                    browser.kill()
    assert rc == 0, (
        log.read_text()
        + "\n"
        + "\n".join(p.read_text()[-1500:] for p in tmp_path.glob("*.log") if p != log)
    )


@pytest.mark.parametrize(
    "case", ["取引登録、市場の訂正", "入力不備の下書き", "参照締切と明示参照版"]
)
def test_browser_workflow(database, seed, wheel_archive, tmp_path, case):
    env = environment(wheel_archive)
    with ExitStack() as stack:
        start_servers(stack, env, tmp_path)
        for role in ("IMPORT", "BUILD", "EVAL"):
            stack.enter_context(
                service(
                    [sys.executable, "-m", "pyquant.cli", "worker", "--role", role],
                    env,
                    tmp_path / (role + ".log"),
                )
            )
        run_browser(case, env, tmp_path)


def wait_logic(identity):
    from pyquant import db
    from pyquant.version import live_versions

    for _ in range(100):
        with db.session() as c:
            live = live_versions(c, "EVAL")
            if (
                len(live) == 1
                and db.one(
                    c,
                    "SELECT artifact_sha256 FROM logic_version WHERE logic_id=%s",
                    (live[0],),
                )["artifact_sha256"]
                == identity
            ):
                return
        time.sleep(0.1)
    raise AssertionError("Expected one matching evaluation worker")


def test_worker_switch_in_open_context(flow, baseline, wheel_archive, tmp_path):
    import hashlib
    import shutil

    from pyquant import db

    env = environment(wheel_archive)
    # Repack the same clean source with a different build timestamp to obtain an independently identifiable L2.
    folder = tmp_path / "l2"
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
        cwd=ROOT,
        env={**os.environ, "SOURCE_DATE_EPOCH": "978307200"},
        check=True,
        stdout=subprocess.DEVNULL,
    )
    second = next(folder.glob("*.whl"))
    shutil.copy2(
        wheel_archive.parent / "requirements.lock", folder / "requirements.lock"
    )
    with db.session() as c:
        c.execute(
            "UPDATE worker_runtime SET stopped_at=clock_timestamp() WHERE role='EVAL'"
        )
    command = [sys.executable, "-m", "pyquant.cli", "worker", "--role", "EVAL"]
    with ExitStack() as stack:
        start_servers(stack, env, tmp_path)
        old = stack.enter_context(service(command, env, tmp_path / "l1.log"))
        wait_logic(hashlib.sha256(wheel_archive.read_bytes()).hexdigest())
        ctx = flow.post("/contexts/pv", flow.inputs(baseline[0]["trade_id"]))

        def switch():
            old.terminate()
            old.wait(timeout=8)
            stack.enter_context(
                service(
                    command, {**env, "PYQUANT_WHEEL": str(second)}, tmp_path / "l2.log"
                )
            )
            wait_logic(hashlib.sha256(second.read_bytes()).hexdigest())

        run_browser(
            "評価版切替",
            {
                **env,
                "PYQUANT_TEST_CONTEXT": ctx["context_id"],
                "PYQUANT_SWITCH_DIR": str(tmp_path),
            },
            tmp_path,
            switch,
        )


def test_browser_replay_after_restore(
    flow, baseline, pgserver, wheel_archive, tmp_path, monkeypatch
):
    import shutil
    import sysconfig
    from uuid import uuid4

    from helpers import restore_database

    from pyquant import db, worker
    from pyquant.version import register_logic, worker_identity

    monkeypatch.setenv("PYQUANT_WHEEL", str(wheel_archive))
    monkeypatch.setattr(worker, "worker_identity", worker_identity)
    identity = worker_identity()
    with db.session() as c:
        c.execute(
            "UPDATE worker_runtime SET stopped_at=clock_timestamp() WHERE role='EVAL'"
        )
        flow.workers["EVAL"] = uuid4()
        worker.register(c, flow.workers["EVAL"], "EVAL", register_logic(c, identity))
    ctx = flow.post("/contexts/pv", flow.inputs(baseline[0]["trade_id"]))
    job_id = flow.post("/jobs/pv", {"context_id": ctx["context_id"]}, 202)["job_id"]
    flow.tick("EVAL")
    restore_database(pgserver, tmp_path, monkeypatch)
    env = {
        **environment(wheel_archive),
        "PYQUANT_TEST_JOB": job_id,
        "PYQUANT_TEST_LOGIC": ctx["eval_logic_id"],
    }
    with ExitStack() as stack:
        start_servers(stack, env, tmp_path)
        run_browser("復元直後", env, tmp_path)

    venv = tmp_path / "archive-venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", venv], check=True)
    python = venv / "bin/python"
    # Share the suite's locked third-party dependencies, install the application only from the archived wheel.
    site = Path(
        subprocess.check_output(
            [
                python,
                "-I",
                "-c",
                "import sysconfig;print(sysconfig.get_path('purelib'))",
            ],
            text=True,
        ).strip()
    )
    (site / "dependencies.pth").write_text(sysconfig.get_path("purelib") + "\n")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "--python",
            python,
            "install",
            "--no-index",
            "--no-deps",
            "--force-reinstall",
            wheel_archive,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    # An unrelated checkout should supply only the UI and launcher; its Python source must never be loaded.
    checkout = tmp_path / "other-checkout"
    subprocess.run(["git", "init", "-q", checkout], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "UI checkout",
        ],
        cwd=checkout,
        check=True,
    )
    (checkout / "scripts").mkdir()
    launcher = checkout / "scripts/run-local"
    shutil.copy2(ROOT / "scripts/run-local", launcher)
    (checkout / "frontend").symlink_to(ROOT / "frontend", target_is_directory=True)
    package = checkout / "src/pyquant"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        "raise RuntimeError('checkout shadowed installed wheel')\n"
    )
    env.update(PYQUANT_PYTHON=str(python), PYTHONPATH=str(checkout / "src"))
    log = tmp_path / "installed-launcher.log"
    with service([launcher, "--installed"], env, log) as process:
        wait_for(env["PYQUANT_API_URL"] + "/api/v1/system/version", process, log)
        wait_for(env["PYQUANT_UI_URL"], process, log)
        wait_logic(identity["artifact_sha256"])
        run_browser("保管wheel配備後", env, tmp_path)


def run_irs_browser(case, env, tmp_path):
    with ExitStack() as stack:
        start_servers(stack, env, tmp_path)
        for role in ("BUILD", "EVAL", "IMPORT", "FIXING_IMPORT"):
            stack.enter_context(
                service(
                    [sys.executable, "-m", "pyquant.cli", "worker", "--role", role],
                    env,
                    tmp_path / (role + ".log"),
                )
            )
        run_browser(case, env, tmp_path)


def test_browser_overnight_irs(
    database, seed_stage, wheel_archive, tmp_path, pgserver, monkeypatch
):
    from helpers import restore_database

    from pyquant import db

    seed_stage(2)
    run_irs_browser("後決めIRSと確定レート", environment(wheel_archive), tmp_path)

    with db.session() as c:
        first_job = db.one(
            c,
            """SELECT job_id FROM evaluation JOIN context USING(context_id)
            WHERE source_job_id IS NULL AND valuation_date='2025-04-21' AND fixing_cutoff='2025-04-21 12:00+09'""",
        )["job_id"]
    restore_database(pgserver, tmp_path, monkeypatch)
    restored = tmp_path / "restored-ui"
    restored.mkdir()
    env = environment(wheel_archive) | {"PYQUANT_TEST_JOB": str(first_job)}
    with ExitStack() as stack:
        start_servers(stack, env, restored)
        stack.enter_context(
            service(
                [sys.executable, "-m", "pyquant.cli", "worker", "--role", "EVAL"],
                env,
                restored / "EVAL.log",
            )
        )
        run_browser("復元したIRSの再実行と入力来歴", env, restored)


def test_browser_market_fixing_return(flow, seed_stage, wheel_archive, tmp_path):
    from test_irs_workflow import stage2_settings, started_market

    seed_stage(2)
    m = started_market(flow, stage2_settings(flow))
    env = environment(wheel_archive) | {"PYQUANT_TEST_MARKET": m["market_id"]}
    with ExitStack() as stack:
        start_servers(stack, env, tmp_path)
        run_browser("市場構築の不足から戻る", env, tmp_path)
    updated = flow.get("/markets/" + m["market_id"])
    assert updated["revision"] == m["revision"] + 1
    assert updated["missing_fixings"] == []
    assert updated["fixing_counts"] == {
        "actual_keys": 1,
        "forecast_keys": 1,
        "missing_keys": 0,
        "required_keys": 2,
    }


def test_browser_term_irs(database, client, seed_stage, wheel_archive, tmp_path):
    from pyquant import cli

    database.write_text("2024-12-27T08:00:00+09:00")
    seed_stage(2)
    cli.seed("http://testserver", 2, "term-irs")
    (ref,) = client.get("/api/v1/reference-sets?set_key=JPY_TERM").json()["items"]
    env = environment(wheel_archive) | {"PYQUANT_TERM_REF": ref["ref_id"]}
    run_irs_browser("前決めIRSの通常期と末尾スタブ", env, tmp_path)
