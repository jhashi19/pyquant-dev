import hashlib
import json
import os
import re
import subprocess
from functools import lru_cache
from io import BytesIO
from importlib.metadata import version as installed_version
from pathlib import Path
from zipfile import ZipFile

from .db import Problem, one

PACKAGE = Path(__file__).parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


@lru_cache
def version():
    metadata = PACKAGE / "_build.json"
    if metadata.is_file():
        identity = json.loads(metadata.read_text())
    else:

        def git(*a):
            return subprocess.check_output(["git", *a], cwd=PACKAGE, text=True).strip()

        identity = {
            "git_sha": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--untracked-files=all")),
        }
    return {"version": "0.1.0", **identity}


def worker_identity():
    wheel = Path(os.environ["PYQUANT_WHEEL"]).resolve()
    lock = wheel.parent / "requirements.lock"
    wheel_bytes = wheel.read_bytes()
    lock_bytes = lock.read_bytes()
    with ZipFile(BytesIO(wheel_bytes)) as archive:
        metadata = json.loads(archive.read("pyquant/_build.json"))
        for name in archive.namelist():
            if (
                name.startswith("pyquant/")
                and not name.endswith("/")
                and not name.endswith("/_build.json")
            ):
                installed = PACKAGE / name.removeprefix("pyquant/")
                if installed.read_bytes() != archive.read(name):
                    raise RuntimeError(f"Worker package differs from wheel: {name}")
    digest = sha(lock_bytes)
    if metadata["lock_sha256"] != digest:
        raise RuntimeError("Worker dependency lock differs from the archived build")
    for package, pin in re.findall(
        r"^([a-zA-Z0-9_.-]+)(?:\[[^]]+\])?==([^\s;]+)", lock_bytes.decode("utf-8"), re.M
    ):
        if installed_version(package) != pin:
            raise RuntimeError(f"Installed dependency differs from lock: {package}")
    if (
        metadata["git_sha"] != version()["git_sha"]
        or metadata["dirty"] != version()["dirty"]
    ):
        raise RuntimeError("Worker source version differs from wheel")
    return {
        **version(),
        "artifact_sha256": sha(wheel_bytes),
        "lock_sha256": digest,
    }


def register_logic(c, identity):
    return one(
        c,
        """INSERT INTO logic_version(version,git_sha,dirty,artifact_sha256,lock_sha256)
      VALUES (%(version)s,%(git_sha)s,%(dirty)s,%(artifact_sha256)s,%(lock_sha256)s)
      ON CONFLICT(artifact_sha256,lock_sha256) DO UPDATE SET version=excluded.version RETURNING logic_id""",
        identity,
    )["logic_id"]


def live_versions(c, role, *, as_of=None):
    return [
        r["logic_id"]
        for r in c.execute(
            """SELECT DISTINCT logic_id FROM worker_runtime WHERE role=%s
      AND stopped_at IS NULL AND last_seen_at >= coalesce(%s::timestamptz,statement_timestamp())-interval '30 seconds'""",
            (role, as_of),
        )
    ]


def unique_logic(c, role):
    versions = live_versions(c, role)
    if len(versions) != 1:
        raise Problem(
            "AMBIGUOUS_" + role + "_LOGIC" if versions else "NO_" + role + "_WORKER",
            "使用できるワーカーの版を一意に決定できません",
        )
    return versions[0]
