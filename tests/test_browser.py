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


@pytest.mark.parametrize("case", ["取引登録、市場の訂正", "入力不備の下書き"])
def test_browser_workflow(database, seed, wheel_archive, tmp_path, case):
    api_port, ui_port = port(), port()
    api = f"http://127.0.0.1:{api_port}"
    ui = f"http://127.0.0.1:{ui_port}"
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "PYQUANT_WHEEL": str(wheel_archive),
        "PYQUANT_API_URL": api,
        "PYQUANT_UI_URL": ui,
    }
    cli = ROOT / "frontend/node_modules/.bin"
    with ExitStack() as stack:

        def start(name, command):
            log = tmp_path / (name + ".log")
            return stack.enter_context(service(command, env, log)), log

        proc, log = start(
            "api",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "pyquant.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(api_port),
            ],
        )
        wait_for(api + "/api/v1/system/version", proc, log)
        proc, log = start(
            "ui",
            [
                cli / "vite",
                "--config",
                ROOT / "frontend/vite.config.ts",
                ROOT / "frontend",
                "--port",
                str(ui_port),
            ],
        )
        wait_for(ui, proc, log)
        for role in ("IMPORT", "BUILD", "EVAL"):
            start(role, [sys.executable, "-m", "pyquant.cli", "worker", "--role", role])
        result = subprocess.run(
            [
                cli / "playwright",
                "test",
                "--grep",
                case,
                "--workers=1",
                "--reporter=line",
                "--output",
                tmp_path / "results",
            ],
            cwd=ROOT / "frontend",
            env=env,
            capture_output=True,
            text=True,
            timeout=160,
        )
        assert result.returncode == 0, (
            result.stdout
            + result.stderr
            + "\n"
            + "\n".join(p.read_text()[-2400:] for p in tmp_path.glob("*.log"))
        )
